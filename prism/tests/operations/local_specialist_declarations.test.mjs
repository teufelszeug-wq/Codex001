// Synthetic inputs verify declaration identity and replay, never predictive accuracy.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { executeLocalProgram, getLocalProgram, getLocalProgramVersion, localProgramsSha256,
  localProgramInput, LOCAL_PROGRAMS_SHA256, LOCAL_DECLARATION_PROGRAMS_SHA256 } from '../../src/operations/local_specialist_programs.mjs';
import * as numbered from '../../src/operations/local_specialist_programs_v1_0_1.mjs';
import { forecastSpecialist, loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { inspectLocalSpecialistRecord, verifyLocalSpecialistRecord } from '../../src/operations/local_program_provenance.mjs';
import { runForecastPanel, verifyRacecard, verifyDeclarations } from '../../src/operations/forecast_panel.mjs';

const NOW = '2026-11-28T10:00:00+09:00';
const sha = value => createHash('sha256').update(typeof value === 'string' ? value : JSON.stringify(value)).digest('hex');
const roster = await loadForecastRoster();
const agent = roster.forecasters.find(row => row.method === 'ability');
function fixture() {
  return { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: '20261129-JRA-TOKYO-12',
    race_name: '合成の未枠番宣言試験', race_date: '2026-11-29', venue: '東京', race_no: 12,
    entry_stage: 'DECLARATIONS', off_at: '2026-11-29T15:40:00+09:00', captured_at: '2026-11-28T09:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-declarations',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'c'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2, 3, 4].map(n => ({ horse_no: null, frame_no: null, horse_id: `202200000${n}`,
      horse_name: `宣言試験馬${n}`, jockey_name: `試験騎手${n}`, official_rating: 125 - n * 3,
      win_odds: n * 8, status: 'DECLARED', pedigree: { sire: '合成父' },
      history: [0, 1, 2].map(k => ({ date: `2026-0${9 - k}-10`, venue: '東京', surface: 'TURF',
        distance_m: 2400, finish: n + k, field_size: 12, rating: 123 - 3 * n - k,
        first_call: n + 1, last_3f: 33 + n / 5, jockey_name: `試験騎手${n}` })) })) };
}
function supplemental(card) {
  const components = {
    video: { start: 70, trip: 80, response: 90 }, stable: { condition: 70, specificity: 80, reliability: 90 },
    track_bias: { lane_fit: 70, style_fit: 80, sample_reliability: 90 },
    weather: { wet_fit: 70, forecast_wetness: 80, forecast_reliability: 90 },
    workout: { clock: 70, movement: 80, load: 90 }, learning: { base: 70, adjustment: 2 },
  };
  return Object.entries(components).flatMap(([method, values]) => card.active_runners.map((horse, index) => ({
    method, horse_no: horse.horse_no, horse_id: horse.horse_id, horse_name: horse.horse_name,
    reason: '合成観察であり、実際の取材・映像ではない。', source_url: `https://example.org/synthetic/${method}/${horse.horse_id}`,
    available_at: '2026-11-28T08:00:00+09:00',
    components: Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value - index])),
    ...(method === 'video' ? { observation_status: 'PARTIAL_VIEWED', video_interval: { start_seconds: 0, end_seconds: 20 } } : {}),
    ...(method === 'learning' ? { learning_validation: { status: 'HOLDOUT_VALIDATED', races: 20,
      brier_improvement: .01, log_loss_improvement: .01, validated_at: '2026-11-27T20:00:00+09:00', last_race_date: '2026-11-26' } } : {}),
  })));
}
async function runDeclarations(t, evidence = []) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-local-declarations-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const rawRacecard = fixture();
  const options = { rawRacecard, directory, now: () => NOW, localProgram: true, evidence };
  return { ...await runForecastPanel(options), options };
}
const rehash = value => {
  const { content_sha256: _old, ...payload } = value;
  return { ...payload, content_sha256: sha(payload) };
};

