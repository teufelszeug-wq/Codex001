import test from 'node:test';
import assert from 'node:assert/strict';
import { executeLocalProgram, getLocalProgram, listLocalPrograms, LOCAL_PROGRAMS_SHA256,
  verifyLocalProgramExecution } from '../../src/operations/local_specialist_programs.mjs';
import { forecastSpecialist, loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { verifyRacecard } from '../../src/operations/forecast_panel.mjs';

const NOW = '2026-11-28T10:00:00+09:00';
const roster = await loadForecastRoster();
const agent = method => roster.forecasters.find(row => row.method === method);
function rawCard() {
  return { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: '20261129-JRA-TOKYO-12',
    race_name: '架空の専門モデル検証', race_date: '2026-11-29', venue: '東京', race_no: 12,
    off_at: '2026-11-29T15:40:00+09:00', captured_at: '2026-11-28T09:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic', source_verified: true,
    source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'a'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2, 3, 4].map(n => ({ horse_no: n, frame_no: n, horse_name: `架空馬${n}`,
      jockey_name: `架空騎手${n}`, official_rating: 125 - n * 3, win_odds: n === 1 ? 2 : n * 8,
      status: 'DECLARED', pedigree: { sire: '架空父' },
      history: [0, 1, 2].map(k => ({ date: `2026-0${9 - k}-10`, venue: n === 2 ? '京都' : '東京',
        surface: 'TURF', distance_m: 2400, finish: n + k, field_size: 12,
        rating: 123 - n * 3 - k, first_call: 2 + n, last_3f: 33 + n / 5,
        jockey_name: `架空騎手${n}` })) })) };
}
const normalized = () => verifyRacecard(rawCard());
const execute = (method, card = normalized(), evidence = []) => executeLocalProgram({ agent: agent(method), card, evidence, asOf: NOW });
function facts(method, extra = {}) {
  return { method, horse_no: 1, score: 70, reason: '合成の専門資料、実レース観察ではない。',
    source_url: `https://example.org/synthetic/${method}`, available_at: '2026-11-28T08:00:00+09:00', ...extra };
}

test('registers nineteen distinct specialist implementations and declares unvalidated predictive performance', () => {
  const programs = listLocalPrograms();
  assert.equal(programs.length, 19);
  assert.equal(new Set(programs.map(row => row.program_id)).size, 19);
  assert.equal(new Set(programs.map(row => row.implementation_sha256)).size, 19);
  assert.match(LOCAL_PROGRAMS_SHA256, /^[a-f0-9]{64}$/);
  assert.ok(programs.every(row => row.input_fields.length && row.validation.level === 'STRUCTURAL_REGRESSION' &&
    row.validation.predictive_performance === 'UNVALIDATED' && row.validation.calibrated_win_probability === false));
  assert.notDeepEqual(getLocalProgram('video').input_fields, getLocalProgram('workout').input_fields);
});

test('runs each local program without an API key, with sources, input hashes and complete reasoned assessments', async () => {
  const card = normalized();
  const previousFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('network/API access forbidden by test'); };
  try {
    const results = await Promise.all(roster.forecasters.map(current => forecastSpecialist({ agent: current, card,
      evidence: [], now: () => NOW, phase: 'PRELIMINARY', localProgram: true })));
    assert.equal(results.length, 19);
    assert.equal(new Set(results.map(row => row.execution_id)).size, 19);
    for (const result of results) {
      assert.equal(result.execution.provider, 'local_program');
      assert.equal(result.mode, 'independent_specialist_program');
      assert.equal(result.independent_execution, true);
      assert.equal(result.execution.response_id, undefined);
      assert.equal(verifyLocalProgramExecution(result), true);
      assert.equal(result.diagnoses.length, 4);
      assert.ok(result.diagnoses.every(row => row.reason.trim()));
      assert.ok(result.picks.length || result.skip_reason);
      assert.ok(result.tickets.every(ticket => ticket.stake_yen === 100));
    }
    const values = results.map(row => row.diagnoses[0].score).filter(value => value !== null);
    assert.ok(new Set(values).size >= 5, 'specialists cannot merely relabel one shared score');
    for (const method of ['video', 'stable', 'track_bias', 'weather', 'workout', 'learning']) {
      const result = results.find(row => row.execution.method === method);
      assert.equal(result.picks.length, 0);
      assert.equal(result.ticket_status, 'NO_BET');
      assert.equal(result.diagnoses[0].score, null);
    }
  } finally { globalThis.fetch = previousFetch; }
});

