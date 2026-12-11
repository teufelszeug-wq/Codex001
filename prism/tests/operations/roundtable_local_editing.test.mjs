import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { loadForecastRoster } from '../../src/operations/specialist_forecasts.mjs';
import { buildRoundtable, validateRoundtable } from '../../src/operations/roundtable.mjs';

function card() {
  return {
    schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: '20261129-JRA-TOKYO-12',
    race_name: '架空ジャパンカップ・合成試験', race_date: '2026-11-29', venue: '東京', race_no: 12,
    off_at: '2026-11-29T15:40:00+09:00', captured_at: '2026-11-28T12:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic', source_verified: true,
    source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2, 3].map(horse_no => ({ horse_no, frame_no: horse_no,
      horse_name: `架空馬${horse_no}`, horse_id: String(2020000000 + horse_no),
      jockey_name: '架空騎手', status: 'DECLARED', official_rating: 120 - horse_no * 5,
      win_odds: horse_no * 7, pedigree: { sire: '架空父' },
      history: [{ date: '2026-10-20', venue: '東京', surface: 'TURF', distance_m: 2400,
        finish: horse_no, field_size: 10, rating: 120 - horse_no * 5,
        first_call: horse_no, last_3f: 33 + horse_no, jockey_name: '架空騎手' }],
    })),
  };
}