test('preserves archived 1.0.0 and 1.0.1 bytes, numbered descriptors and numbered cache registry', () => {
  for (const [filename, expected] of [
    ['local_specialist_programs_v1_0_0.mjs', '6b4e60eb18871d9609283cc5e7e5fa8e5647de9cade2531997251533f7692b70'],
    ['local_specialist_programs_v1_0_1.mjs', '87b3c535067236a7084f0a9737928e23a8a7ddb165a16c5cbaaa192c023e1102'],
  ]) assert.equal(sha(readFileSync(new URL('../../src/operations/' + filename, import.meta.url), 'utf8')), expected);
  for (const row of roster.forecasters) {
    assert.deepEqual(getLocalProgram(row.method), numbered.getLocalProgram(row.method));
    assert.deepEqual(getLocalProgramVersion(row.method, '1.0.1'), numbered.getLocalProgram(row.method));
  }
  assert.equal(LOCAL_PROGRAMS_SHA256, numbered.LOCAL_PROGRAMS_SHA256);
  assert.equal(localProgramsSha256({}), numbered.LOCAL_PROGRAMS_SHA256);
  assert.equal(localProgramsSha256(fixture()), LOCAL_DECLARATION_PROGRAMS_SHA256);
  assert.notEqual(LOCAL_PROGRAMS_SHA256, LOCAL_DECLARATION_PROGRAMS_SHA256);
});

test('all nineteen declaration programs preserve 1.0.1 assessments with distinct phase-bound receipts and no API', async () => {
  const card = verifyRacecard(fixture()), evidence = supplemental(card);
  const previousFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('network/API forbidden'); };
  try {
    for (const current of roster.forecasters) {
      // Old execution is only a synthetic comparison; its trace is never published.
      const old = numbered.executeLocalProgram({ agent: current, card, evidence, asOf: NOW, phase: 'PRELIMINARY' });
      const actual = executeLocalProgram({ agent: current, card, evidence, asOf: NOW, phase: 'DECLARATIONS' });
      assert.deepEqual(actual.diagnoses, old.diagnoses, current.method);
      assert.equal(actual.trace.program_version, '1.0.2');
      assert.equal(actual.trace.replay_input.phase, 'DECLARATIONS');
      assert.equal(actual.trace.replay_input.card.entry_stage, 'DECLARATIONS');
      assert.equal(actual.trace.identity_adapter.internal_horse_no, 'MATCH_INDEX_ONLY');
      const record = { forecaster_id: current.id, ...await forecastSpecialist({ agent: current, card, evidence,
        phase: 'DECLARATIONS', localProgram: true, now: () => NOW }) };
      assert.equal(verifyLocalSpecialistRecord(record), true, current.method);
      assert.equal(record.diagnoses.length, card.active_runners.length);
      assert.ok(record.picks.length, current.method);
      assert.deepEqual(record.tickets, []);
      assert.equal(record.stake_yen, 0);
      assert.ok(record.skip_reason);
      assert.equal(record.probability_model, undefined);
    }
  } finally { globalThis.fetch = previousFetch; }
});

test('declaration phase cannot be substituted for numbered phases or a confirmed draw', () => {
  const card = verifyRacecard(fixture());
  for (const phase of ['PRELIMINARY', 'FINAL', 'UPDATE', 'AFTER_RESULT', undefined]) {
    assert.throws(() => executeLocalProgram({ agent, card, asOf: NOW, phase }), /DECLARATIONS/);
  }
  assert.throws(() => executeLocalProgram({ agent, card: { ...card, entry_stage: 'DRAW_CONFIRMED' },
    asOf: NOW, phase: 'DECLARATIONS' }), /DECLARATIONS/);
});

test('declaration identity validates unique official horse IDs, unassigned frames and supplemental ID/name/index binding', () => {
  const card = verifyRacecard(fixture());
  for (const mutate of [
    value => { value.active_runners[1].horse_id = value.active_runners[0].horse_id; },
    value => { value.active_runners[0].horse_id = 'unverified'; },
    value => { value.active_runners[0].frame_no = 1; },
    value => { value.active_runners[1].horse_no = value.active_runners[0].horse_no; },
  ]) {
    const changed = structuredClone(card); mutate(changed);
    assert.throws(() => executeLocalProgram({ agent, card: changed, asOf: NOW, phase: 'DECLARATIONS' }), /official horse IDs/);
  }
  const evidence = supplemental(card).filter(row => row.method === 'workout');
  for (const mutate of [
    value => { value[0].horse_id = value[1].horse_id; },
    value => { value[0].horse_name = value[1].horse_name; },
    value => { value[0].horse_no = value[1].horse_no; },
    value => { value.push(value[0]); },
  ]) {
    const changed = structuredClone(evidence); mutate(changed);
    assert.throws(() => executeLocalProgram({ agent, card, evidence: changed, asOf: NOW, phase: 'DECLARATIONS' }), /declaration evidence/);
  }
  const input = localProgramInput('ability', card);
  assert.equal(input.entry_stage, 'DECLARATIONS');
  assert.deepEqual(input.runners.map(row => row.horse_id), card.active_runners.map(row => row.horse_id));
});

