// Synthetic evidence exclusively for tests; never count this as live adoption.
import { createHash } from 'node:crypto';
import { loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { executeLocalProgram } from '../../src/operations/local_specialist_programs.mjs';
import { verifyRacecard } from '../../src/operations/forecast_panel.mjs';
import { buildLocalWinProbabilities } from '../../src/operations/local_win_probabilities.mjs';
import { calibrationTarget, temperatureTransform } from '../../src/operations/local_calibrated_probabilities.mjs';

export const stable = x => Array.isArray(x) ? x.map(stable) : x && typeof x === 'object'
  ? Object.fromEntries(Object.keys(x).sort().map(k => [k, stable(x[k])])) : x;
export const encode = x => JSON.stringify(stable(x));
export const sha = x => createHash('sha256').update(x).digest('hex');
export function seal(candidate) {
  const { canonical_json, content_sha256, ...unsigned } = candidate;
  return { ...unsigned, canonical_json: encode(unsigned), content_sha256: sha(encode(unsigned)) };
}
export const agent = (await loadForecastRoster()).forecasters.find(row => row.method === 'ability');
export function rawFixture(date = '2026-02-02') {
  const at = time => `${date}T${time}+09:00`;
  const card = verifyRacecard({ schema: 'prism.official_racecard/v1', authority: 'JRA',
    race_id: date.replaceAll('-', '') + '-JRA-TOKYO-11', race_name: '合成学習検証', race_date: date,
    venue: '東京', race_no: 11, off_at: at('15:40:00'), captured_at: at('08:00:00'),
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-calibration',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'a'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1,2].map((n,i) => ({ horse_no:n, frame_no:n, horse_id:String(100+n), horse_name:`合成馬${n}`,
      jockey_name:`合成騎手${n}`, official_rating:140-i*60,
      carried_weight:58, win_odds:2+i*8, status:'DECLARED', history:[] })) });
  const run = executeLocalProgram({ agent, card, evidence:[], asOf:at('09:00:00'), phase:'UPDATE' });
  const picks=[...run.diagnoses].sort((a,b)=>b.score-a.score).map((row,i)=>({horse_no:row.horse_no,horse_name:row.horse_name,mark:['◎','○'][i]}));
  for(const d of run.diagnoses) d.mark=picks.find(p=>p.horse_no===d.horse_no).mark;
  const record = { forecaster_id:agent.id, display_name:agent.name,
    mode:'independent_specialist_program', independent_execution:true,
    execution_id:`synthetic-${card.race_id}`, diagnoses:run.diagnoses,
    picks,skip_reason:null,stake_yen:100,decision_status:'PREDICTED',ticket_status:'100_YEN_TICKETS',
    tickets:[{type:'WIN',horse_nos:[1],stake_yen:100}],
    execution:{...run.trace,provider:'local_program',method:agent.method,phase:'UPDATE',
      started_at:at('09:00:00'),finished_at:at('09:00:01')} };
  return {card,record:{...record,...buildLocalWinProbabilities({record,card,asOf:at('09:00:01')})}};
}
const metric = (rows,t) => {
  let loss=0,brier=0;
  for(const r of rows) for(const [n,p] of Object.entries(temperatureTransform(r.probabilities,t))) {
    const y=r.winner_horse_nos.includes(Number(n))?1:0;
    loss-=y*Math.log(Math.max(p,1e-15)); brier+=(p-y)**2;
  }
  return {log_loss:loss/rows.length,brier_score:brier/rows.length};
};
export function syntheticContext(record,card) {
  const target=calibrationTarget(record,card);
  const history=Array.from({length:30},(_,i)=>{
    const day=String(i+1).padStart(2,'0'), prefix=`2026-01-${day}T`;
    return {feedback_id:`synthetic-feedback-${day}`,race_id:`202601${day}-JRA-TOKYO-11`,
      available_at:prefix+'18:00:00+09:00',forecast_saved_at:prefix+'09:00:02+09:00',off_at:prefix+'15:40:00+09:00',
      forecast_sha256:'b'.repeat(64),result_source_sha256:'c'.repeat(64),
      probabilities:{'1':.9,'2':.1},probability_provenance_verified:true,winner_horse_nos:[i%2+1],
      runner_identities:card.active_runners.map(({horse_no,horse_id,horse_name})=>({horse_no,horse_id,horse_name})),target_scope:target};
  });
  const candidate=seal({schema:'prism.local_temperature_candidate/v2',id:'synthetic-candidate',agent_id:record.forecaster_id,
    as_of:'2026-02-01T08:00:00+09:00',created_at:'2026-02-01T08:01:00+09:00',
    race_ids:history.map(r=>r.race_id),feedback_ids:history.map(r=>r.feedback_id),minimum_train_races:20,minimum_validation_races:10,
    adopted:true,application_eligible:true,target_scope:target,validation_history:history,
    history_canonical_json:encode(history),history_sha256:sha(encode(history)),status:'VALIDATED_LOCAL_CALIBRATION',temperature:2,
    training_feedback_ids:history.slice(0,20).map(r=>r.feedback_id),validation_feedback_ids:history.slice(20).map(r=>r.feedback_id),
    train_races:20,validation_races:10,validation:{baseline:metric(history.slice(20),1),candidate:metric(history.slice(20),2)}});
  const reviews=history.map(({target_scope,probabilities,...r})=>({...r,agent_id:record.forecaster_id,
    baseline_win_probabilities:probabilities,win_probabilities:probabilities,conditions:target.conditions,
    probability_model:record.probability_model,execution:record.execution}));
  return {schema:'prism.local_feedback_context/v1',as_of:'2026-02-01T09:00:00+09:00',current_race_id:card.race_id,
    reviews,validated_calibration_candidates:[candidate]};
}
