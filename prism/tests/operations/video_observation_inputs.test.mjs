// All records in this file are synthetic boundary tests, not video observations.
import test from 'node:test';
import assert from 'node:assert/strict';
import { validateVideoObservationInputs } from '../../src/operations/video_observation_inputs.mjs';

const card = { race_id: '20301129-JRA-TOKYO-12', race_date: '2030-11-29',
  off_at: '2030-11-29T15:40:00+09:00', active_runners: [{ horse_no: 8, horse_name: '架空映像馬' }] };
const asOf = '2030-11-29T10:00:00+09:00';
const fixture = () => ({ schema: 'prism.local_video_evidence/v1', evidence_id: 'SYNTHETIC-VIDEO',
  race_id: card.race_id, horse_no: 8, horse_name: '架空映像馬',
  source_url: 'https://jra.webcdn.stream.ne.jp/web/jra/onetag2020/eqPcPlayer2.html?target=synthetic',
  source_date: '2030-11-26', checked_at: '2030-11-29T09:30:00+09:00',
  status: 'PARTIAL_REVIEW', method: 'BROWSER_VISUAL_SAMPLES', material_kind: 'REAL',
  whole_video_review_verified: false, video_duration_seconds: 40,
  frames: [{ sha256: 'f'.repeat(64) }], confirmed_intervals: [{ start_seconds: 8.9, end_seconds: 8.9 }],
  observations: [{ start_seconds: 8.9, end_seconds: 8.9, fact: '合成試験の単一時点の確認。' }] });

test('retains an explicitly partial sample as unscored evidence without inferring the gaps', () => {
  const record = fixture(), before = structuredClone(record);
  assert.equal(validateVideoObservationInputs([record], card, asOf)[0], record);
  assert.deepEqual(record, before);
  const continuousClaim = fixture();
  continuousClaim.observations[0].end_seconds = 10;
  assert.throws(() => validateVideoObservationInputs([continuousClaim], card, asOf), /actually confirmed samples/);
});

test('rejects page-only, wrong-horse, future, duplicate and invented-score observations', () => {
  for (const mutate of [r => { r.status = 'PAGE_ONLY'; }, r => { r.horse_no = 9; },
    r => { r.checked_at = card.off_at; }, r => { r.source_date = '2030-11-30'; },
    r => { r.source_url = 'https://example.test/video'; }, r => { r.score = 99; },
    r => { r.whole_video_review_verified = true; }, r => { r.frames = []; }]) {
    const record = fixture(); mutate(record);
    assert.throws(() => validateVideoObservationInputs([record], card, asOf), /unverified or unavailable/);
  }
  assert.throws(() => validateVideoObservationInputs([fixture(), fixture()], card, asOf), /unverified or unavailable/);
});

const localFixture = () => ({ ...fixture(), method: 'LOCAL_OPENCV_FRAME_SAMPLING',
  source_url: 'https://www.jra.go.jp/keiba/g1/jc/movie.html',
  video_sha256: 'a'.repeat(64), api_requests: 0, verified_playback_seconds: 0,
  semantic_horse_analysis_verified: false, fps: 30,
  requested_interval: { start_seconds: 0, end_seconds: 10 },
  frames: [{ sha256: 'f'.repeat(64), frame_index: 267, approx_seconds: 8.9 }] });

test('accepts local decoded point observations as unscored evidence', () => {
  const record = localFixture(), before = structuredClone(record);
  assert.equal(validateVideoObservationInputs([record], card, asOf)[0], record);
  assert.deepEqual(record, before);
});

test('rejects local hash omissions, unobserved times, and continuous claims', () => {
  for (const mutate of [r => { delete r.video_sha256; }, r => { r.frames[0].frame_index = 268; },
    r => { r.frames[0].approx_seconds = 8; }, r => { r.verified_playback_seconds = 10; },
    r => { r.semantic_horse_analysis_verified = true; }, r => { r.requested_interval.end_seconds = 41; },
    r => { r.confirmed_intervals[0].end_seconds = 9; r.observations[0].end_seconds = 9; }]) {
    const record = localFixture(); mutate(record);
    assert.throws(() => validateVideoObservationInputs([record], card, asOf), /local video observation/);
  }
  const late = localFixture(); late.checked_at = card.off_at;
  assert.throws(() => validateVideoObservationInputs([late], card, asOf), /unverified or unavailable/);
});
