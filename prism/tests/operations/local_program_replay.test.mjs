// Synthetic racecards prove executable provenance, never real-race accuracy.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { executeLocalProgram, localProgramInput, getLocalProgramVersion } from '../../src/operations/local_specialist_programs.mjs';
import * as legacyProgram from '../../src/operations/local_specialist_programs_v1_0_0.mjs';
import * as legacyProbability from '../../src/operations/local_win_probabilities_v1_0_0.mjs';
import { inspectLocalSpecialistRecord, verifyLocalSpecialistRecord } from '../../src/operations/local_program_provenance.mjs';
import { verifyLocalWinProbabilities } from '../../src/operations/local_win_probabilities.mjs';
import { forecastSpecialist, loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { verifyRacecard } from '../../src/operations/forecast_panel.mjs';
import { createPreRaceLedger, verifyForecastRecord } from '../../src/operations/forecast_history.mjs';

const NOW = '2026-11-28T10:00:00+09:00';
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const roster = await loadForecastRoster();
const agentFor = method => roster.forecasters.find(row => row.method === method);
function cardFixture() {
  return verifyRacecard({ schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: '20261129-JRA-TOKYO-12',
    race_name: '架空の計算再現試験', race_date: '2026-11-29', venue: '東京', race_no: 12,
    off_at: '2026-11-29T15:40:00+09:00', captured_at: '2026-11-28T09:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-replay', source_verified: true,
    source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'b'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2, 3, 4].map(n => ({ horse_no: n, frame_no: n, horse_name: `再現試験馬${n}`,
      horse_id: `202200000${n}`, jockey_name: `試験騎手${n}`, official_rating: 125 - 3 * n,
      win_odds: 4 * n, status: 'DECLARED', pedigree: { sire: '共通の試験父' },
      history: [0, 1, 2].map(k => ({ date: `2026-0${9 - k}-10`, venue: '東京', surface: 'TURF',
        distance_m: 2400, finish: n + k, field_size: 12, rating: 123 - 3 * n - k,
        first_call: n + 1, last_3f: 33 + n / 5, jockey_name: `試験騎手${n}` })) })) });
}
async function fresh(method = 'ability', card = cardFixture(), evidence = []) {
  const agent = agentFor(method);
  const record = { forecaster_id: agent.id, ...await forecastSpecialist({ agent, card, evidence,
    now: () => NOW, phase: 'FINAL', localProgram: true }) };
  return { agent, card, evidence, record };
}
function ledgerArgs({ card, record }) {
  return { race_id: card.race_id, race_name: card.race_name, off_at: card.off_at,
    runners: card.active_runners, records: [record], saved_at: NOW, source_refs: [card.official_url] };
}
async function oldFixture() {
  const input = await fresh();
  const old = legacyProgram.executeLocalProgram({ agent: input.agent, card: input.card,
    evidence: [], asOf: NOW, phase: 'FINAL' });
  const { probability_model: _model, win_probabilities: _probabilities, ...record } = input.record;
  record.execution = { ...record.execution, ...old.trace };
  delete record.execution.replay_input;
  delete record.execution.replay_input_sha256;
  const marks = new Map(record.picks.map(row => [row.horse_no, row.mark]));
  record.diagnoses = old.diagnoses.map(row => ({ ...row, mark: marks.get(row.horse_no) ?? null }));
  return { ...input, record };
}

test('replays all nineteen specialist outputs, marks and passes from retained original inputs with no API', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('API and network forbidden'); };
  try {
    const results = await Promise.all(roster.forecasters.map(agent => fresh(agent.method)));
    for (const { record, card, evidence } of results) {
      assert.equal(verifyLocalSpecialistRecord(record), true, record.forecaster_id);
      assert.equal(verifyLocalSpecialistRecord(record, { card, evidence }), true, record.forecaster_id);
      assert.equal(inspectLocalSpecialistRecord(record).status, 'ALGORITHM_REPLAY_VERIFIED');
      assert.equal(record.execution.program_version, '1.0.1');
      assert.equal(record.execution.response_id, undefined);
      assert.equal(record.execution.validation.predictive_performance, 'UNVALIDATED');
    }
  } finally { globalThis.fetch = originalFetch; }
});

