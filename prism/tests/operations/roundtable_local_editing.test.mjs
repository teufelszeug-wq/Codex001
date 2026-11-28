import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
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
});
