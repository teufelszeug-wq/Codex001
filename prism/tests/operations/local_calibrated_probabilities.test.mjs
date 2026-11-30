// Entirely synthetic prospective tests; counts are not production adoption.
import test from 'node:test';
import assert from 'node:assert/strict';
import { rawFixture, syntheticContext, seal, sha, encode } from '../fixtures/local_calibration_fixture.mjs';
import { applyValidatedLocalCalibration, verifyAppliedLocalCalibration } from '../../src/operations/local_calibrated_probabilities.mjs';
import { createPreRaceLedger } from '../../src/operations/forecast_history.mjs';
import { forecastSpecialist } from '../../src/operations/specialist_forecasts.mjs';
import { agent } from '../fixtures/local_calibration_fixture.mjs';

const setup=()=>{ const {record,card}=rawFixture(); return {record,card,context:syntheticContext(record,card)}; };
const apply=({record,card,context})=>applyValidatedLocalCalibration(record,{card,priorFeedback:context,asOf:record.execution.finished_at});
const verify=(record,card,extra={})=>verifyAppliedLocalCalibration(record,{card,raceId:card.race_id,offAt:card.off_at,
  runners:card.active_runners,savedAt:'2026-02-02T09:00:03+09:00',...extra});
test('prospectively applies the exact validated model without overwriting scores or raw probabilities',()=>{
  const x=setup(),original=structuredClone(x.record),context=structuredClone(x.context);
  const oldFetch=globalThis.fetch; globalThis.fetch=()=>{throw new Error('API forbidden');};
  try {
    const result=apply(x);
    assert.deepEqual(x.record,original); assert.deepEqual(x.context,context);
    assert.deepEqual(result.win_probabilities,original.win_probabilities);
    assert.deepEqual(result.diagnoses,original.diagnoses); assert.deepEqual(result.tickets,original.tickets);
    assert.ok(result.applied_win_probabilities['1']<result.win_probabilities['1']);
    assert.equal(result.execution.learning_context.applied_rule_count,1);
    assert.equal(verify(result,x.card,{priorFeedback:x.context}),true);
    const ledger=createPreRaceLedger({race_id:x.card.race_id,race_name:x.card.race_name,off_at:x.card.off_at,
      runners:x.card.active_runners,records:[result],saved_at:'2026-02-02T09:00:03+09:00'});
    assert.equal(ledger.records[0].local_calibration.status,'APPLIED');
  }finally{globalThis.fetch=oldFetch;}
});
test('specialist entry point executes and records actual adoption instead of fixed zero metadata',async()=>{
  const x=setup(); let ticks=0;
  const result=await forecastSpecialist({agent,card:x.card,priorFeedback:x.context,phase:'UPDATE',localProgram:true,
    now:()=>`2026-02-02T09:00:0${ticks++}+09:00`});
  assert.equal(result.execution.learning_context.applied_rule_count,1);
  assert.equal(verify(result,x.card),true);
});
test('leaves unapproved and other model/condition candidates unused',()=>{
  for(const change of [c=>{c.adopted=false;},c=>{c.application_eligible=false;},
    c=>{c.target_scope.probability_model.model_version='other';},c=>{c.target_scope.conditions.surface='DIRT';},
    c=>{c.agent_id='OTHER';}]) {
    const x=setup(); change(x.context.validated_calibration_candidates[0]);
    assert.equal(apply(x),x.record);
  }
  const x=setup(); x.context.validated_calibration_candidates=[];
  assert.equal(apply(x),x.record);
});
test('rejects insufficient, late, reused, altered, or historically unavailable candidate evidence',()=>{
  const changes=[c=>{c.minimum_train_races=2;},c=>{c.created_at='2026-02-02T09:00:02+09:00';},
    c=>{c.temperature=.75;},c=>{c.validation_history[0].race_id='20260202-JRA-TOKYO-11';},
    c=>{c.validation_history[0].available_at='2026-02-02T09:00:02+09:00';},
    c=>{c.validation_history[0].probability_provenance_verified=false;},
    c=>{c.validation_history[0].probabilities={'1':.5,'2':.5};},
    c=>{c.validation_history[0].runner_identities[0].horse_id=null;},
    c=>{c.validation_history.pop();}];
  for(const change of changes) {
    const x=setup(),c=x.context.validated_calibration_candidates[0]; change(c);
    c.history_canonical_json=encode(c.validation_history);c.history_sha256=sha(c.history_canonical_json);
    x.context.validated_calibration_candidates[0]=seal(c);
    assert.throws(()=>apply(x),/calibration rejected/);
  }
  const x=setup();x.context.reviews[0].win_probabilities={'1':.3,'2':.7};
  x.context.reviews[0].baseline_win_probabilities={'1':.3,'2':.7};
  assert.throws(()=>apply(x),/frozen feedback originals/);
});
test('refuses retrospective enrichment and rejects altered application records even if resealed',()=>{
  for(const key of ['saved_at','content_sha256']) {const x=setup();x.record[key]='old';assert.throws(()=>apply(x),/retrofitted/);}
  const x=setup(),result=apply(x);
  for(const change of [r=>{r.applied_win_probabilities['1']+=.01;},r=>{r.win_probabilities['1']+=.01;},
    r=>{r.execution.learning_context.applied_rule_count=0;},r=>{r.local_calibration.forecaster_id='OTHER';},
    r=>{r.local_calibration.applied_at='2026-02-02T10:00:00+09:00';},
    r=>{r.local_calibration.active_runners[0].horse_id='other-horse';},
    r=>{r.local_calibration.target_scope.conditions.surface='DIRT';},
    r=>{r.applied_win_probabilities['999']=0;r.local_calibration.applied_win_probabilities['999']=0;}]) {
    const corrupt=structuredClone(result);change(corrupt);
    const {canonical_json,application_sha256,...unsigned}=corrupt.local_calibration;
    corrupt.local_calibration={...unsigned,canonical_json:encode(unsigned),application_sha256:sha(encode(unsigned))};
    assert.equal(verify(corrupt,x.card),false);
  }
  assert.equal(verify(result,x.card,{savedAt:'2026-02-02T09:00:00+09:00'}),false);
  const changedContext=structuredClone(x.context);changedContext.source_database_sha256='f'.repeat(64);
  assert.equal(verify(result,x.card,{priorFeedback:changedContext}),false);
  const forgedCount=structuredClone(x.record);
  forgedCount.execution.learning_context={applied_rule_count:1,usage:'VALIDATED_CALIBRATION_APPLIED'};
  assert.equal(verify(forgedCount,x.card),false);
});