test('publishes nineteen replayable horse-name/ID declaration records, provisional marks and reasoned missing-data passes', async t => {
  const previousFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('network/API forbidden'); };
  try {
    const { declarations, roundtable, options } = await runDeclarations(t);
    assert.equal(declarations.records.length, 19);
    assert.ok(declarations.runners.every(row => row.horse_no === null && row.frame_no === null));
    assert.equal(declarations.records.reduce((count, row) => count + row.diagnoses.length, 0), 76);
    for (const record of declarations.records) {
      assert.equal(record.execution.phase, 'DECLARATIONS');
      assert.equal(record.execution.program_version, '1.0.2');
      assert.ok(record.diagnoses.every(row => row.horse_no === null && row.horse_id && row.horse_name && row.reason));
      assert.ok(record.picks.every(row => row.horse_no === null && row.horse_id && row.mark));
      assert.deepEqual(record.tickets, []);
      assert.equal(record.ticket_status, 'NO_BET');
      assert.ok(record.skip_reason);
      assert.equal(verifyLocalSpecialistRecord(record), true, record.forecaster_id);
    }
    assert.ok(declarations.records.some(row => row.picks.length));
    assert.ok(declarations.records.some(row => row.picks.length === 0 && row.skip_reason));
    assert.equal(verifyDeclarations(declarations, declarations.race_id), declarations);
    const path = join(options.directory, declarations.race_id, 'declarations-v1.json');
    const before = await readFile(path, 'utf8');
    const rerun = await runForecastPanel({ ...options, now: () => options.rawRacecard.off_at });
    assert.deepEqual(rerun.declarations, declarations);
    assert.deepEqual(rerun.roundtable, roundtable);
    assert.equal(await readFile(path, 'utf8'), before);
  } finally { globalThis.fetch = previousFetch; }
});

test('public declaration verification rejects self-rehashed numeric identities, ID swaps, phase changes and numbered bets', async t => {
  const { declarations } = await runDeclarations(t);
  for (const mutate of [
    value => { value.runners[0].horse_no = 1; },
    value => { value.runners[0].frame_no = 1; },
    value => { value.runners[0].horse_id = value.runners[1].horse_id; },
    value => { value.records[0].diagnoses[0].horse_no = 1; },
    value => { value.records[0].diagnoses[0].horse_id = value.records[0].diagnoses[1].horse_id; },
    value => { value.records[0].picks[0].horse_id = value.records[0].diagnoses[1].horse_id; },
    value => { value.records[0].execution.phase = 'FINAL'; },
    value => { value.records[0].tickets = [{ type: 'WIN', horse_nos: [1], stake_yen: 100 }]; },
    value => { value.records[0].skip_reason = ''; },
    value => { value.records.pop(); },
    value => { value.records[0] = value.records[1]; },
    value => { value.race_id = '20261129-JRA-TOKYO-11'; },
  ]) {
    const changed = structuredClone(declarations); mutate(changed);
    assert.throws(() => verifyDeclarations(rehash(changed), changed.race_id), /provenance or public horse identity/);
  }
});

test('replay rejects phase forgery even when the retained phase and input hashes are recomputed', async t => {
  const { declarations } = await runDeclarations(t);
  const record = structuredClone(declarations.records[0]);
  record.execution.phase = 'FINAL';
  record.execution.replay_input.phase = 'FINAL';
  record.execution.replay_input_sha256 = sha(record.execution.replay_input);
  const input = localProgramInput(record.execution.method, record.execution.replay_input.card, []);
  record.execution.input_sha256 = sha({ program_id: record.execution.program_id,
    program_version: record.execution.program_version, phase: 'FINAL', input });
  assert.equal(inspectLocalSpecialistRecord(record).status, 'EXECUTION_CLOCK_MISMATCH');
});