test('compares real supplemental calculations as well as reasoned missing-evidence passes', async () => {
  const components = {
    video: { start: 70, trip: 80, response: 90 }, stable: { condition: 70, specificity: 80, reliability: 90 },
    track_bias: { lane_fit: 70, style_fit: 80, sample_reliability: 90 },
    weather: { wet_fit: 70, forecast_wetness: 80, forecast_reliability: 90 },
    workout: { clock: 70, movement: 80, load: 90 }, learning: { base: 70, adjustment: 2 },
  };
  for (const [method, values] of Object.entries(components)) {
    const card = cardFixture();
    const evidence = card.active_runners.map((horse, index) => ({ method, horse_no: horse.horse_no,
      reason: '実映像や取材ではない合成観察。', source_url: `https://example.org/replay/${method}/${horse.horse_no}`,
      available_at: '2026-11-28T08:00:00+09:00',
      components: Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value - index])),
      ...(method === 'video' ? { observation_status: 'PARTIAL_VIEWED', video_interval: { start_seconds: 0, end_seconds: 20 } } : {}),
      ...(method === 'learning' ? { learning_validation: { status: 'HOLDOUT_VALIDATED', races: 20,
        brier_improvement: .01, log_loss_improvement: .01, validated_at: '2026-11-27T20:00:00+09:00',
        last_race_date: '2026-11-26' } } : {}) }));
    const { record } = await fresh(method, card, evidence);
    assert.equal(verifyLocalSpecialistRecord(record, { card, evidence }), true, method);
    assert.ok(record.diagnoses.every(row => Number.isFinite(row.score)), method);
    assert.ok(record.picks.length, method);
  }
});

test('rejects arbitrary scores despite valid descriptors and a newly recomputed ledger content hash', async () => {
  const input = await fresh(), before = structuredClone(input.record);
  input.record.diagnoses[0].score += 1;
  assert.equal(inspectLocalSpecialistRecord(input.record).status, 'PROGRAM_OUTPUT_MISMATCH');
  const fake = { ...ledgerArgs(input), schema: 'prism.forecast_history/v1', version: 1, status: 'PRE_UNATTESTED' };
  const selfHashed = { ...fake, content_sha256: hash(fake) };
  assert.doesNotThrow(() => verifyForecastRecord(selfHashed, fake.race_id, 1), 'ordinary stored content check remains distinct');
  assert.throws(() => createPreRaceLedger(ledgerArgs(input)), /local specialist program execution evidence/);
  assert.equal(verifyLocalSpecialistRecord(before), true);
});

test('replays actual decisions and refuses forged picks, marks, stakes, tickets or pass statuses', async () => {
  const { record } = await fresh();
  for (const mutate of [r => { r.picks.reverse(); }, r => { r.picks[0].mark = '☆'; },
    r => { r.diagnoses[0].mark = null; }, r => { r.tickets[0].horse_nos = [4]; },
    r => { r.tickets[0].stake_yen = 200; }, r => { r.stake_yen = 200; },
    r => { r.ticket_status = 'NO_BET'; }, r => { r.skip_reason = '根拠をすり替え'; },
    r => { r.decision_status = 'PASSED_WITH_REASON'; }]) {
    const corrupt = structuredClone(record); mutate(corrupt);
    assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'PROGRAM_DECISION_MISMATCH');
  }
});

test('retained inputs, their projected hashes and caller-supplied originals must all agree', async () => {
  const { record, card } = await fresh();
  const corrupt = structuredClone(record);
  corrupt.execution.replay_input.card.active_runners[0].official_rating = 100;
  assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'REPLAY_INPUT_MISMATCH');
  corrupt.execution.replay_input_sha256 = hash(corrupt.execution.replay_input);
  assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'PROGRAM_INPUT_MISMATCH');
  const input = localProgramInput('ability', corrupt.execution.replay_input.card, []);
  corrupt.execution.input_sha256 = hash({ program_id: corrupt.execution.program_id,
    program_version: corrupt.execution.program_version, phase: corrupt.execution.phase, input });
  assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'PROGRAM_OUTPUT_MISMATCH');
  assert.equal(inspectLocalSpecialistRecord(corrupt, { card }).status, 'REPLAY_INPUT_MISMATCH');
  assert.equal(inspectLocalSpecialistRecord(record, { evidence: [{ method: 'ability' }] }).status, 'REPLAY_INPUT_MISMATCH');
  delete corrupt.execution.replay_input;
  delete corrupt.execution.replay_input_sha256;
  assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'REPLAY_INPUT_REQUIRED');
});

test('preserves legacy source bytes and resolves 1.0.0 receipts only through their actual archived algorithm', async () => {
  const input = await oldFixture(), before = structuredClone(input.record);
  const archivedSource = readFileSync(new URL('../../src/operations/local_specialist_programs_v1_0_0.mjs', import.meta.url), 'utf8');
  assert.match(archivedSource, /const VERSION = '1\.0\.0'/);
  assert.deepEqual(getLocalProgramVersion('ability', '1.0.0'), legacyProgram.getLocalProgram('ability'));
  assert.equal(inspectLocalSpecialistRecord(input.record).status, 'LEGACY_DESCRIPTOR_ONLY');
  assert.equal(verifyLocalSpecialistRecord(input.record, { card: input.card, evidence: [] }), true);
  assert.deepEqual(input.record, before);
  // Existing stored history stays readable, without manufacturing replay inputs.
  const payload = { schema: 'prism.forecast_history/v1', race_id: input.card.race_id, version: 1,
    records: [input.record], saved_at: NOW };
  const saved = { ...payload, content_sha256: hash(payload) };
  assert.equal(verifyForecastRecord(saved, payload.race_id, 1), saved);
  assert.throws(() => createPreRaceLedger(ledgerArgs(input)), /local specialist program execution evidence/);
});