test('major-race editing adds distinct topics while preserving diagnosis, bets and source identity', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'prism-local-dialogue-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  let timestamp = Date.parse('2026-11-28T18:00:00+09:00');
  const now = () => new Date(timestamp++).toISOString();
  const { initial, final, roundtable } = await runForecastPanel({ rawRacecard: card(), directory, now });
  const roster = await loadForecastRoster();
  assert.deepEqual(roundtable.topics.map(row => row.id), [
    'DIAGNOSIS', 'COURSE', 'INFORMATION', 'CASE', 'PEDIGREE', 'RIDER', 'RISK', 'BETS',
  ]);
  assert.equal(roundtable.generation.independent_model_utterances, false);
  assert.equal(roundtable.generation.evidence_provenance_schema, 'prism.roundtable_evidence_provenance/v2');
  assert.ok(roundtable.topics.flatMap(row => row.turns).every(turn =>
    turn.character_id === turn.speaker_id && turn.generation_mode === 'PROGRAM_ASSEMBLED'));
  assert.equal(new Set(roundtable.topics.find(row => row.id === 'BETS').turns
    .filter(row => row.execution_id).map(row => row.speaker_id)).size, 19);
  assert.ok(!roundtable.topics.flatMap(row => row.turns).some(row => row.text.startsWith('私の')));
  assert.equal(validateRoundtable(roundtable, initial, roster), roundtable);
  const deceptive = structuredClone(roundtable);
  deceptive.generation.independent_model_utterances = true;
  assert.throws(() => validateRoundtable(deceptive, initial, roster), /must not claim independent/);
  assert.throws(() => buildRoundtable({ initial, comparison: final.metadata.review, roster, now,
    extraTopics: ['RISK', 'RISK'] }), /duplicate additional/);
  const missing = structuredClone(roundtable);
  missing.topics = missing.topics.filter(row => row.id !== 'COURSE');
  assert.throws(() => validateRoundtable(missing, initial, roster), /five-topic coverage/);

  await t.test('binds every utterance to the cached canonical settings without certifying a live recheck', async () => {
    const profiles = JSON.parse(await readFile(new URL('../../data/operations/character_profiles_20261129.json', import.meta.url)));
    const roles = JSON.parse(await readFile(new URL('../../data/operations/character_roles_20261123.json', import.meta.url)));
    const participants = roundtable.character_registry.participants;
    assert.equal(participants.length, 20);
    const editor = participants.find(row => row.speaker_id === 'PRISM-EDITOR-01');
    const rio = participants.find(row => row.speaker_id === 'RIO-REPORTER-01');
    assert.equal(editor.profile_status, '確定');
    assert.match(editor.character_provenance.canonical_role, /^司会。/);
    assert.equal(rio.role, '新人記者');
    assert.match(rio.character_provenance.canonical_role, /^司会ではなく質問/);
    assert.equal(participants.filter(row => row.character_provenance.voice_status === 'SOURCE_CONFIRMED').length, 2);
    assert.equal(participants.filter(row => row.character_provenance.voice_status === 'UNCONFIRMED').length, 18);
    const statistician = participants.find(row => row.speaker_id === 'RIO-DATA-01');
    assert.equal(statistician.character_provenance.confirmed_voice, null);
    assert.equal(statistician.profile_status, '要照合');
    assert.equal(participants.find(row => row.speaker_id === 'HONSHI').profile_status, 'EDITORIAL_SLOT');
    for (const turn of roundtable.topics.flatMap(topic => topic.turns)) {
      const provenance = turn.character_provenance;
      assert.equal(provenance.settings_version, roundtable.character_registry.settings_version);
      assert.equal(provenance.profile_snapshot.source_checked_at, profiles.source_checked_at);
      if (turn.speaker_id !== 'HONSHI') {
        assert.equal(provenance.role_snapshot.captured_at, roles.captured_at);
        assert.ok(roles.rows.some(row => row.url === provenance.canonical_page_url));
      } else assert.equal(provenance.role_snapshot, null);
      assert.notEqual(provenance.profile_snapshot.source_checked_at, roundtable.recorded_at);
      assert.equal(provenance.source_access.mode, 'CACHE_REUSED');
      assert.equal(provenance.source_access.live_status, 'NOT_RECHECKED');
      assert.equal(provenance.source_access.observed_at, null);
      assert.equal(turn.evidence_basis.initial_sha256, initial.content_sha256);
      assert.equal(turn.evidence_basis.initial_execution_id, turn.execution_id ?? null);
    }
  });

  await t.test('rejects altered or missing utterance provenance, invented voices and refreshed source times', () => {
    for (const mutate of [
      value => { delete value.topics[0].turns[0].character_provenance; },
      value => { value.topics[0].turns[0].character_provenance.canonical_page_url = 'https://example.com/invented'; },
      value => { value.topics[0].turns[0].character_provenance.profile_snapshot.source_checked_at = value.recorded_at; },
      value => { value.topics[0].turns[0].character_provenance.settings_version = 'f'.repeat(64); },
      value => { value.topics[0].turns[0].character_provenance.confirmed_voice = 'invented'; },
      value => { value.topics[0].turns[0].evidence_basis.initial_execution_id = 'invented'; },
      value => { delete value.topics[0].turns[0].evidence_basis.source_initial_execution_ids; },
      value => { value.topics[0].turns[0].evidence_basis.source_initial_execution_ids = []; },
      value => { value.topics[0].turns[0].evidence_basis.source_scope = 'SPEAKER_FORECAST'; },
      value => { delete value.generation.evidence_provenance_schema; },
      value => { value.topics[0].turns[0].character_id = 'RIO-REPORTER-01'; },
      value => { value.topics[0].turns[0].generation_mode = 'INDEPENDENT_MODEL'; },
      value => { value.character_registry.participants[0].profile_status = null; },
    ]) {
      const corrupt = structuredClone(roundtable);
      mutate(corrupt);
      assert.throws(() => validateRoundtable(corrupt, initial, roster), /provenance|canonical cached sources/);
    }
  });

  await t.test('ties every editorial turn to the frozen initial panel without borrowing final executions', () => {
    const initialIds = initial.records.map(record => record.execution_id);
    const finalId = final.records[0].execution_id;
    assert.ok(!initialIds.includes(finalId));
    for (const turn of roundtable.topics.flatMap(topic => topic.turns)) {
      assert.deepEqual(turn.evidence_basis.source_initial_execution_ids,
        turn.execution_id ? [turn.execution_id] : initialIds);
      assert.equal(turn.evidence_basis.source_scope,
        turn.execution_id ? 'SPEAKER_FORECAST' : 'INITIAL_PANEL_CONTEXT');
      if (!turn.execution_id) assert.equal(turn.evidence_basis.initial_execution_id, null);
    }
    for (const ids of [[finalId], [initialIds[0]], [...initialIds, initialIds[0]]]) {
      const corrupt = structuredClone(roundtable);
      corrupt.topics[0].turns[0].evidence_basis.source_initial_execution_ids = ids;
      assert.throws(() => validateRoundtable(corrupt, initial, roster), /evidence provenance/);
    }
    const previous = structuredClone(roundtable);
    delete previous.generation.evidence_provenance_schema;
    for (const turn of previous.topics.flatMap(topic => topic.turns)) {
      delete turn.evidence_basis.source_scope;
      delete turn.evidence_basis.source_initial_execution_ids;
    }
    const original = JSON.stringify(previous);
    assert.equal(validateRoundtable(previous, initial, roster), previous);
    assert.equal(JSON.stringify(previous), original);
    const duplicateInitial = structuredClone(initial);
    duplicateInitial.records[1].execution_id = duplicateInitial.records[0].execution_id;
    assert.throws(() => buildRoundtable({ initial: duplicateInitial, comparison: final.metadata.review, roster, now }),
      /initial execution IDs missing or duplicated/);
  });

  await t.test('uses the canonical cache when roster character metadata is missing and records reauthentication gaps', () => {
    const incomplete = structuredClone(roster);
    for (const person of [incomplete.facilitator, ...incomplete.forecasters]) {
      delete person.profile_status;
      delete person.specialty;
      delete person.role;
    }
    const sourceAccess = { mode: 'CACHE_REUSED', live_status: 'REAUTH_REQUIRED', observed_at: null,
      error_code: 'UNAUTHORIZED', evidence_ref: 'private/source-access-receipt.json#/notion' };
    const rebuilt = buildRoundtable({ initial, comparison: final.metadata.review, roster: incomplete, now,
      characterSourceAccess: sourceAccess });
    assert.equal(validateRoundtable(rebuilt, initial, incomplete), rebuilt);
    assert.deepEqual(validateRoundtable(JSON.parse(JSON.stringify(rebuilt)), initial, incomplete), rebuilt);
    assert.equal(rebuilt.character_registry.participants[0].profile_status, '確定');
    assert.ok(rebuilt.topics.flatMap(topic => topic.turns).every(turn =>
      turn.character_provenance.source_access.live_status === 'REAUTH_REQUIRED'));
    assert.throws(() => buildRoundtable({ initial, comparison: final.metadata.review, roster, now,
      characterSourceAccess: { live_status: 'LIVE_VERIFIED' } }), /cached source accurately/);
    assert.throws(() => buildRoundtable({ initial, comparison: final.metadata.review, roster, now,
      characterSourceAccess: { live_status: 'REAUTH_REQUIRED' } }), /cached source accurately/);
    assert.throws(() => buildRoundtable({ initial, comparison: final.metadata.review, roster, now,
      characterSourceAccess: { verified_live: true } }), /cached source accurately/);
  });

  await t.test('reads legacy originals without adding new provenance or changing the stored object', () => {
    const legacy = structuredClone(roundtable);
    delete legacy.generation.character_provenance_schema;
    delete legacy.generation.evidence_provenance_schema;
    legacy.character_registry = { version: legacy.character_registry.version,
      source: legacy.character_registry.source, participants: legacy.character_registry.participants.map(row => ({
        speaker_id: row.speaker_id, name: row.name, specialty: row.specialty, profile_status: row.profile_status,
      })) };
    for (const turn of legacy.topics.flatMap(topic => topic.turns)) {
      delete turn.character_provenance;
      delete turn.evidence_basis;
    }
    const original = JSON.stringify(legacy);
    assert.equal(validateRoundtable(legacy, initial, roster), legacy);
    assert.equal(JSON.stringify(legacy), original);
    const incompleteExtension = structuredClone(legacy);
    incompleteExtension.generation.evidence_provenance_schema = 'prism.roundtable_evidence_provenance/v2';
    assert.throws(() => validateRoundtable(incompleteExtension, initial, roster), /complete character and turn provenance/);
  });
});
