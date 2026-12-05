// Synthetic prospective captures only. These tests are not real race predictions.
import test from 'node:test';
import assert from 'node:assert/strict';
import { executeLocalProgram } from '../../src/operations/local_specialist_programs.mjs';
import { loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { verifyRacecard } from '../../src/operations/forecast_panel.mjs';
import { buildLocalWinProbabilities, verifyLocalWinProbabilities,
  WIN_PROBABILITY_MODEL_ID, WIN_PROBABILITY_MODEL_VERSION,
  WIN_PROBABILITY_IMPLEMENTATION_SHA256 } from '../../src/operations/local_win_probabilities.mjs';

const AS_OF = '2026-11-29T09:00:01+09:00';
const roster = await loadForecastRoster();
const agent = roster.forecasters.find(row => row.method === 'ability');

function fixture() {
  const card = verifyRacecard({
    schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: '20261129-JRA-TOKYO-12',
    race_name: '架空の確率評価試験', race_date: '2026-11-29', venue: '東京', race_no: 12,
    off_at: '2026-11-29T15:40:00+09:00', captured_at: '2026-11-29T08:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-probabilities',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [5, 2, 9, 12].map((n, i) => ({
      horse_no: n, frame_no: i + 1, horse_name: `架空確率馬${n}`, jockey_name: '架空騎手',
      official_rating: 120 - i * 8, win_odds: 4 + i, carried_weight: 58,
      status: n === 12 ? 'SCRATCHED' : 'DECLARED', history: [],
    })),
  });
  const result = executeLocalProgram({ agent, card, evidence: [], asOf: '2026-11-29T09:00:00+09:00', phase: 'UPDATE' });
  const record = { forecaster_id: agent.id, display_name: agent.name,
    mode: 'independent_specialist_program', independent_execution: true,
    execution_id: 'synthetic-fresh-ability-execution',
    execution: { ...result.trace, method: agent.method, phase: 'UPDATE', provider: 'local_program',
      started_at: '2026-11-29T09:00:00+09:00', finished_at: AS_OF },
    diagnoses: result.diagnoses, picks: [], tickets: [], skip_reason: '合成試験の買い目見送り。' };
  return { record, card };
}
const build = ({ record, card }, extra = {}) => buildLocalWinProbabilities({ record, card, asOf: AS_OF, ...extra });
const attached = input => ({ ...input.record, ...build(input) });

test('captures a sourced, explicitly untrained baseline for the complete active field without API access', () => {
  const input = fixture(), before = structuredClone(input);
  const oldFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('external API forbidden'); };
  try {
    const result = build(input);
    const probability = result.win_probabilities;
    assert.equal(result.probability_model.model_id, WIN_PROBABILITY_MODEL_ID);
    assert.equal(result.probability_model.model_version, WIN_PROBABILITY_MODEL_VERSION);
    assert.equal(result.probability_model.implementation_sha256, WIN_PROBABILITY_IMPLEMENTATION_SHA256);
    assert.match(WIN_PROBABILITY_IMPLEMENTATION_SHA256, /^[a-f0-9]{64}$/);
    assert.equal(result.probability_model.status, 'AVAILABLE');
    assert.equal(result.probability_model.calibrated, false);
    assert.equal(result.probability_model.trained, false);
    assert.equal(result.probability_model.predictive_performance, 'UNVALIDATED');
    assert.equal(result.probability_model.parameters.parameter_source, 'FIXED_UNLEARNED_ASSUMPTION');
    assert.deepEqual(Object.keys(probability), ['2', '5', '9']);
    assert.equal(Object.hasOwn(probability, '12'), false);
    assert.ok(Math.abs(Object.values(probability).reduce((a, b) => a + b, 0) - 1) < 1e-12);
    assert.ok(probability['5'] > probability['2'] && probability['2'] > probability['9']);
    assert.equal(result.probability_model.source_program.input_sha256, input.record.execution.input_sha256);
    assert.deepEqual(result.probability_model.input_sources, [input.card.official_url]);
    assert.deepEqual(input, before, 'prospective capture must not mutate its input or any old source');
  } finally { globalThis.fetch = oldFetch; }
});

test('retains horse-number correspondence when input diagnosis order changes and temperature assumptions differ', () => {
  const input = fixture();
  const first = build(input), reversed = structuredClone(input);
  reversed.record.diagnoses.reverse();
  assert.deepEqual(build(reversed), first);
  const softer = build(input, { temperature: 100 });
  assert.ok(softer.win_probabilities['5'] < first.win_probabilities['5']);
  assert.equal(softer.probability_model.parameters.temperature, 100);
  assert.notEqual(softer.probability_model.calibrated, true);
  for (const temperature of [0, -1, NaN, Infinity, '12']) {
    assert.throws(() => build(input, { temperature }), /finite positive/);
  }
});