test('verifies legacy probability originals with original cards, without relabelling or enriching them', async () => {
  const input = await oldFixture();
  const record = { ...input.record, ...legacyProbability.buildLocalWinProbabilities({
    record: input.record, card: input.card, evidence: [], asOf: NOW }) };
  const before = structuredClone(record);
  assert.equal(record.probability_model.model_version, '1.0.0');
  assert.equal(record.probability_model.status, 'AVAILABLE');
  assert.equal(verifyLocalWinProbabilities(record), false, 'descriptor-only old receipts do not acquire replay proof');
  assert.equal(verifyLocalWinProbabilities(record, { card: input.card }), true);
  assert.deepEqual(record, before);
  record.diagnoses[0].score += 1;
  assert.equal(verifyLocalWinProbabilities(record, { card: input.card }), false);
});

test('unknown program versions and implementation hashes cannot become formal replay receipts', async () => {
  const { record } = await fresh();
  for (const [field, value, status] of [['program_version', '99.0.0', 'UNKNOWN_LOCAL_PROGRAM_VERSION'],
    ['implementation_sha256', 'f'.repeat(64), 'UNKNOWN_LOCAL_PROGRAM_IMPLEMENTATION']]) {
    const corrupt = structuredClone(record); corrupt.execution[field] = value;
    assert.equal(inspectLocalSpecialistRecord(corrupt).status, status);
    assert.equal(verifyLocalWinProbabilities(corrupt), false);
  }
  for (const [field, value] of [['model_version', '99.0.0'], ['implementation_sha256', 'f'.repeat(64)]]) {
    const corrupt = structuredClone(record); corrupt.probability_model[field] = value;
    assert.equal(verifyLocalWinProbabilities(corrupt), false);
  }
});

test('rejects invalid clocks, future history availability, unzoned observations and unknown phases', async () => {
  const { record, card, agent } = await fresh();
  for (const value of [null, 'bad-clock', '2026-11-28T09:00:00', '2026-11-28T11:00:00+09:00']) {
    const future = structuredClone(card); future.active_runners[0].history[0].available_at = value;
    assert.throws(() => executeLocalProgram({ agent, card: future, asOf: NOW }), /leaks/);
  }
  const noCapture = structuredClone(card); delete noCapture.captured_at;
  assert.throws(() => executeLocalProgram({ agent, card: noCapture, asOf: NOW }), /valid clock/);
  assert.throws(() => executeLocalProgram({ agent, card, asOf: NOW, phase: 'AFTER_RESULT' }), /phase/);
  assert.throws(() => executeLocalProgram({ agent, card, asOf: NOW, evidence: [{ method: 'stable',
    source_url: 'https://example.org/synthetic', available_at: '2026-11-28T08:00:00' }] }), /unavailable/);
  for (const finished of ['2026-11-28T09:00:00+09:00', card.off_at, 'bad-clock']) {
    const corrupt = structuredClone(record); corrupt.execution.finished_at = finished;
    assert.equal(inspectLocalSpecialistRecord(corrupt).status, 'EXECUTION_CLOCK_MISMATCH');
  }
});

test('re-hashing arbitrary scores and softmax outputs does not prove the specialist executed them', async () => {
  const { record } = await fresh();
  const corrupt = structuredClone(record);
  corrupt.diagnoses[0].score += 1;
  const inputs = corrupt.diagnoses.map(({ horse_no, horse_name, score }) => ({ horse_no, horse_name, score }))
    .sort((a, b) => a.horse_no - b.horse_no);
  corrupt.probability_model.input_scores_sha256 = hash(inputs);
  const maximum = Math.max(...inputs.map(row => row.score)), temperature = corrupt.probability_model.parameters.temperature;
  const weights = inputs.map(row => Math.exp((row.score - maximum) / temperature));
  const total = weights.reduce((sum, value) => sum + value, 0);
  corrupt.win_probabilities = Object.fromEntries(inputs.map((row, index) => [String(row.horse_no), weights[index] / total]));
  assert.equal(verifyLocalWinProbabilities(corrupt), false);
  corrupt.win_probabilities = null;
  corrupt.probability_model.status = 'UNAVAILABLE';
  corrupt.probability_model.reason = 'PROGRAM_PROVENANCE_MISMATCH';
  assert.equal(verifyLocalWinProbabilities(corrupt), false, 'unavailable metadata does not certify false input calculations');
});
