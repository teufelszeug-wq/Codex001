// Synthetic storage/CLI equivalence checks; not live predictions or API successes.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { gzipSync, gunzipSync } from 'node:zlib';
import { readFeedbackContext } from '../../scripts/feedback_context_io.mjs';

const panel = fileURLToPath(new URL('../../scripts/run_forecast_panel.mjs', import.meta.url));
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
async function directory(t) {
  const path = await mkdtemp(join(tmpdir(), 'prism-feedback-storage-'));
  t.after(() => rm(path, { recursive: true, force: true }));
  return path;
}
function fixture() {
  const date = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA',
    race_id: `${date.replaceAll('-', '')}-JRA-TOKYO-11`, race_name: '合成圧縮検証',
    race_date: date, venue: '東京', race_no: 11, entry_stage: 'DRAW_CONFIRMED',
    off_at: `${date}T15:40:00+09:00`, captured_at: new Date(Date.now() - 120000).toISOString(),
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-storage',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2].map(n => ({ horse_no: n, frame_no: n, horse_id: String(2021000000 + n),
      horse_name: `合成馬${n}`, jockey_name: `合成騎手${n}`, status: 'DECLARED',
      official_rating: 120 - n * 10, win_odds: n * 3, history: [] })) };
  const context = { schema: 'prism.local_feedback_context/v1', current_race_id: card.race_id,
    racecard_source_sha256: card.source_sha256, source_database_sha256: 'e'.repeat(64),
    as_of: new Date(Date.now() - 60000).toISOString(), reviews: [], validated_calibration_candidates: [],
    usage: 'AUDIT_CONTEXT_NOT_SCORE_ADOPTION' };
  return { card, context };
}

test('raw and gzip CLI executions have identical canonical and specialist program inputs', async t => {
  const dir = await directory(t), { card, context } = fixture();
  const cardPath = join(dir, 'racecard.json'), raw = join(dir, 'raw.json'), zipped = join(dir, 'compressed.json.gz');
  const bytes = Buffer.from(`${JSON.stringify(context, null, 3)}\n`);
  await writeFile(cardPath, JSON.stringify(card));
  await writeFile(raw, bytes);
  await writeFile(zipped, gzipSync(bytes));
  const originals = [cardPath, raw, zipped];
  const before = await Promise.all(originals.map(async p => sha(await readFile(p))));
  assert.equal(sha(gunzipSync(await readFile(zipped))), sha(bytes));
  const finals = [];
  for (const [index, input] of [raw, zipped].entries()) {
    const out = join(dir, `run${index}`);
    const result = spawnSync(process.execPath, [panel, '--card', cardPath, '--out', out,
      '--feedback-context', input, '--model', 'specialists'], {
      encoding: 'utf8', env: { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '' }, timeout: 30000,
    });
    assert.equal(result.status, 0, result.stderr);
    const summary = JSON.parse(result.stdout);
    assert.equal(summary.api_records, 0);
    assert.equal(summary.local_specialist_records, 19);
    finals.push(JSON.parse(await readFile(join(out, card.race_id, 'v2.json'), 'utf8')));
  }
  assert.equal(finals[0].metadata.input_sha256, finals[1].metadata.input_sha256);
  assert.deepEqual(finals[0].metadata.learning_context, finals[1].metadata.learning_context);
  // Separate actual processes retain their real execution times. as_of is
  // replay provenance; canonical scoring inputs have their own verified hash.
  const replayInputs = ({ as_of, ...inputs }) => inputs;
  const inputs = final => final.records.map(r => ({ id: r.forecaster_id,
    program: r.execution.program_id, version: r.execution.program_version,
    implementation: r.execution.implementation_sha256, input: r.execution.input_sha256,
    replay: replayInputs(r.execution.replay_input), picks: r.picks, tickets: r.tickets }));
  assert.deepEqual(inputs(finals[0]), inputs(finals[1]));
  assert.deepEqual(await Promise.all(originals.map(async p => sha(await readFile(p)))), before);
});

test('raw priority requires exactly matching restored bytes and fails on conflicting siblings', async t => {
  const dir = await directory(t), raw = join(dir, 'context.json'), zipped = `${raw}.gz`;
  const bytes = Buffer.from('{ "test": "日本語" }\n');
  await writeFile(raw, bytes);
  await writeFile(zipped, gzipSync(bytes));
  assert.deepEqual(await readFeedbackContext(zipped), { test: '日本語' });
  await writeFile(zipped, gzipSync(Buffer.from('{"test":"日本語"}\n')));
  await assert.rejects(readFeedbackContext(raw), /bytes disagree/);
});

test('wrong suffix/magic, corruption, expanded limit and invalid UTF-8 fail closed', async t => {
  const dir = await directory(t);
  for (const [name, bytes, pattern, options] of [
    ['raw.json', gzipSync(Buffer.from('{}')), /extension\/magic/],
    ['plain.json.gz', Buffer.from('{}'), /extension\/magic/],
    ['other.txt', Buffer.from('{}'), /requires/],
    ['broken.json.gz', gzipSync(Buffer.from('{}')).subarray(0, -3), /invalid.*gzip/],
    ['large.json.gz', gzipSync(Buffer.from(' '.repeat(2048) + '{}')), /oversized/, { maxExpandedBytes: 1024 }],
    ['utf8.json', Buffer.from([0x7b, 0x22, 0xff, 0x22, 0x3a, 0x31, 0x7d]), /encoded data/],
  ]) {
    const path = join(dir, name);
    await writeFile(path, bytes);
    await assert.rejects(readFeedbackContext(path, options), pattern);
  }
});

test('race, card source, DB source and namespaced entry stage bind CLI input identities', async t => {
  const dir = await directory(t), { card, context } = fixture();
  const path = join(dir, `feedback-context-numbered-v2-${card.source_sha256}.json.gz`);
  for (const mutate of [
    x => { x.current_race_id = 'OTHER'; }, x => { x.racecard_source_sha256 = 'a'.repeat(64); },
    x => { x.source_database_sha256 = 'invalid'; },
  ]) {
    const value = structuredClone(context);
    mutate(value);
    await writeFile(path, gzipSync(Buffer.from(JSON.stringify(value))));
    await assert.rejects(readFeedbackContext(path, { card }), /identity/);
  }
  await writeFile(path, gzipSync(Buffer.from(JSON.stringify(context))));
  await assert.rejects(readFeedbackContext(path, { card: { ...card, entry_stage: 'DECLARATIONS' } }), /entry_stage/);
  await assert.rejects(readFeedbackContext(path, { card: { ...card, entry_stage: 'UNKNOWN' } }), /entry_stage/);
});