test('changes a sectional measurement without changing ability input or assessment', () => {
  const card = normalized(), changed = structuredClone(card);
  changed.active_runners[0].history[0].last_3f = 38;
  assert.notEqual(execute('sectional', card).diagnoses[0].score, execute('sectional', changed).diagnoses[0].score);
  assert.notEqual(execute('sectional', card).trace.input_sha256, execute('sectional', changed).trace.input_sha256);
  assert.equal(execute('ability', card).diagnoses[0].score, execute('ability', changed).diagnoses[0].score);
  assert.equal(execute('ability', card).trace.input_sha256, execute('ability', changed).trace.input_sha256);
});

test('pace reacts to other front runners while the target horse position assessment stays unchanged', () => {
  const card = normalized(), changed = structuredClone(card);
  for (const horse of changed.active_runners.slice(1)) horse.history[0].first_call = 1;
  assert.notEqual(execute('pace', card).diagnoses[0].score, execute('pace', changed).diagnoses[0].score);
  assert.equal(execute('position', card).diagnoses[0].score, execute('position', changed).diagnoses[0].score);
});

test('market odds affect value but cannot alter the ability program', () => {
  const card = normalized(), changed = structuredClone(card);
  changed.active_runners[0].win_odds = 15;
  assert.notEqual(execute('value', card).diagnoses[0].score, execute('value', changed).diagnoses[0].score);
  assert.equal(execute('ability', card).trace.input_sha256, execute('ability', changed).trace.input_sha256);
});

test('requires observed video intervals and separate specialist components instead of a generic scalar', () => {
  const scalar = facts('video');
  assert.equal(execute('video', normalized(), [scalar]).diagnoses[0].score, null);
  const observed = facts('video', { observation_status: 'PARTIAL_CONFIRMED',
    components: { start: 60, trip: 70, response: 90 }, video_interval: { start_seconds: 10, end_seconds: 30 } });
  assert.equal(execute('video', normalized(), [observed]).diagnoses[0].score, 78);
  assert.equal(execute('video', normalized(), [{ ...observed, observation_status: 'PAGE_ONLY' }]).diagnoses[0].score, null);
  assert.equal(execute('video', normalized(), [{ ...observed, video_interval: null }]).diagnoses[0].score, null);
  assert.equal(execute('workout', normalized(), [facts('workout')]).diagnoses[0].score, null);
  const workout = facts('workout', { components: { clock: 90, movement: 60, load: 50 } });
  assert.equal(execute('workout', normalized(), [workout]).diagnoses[0].score, 70);
});

test('stable, weather and track bias process different observations with traceable outputs', () => {
  const stable = facts('stable', { components: { condition: 90, specificity: 80, reliability: 50 } });
  const bias = facts('track_bias', { components: { lane_fit: 90, style_fit: 80, sample_reliability: 50 } });
  const weather = facts('weather', { components: { wet_fit: 20, forecast_wetness: 80, forecast_reliability: 90 } });
  const values = [execute('stable', normalized(), [stable]), execute('track_bias', normalized(), [bias]), execute('weather', normalized(), [weather])];
  assert.equal(new Set(values.map(row => row.diagnoses[0].score)).size, 3);
  assert.ok(values.every(row => row.diagnoses[0].source_ref.startsWith('https://example.org/')));
});