test('does not fabricate probabilities for incomplete, duplicate, mismatched or tied horse scores', () => {
  for (const score of [null, undefined, NaN, Infinity, '75']) {
    const input = fixture();
    input.record.diagnoses[0].score = score;
    const result = build(input);
    assert.equal(result.win_probabilities, null);
    assert.equal(result.probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
  }
  for (const mutate of [r => r.diagnoses.pop(),
    r => { r.diagnoses[1] = { ...r.diagnoses[0] }; },
    r => { r.diagnoses[0].horse_name = '別の馬'; },
    r => { r.diagnoses[0].horse_no = 12; }]) {
    const input = fixture(); mutate(input.record);
    assert.equal(build(input).probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
  }
  const tied = fixture(); tied.record.diagnoses.forEach(row => { row.score = 50; });
  assert.equal(build(tied).win_probabilities, null);
  assert.equal(build(tied).probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
});

test('rejects arbitrary extreme scores even when a specialist descriptor is genuine', () => {
  const input = fixture();
  input.record.diagnoses.forEach((row, i) => { row.score = [-Number.MAX_VALUE, 0, Number.MAX_VALUE][i]; });
  const result = build(input);
  assert.equal(result.probability_model.status, 'UNAVAILABLE');
  assert.equal(result.win_probabilities, null);
  assert.equal(result.probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
});

test('refuses saved records, old executions, future availability and post-off enrichment', () => {
  for (const marker of ['saved_at', 'content_sha256']) {
    const input = fixture(); input.record[marker] = 'existing saved original';
    assert.equal(build(input).probability_model.reason, 'SAVED_FORECAST_IMMUTABLE');
  }
  const existing = fixture(); existing.record.win_probabilities = { '2': .2, '5': .6, '9': .2 };
  assert.equal(build(existing).probability_model.reason, 'PROBABILITIES_ALREADY_RECORDED');
  assert.equal(build(fixture(), { asOf: '2026-11-29T09:01:02+09:00' }).probability_model.reason,
    'EXECUTION_TOO_OLD_FOR_NEW_PROBABILITIES');
  assert.equal(build(fixture(), { asOf: '2026-11-29T08:59:59+09:00' }).probability_model.reason,
    'EXECUTION_AVAILABILITY_MISMATCH');
  assert.equal(build(fixture(), { asOf: '2026-11-29T15:40:00+09:00' }).probability_model.reason,
    'POST_OFF_PROBABILITIES_FORBIDDEN');
  assert.equal(build(fixture(), { asOf: '2026-11-29T09:00:01' }).probability_model.reason,
    'OFFSET_AWARE_EXECUTION_CLOCK_REQUIRED');
});

test('rejects another race and foreign providers instead of labelling their outputs local baseline evidence', () => {
  const wrongRace = fixture(); wrongRace.card.race_id = '20261129-JRA-TOKYO-11';
  assert.equal(build(wrongRace).win_probabilities, null);
  assert.equal(build(wrongRace).probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
  for (const provider of ['openai', 'local_llm', 'local_rules', undefined]) {
    const input = fixture(); input.record.execution.provider = provider;
    assert.equal(build(input).probability_model.reason, 'LOCAL_PROGRAM_REQUIRED');
  }
  const swapped = fixture(); swapped.record.forecaster_id = 'HONSHI';
  assert.equal(build(swapped).probability_model.reason, 'PROGRAM_PROVENANCE_MISMATCH');
  const declarations = fixture(); declarations.card.entry_stage = 'DECLARATIONS';
  declarations.card.active_runners = declarations.card.active_runners.map((horse, index) =>
    ({ ...horse, frame_no: null, horse_id: `202200000${index + 1}` }));
  const rerun = executeLocalProgram({ agent, card: declarations.card, asOf: declarations.record.execution.started_at, phase: 'DECLARATIONS' });
  declarations.record.execution = { ...declarations.record.execution, ...rerun.trace, phase: 'DECLARATIONS' };
  declarations.record.diagnoses = rerun.diagnoses;
  const held = attached(declarations);
  assert.equal(held.win_probabilities, null);
  assert.equal(held.probability_model.reason, 'OFFICIAL_NUMBERED_FIELD_REQUIRED');
  assert.equal(verifyLocalWinProbabilities(held), true);
});

test('verification recomputes softmax and score/model provenance, and binds the surrounding race and field', () => {
  const input = fixture(), record = attached(input);
  const context = { raceId: input.card.race_id, offAt: input.card.off_at, runners: input.card.active_runners };
  assert.equal(verifyLocalWinProbabilities(record, context), true);
  assert.equal(verifyLocalWinProbabilities(record, { ...context, card: input.card }), true);
  assert.equal(verifyLocalWinProbabilities(record, { ...context, raceId: 'different-race' }), false);
  assert.equal(verifyLocalWinProbabilities(record, { ...context, offAt: '2026-11-29T14:40:00+09:00' }), false);
  assert.equal(verifyLocalWinProbabilities(record, { ...context, runners: input.card.active_runners.slice(1) }), false);
  for (const mutate of [r => { r.win_probabilities['2'] = .99; },
    r => { r.diagnoses[0].score += 1; },
    r => { r.probability_model.calibrated = true; },
    r => { r.probability_model.trained = true; },
    r => { r.probability_model.implementation_sha256 = '0'.repeat(64); },
    r => { r.probability_model.source_program.input_sha256 = '0'.repeat(64); },
    r => { r.probability_model.parameters.temperature = 0; }]) {
    const corrupt = structuredClone(record); mutate(corrupt);
    assert.equal(verifyLocalWinProbabilities(corrupt, context), false);
  }
});

test('an explicit missing-score baseline stays null and can be verified without editing the record', () => {
  const input = fixture();
  input.card.active_runners[0].official_rating = null;
  const rerun = executeLocalProgram({ agent, card: input.card, asOf: input.record.execution.started_at, phase: 'UPDATE' });
  input.record.execution = { ...input.record.execution, ...rerun.trace };
  input.record.diagnoses = rerun.diagnoses;
  const record = attached(input), before = structuredClone(record);
  assert.equal(record.win_probabilities, null);
  assert.equal(verifyLocalWinProbabilities(record, { card: input.card }), true);
  assert.deepEqual(record, before);
  record.win_probabilities = { '2': .2, '5': .6, '9': .2 };
  assert.equal(verifyLocalWinProbabilities(record, { card: input.card }), false);
});