test('rejects target-race results, future observations and future learning validation', () => {
  const contaminated = normalized();
  contaminated.active_runners[0].history[0].date = contaminated.race_date;
  assert.throws(() => execute('ability', contaminated), /leaks/);
  assert.throws(() => execute('stable', normalized(), [facts('stable', { available_at: '2026-11-28T11:00:00+09:00' })]), /unavailable/);
  assert.throws(() => execute('stable', normalized(), [facts('stable', { source_url: '' })]));
  const futureRule = facts('learning', { learning_validation: { status: 'HOLDOUT_VALIDATED', races: 20,
    brier_improvement: 0.01, log_loss_improvement: 0.02, validated_at: '2026-11-29T16:00:00+09:00', last_race_date: '2026-11-29' },
    components: { base: 60, adjustment: 3 } });
  assert.throws(() => execute('learning', normalized(), [futureRule]), /future/);
});

test('requires a validated past improvement rule for learning and bounds its application', () => {
  const rule = facts('learning', { learning_validation: { status: 'HOLDOUT_VALIDATED', races: 20,
    brier_improvement: 0.01, log_loss_improvement: 0.02, validated_at: '2026-11-27T16:00:00+09:00', last_race_date: '2026-11-26' },
    components: { base: 60, adjustment: 15 } });
  assert.equal(execute('learning', normalized(), [rule]).diagnoses[0].score, 65);
  rule.learning_validation.brier_improvement = -0.01;
  assert.equal(execute('learning', normalized(), [rule]).diagnoses[0].score, null);
});

test('keeps ordinary wet-track preferences separate from baneis light-track response', () => {
  const card = normalized(); card.course.surface = 'BANEI';
  const observation = facts('weather', { components: { wet_fit: 0, forecast_wetness: 20, forecast_reliability: 100 } });
  assert.equal(execute('weather', card, [observation]).diagnoses[0].score, null);
  observation.components.light_track_fit = 100;
  const drier = execute('weather', card, [observation]).diagnoses[0].score;
  observation.components.forecast_wetness = 90;
  assert.ok(execute('weather', card, [observation]).diagnoses[0].score > drier);
});

test('allows actual numbered normalized cards to issue tickets and keeps declarations ticket-free', async () => {
  const card = normalized(); assert.equal(card.entry_stage, undefined);
  const args = { agent: agent('ability'), card, evidence: [], now: () => NOW, phase: 'PRELIMINARY' };
  const legacy = await forecastSpecialist(args);
  assert.equal(legacy.execution.provider, 'local_rules');
  assert.equal(legacy.independent_execution, false);
  assert.equal(legacy.tickets.length, 1);
  const local = await forecastSpecialist({ ...args, localProgram: true });
  assert.equal(local.tickets.length, 1);
  const early = { ...card, entry_stage: 'DECLARATIONS', active_runners: card.active_runners.map(row => ({ ...row, horse_id: `202200000${row.horse_no}`, frame_no: null })) };
  assert.equal((await forecastSpecialist({ ...args, card: early, phase: 'DECLARATIONS', localProgram: true })).tickets.length, 0);
  await assert.rejects(forecastSpecialist({ ...args, localProgram: true, model: () => {} }), /not both/);
});

test('rejects a forged implementation identity without turning old local rules into specialist proof', async () => {
  const result = await forecastSpecialist({ agent: agent('ability'), card: normalized(), evidence: [],
    now: () => NOW, phase: 'FINAL', localProgram: true });
  assert.equal(verifyLocalProgramExecution(result), true);
  assert.equal(verifyLocalProgramExecution({ ...result, mode: 'local_rule_calculation' }), false);
  assert.equal(verifyLocalProgramExecution({ ...result, execution: { ...result.execution, implementation_sha256: '0'.repeat(64) } }), false);
  assert.equal(verifyLocalProgramExecution({ ...result, execution: { ...result.execution, method: 'statistics' } }), false);
});
