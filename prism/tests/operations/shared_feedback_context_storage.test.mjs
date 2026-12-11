// Synthetic storage checks only; these do not count as live forecasts or API calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, readdir, rename, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { gzipSync, gunzipSync } from 'node:zlib';
import { MAX_FEEDBACK_BYTES, readFeedbackContext, readFeedbackContextBytes } from '../../scripts/feedback_context_io.mjs';

const scripts = fileURLToPath(new URL('../../scripts/', import.meta.url));
const panel = join(scripts, 'run_forecast_panel.mjs');
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const writer = `import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from run_forecast_batch import save_shared_feedback_context_bytes
root, label = Path(sys.argv[2]), sys.argv[3]
value = json.load(sys.stdin)
data = (json.dumps(value, ensure_ascii=False) + '\\n').encode('utf-8')
original = root / ('raw-' + label + '.json')
original.write_bytes(data)
folder = root / 'storage' / label
folder.mkdir(parents=True, exist_ok=True)
selected = save_shared_feedback_context_bytes(folder / 'feedback-context-v3.json.gz', data, minimum_bytes=0)
print(json.dumps({'original': str(original), 'path': str(selected)}))
`;

async function directory(t) {
  const path = await mkdtemp(join(tmpdir(), 'prism-shared-feedback-'));
  t.after(() => rm(path, { recursive: true, force: true }));
  return path;
}

function fixture() {
  const date = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA',
    race_id: `${date.replaceAll('-', '')}-JRA-TOKYO-11`, race_name: '合成共有文脈検証',
    race_date: date, venue: '東京', race_no: 11, entry_stage: 'DRAW_CONFIRMED',
    off_at: `${date}T15:40:00+09:00`, captured_at: new Date(Date.now() - 120000).toISOString(),
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-shared-storage',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2400, direction: 'LEFT' },
    runners: [1, 2].map(n => ({ horse_no: n, frame_no: n, horse_id: String(2021000000 + n),
      horse_name: `合成馬${n}`, jockey_name: `合成騎手${n}`, status: 'DECLARED',
      official_rating: 120 - n * 10, win_odds: n * 3, history: [] })) };
  const context = { schema: 'prism.local_feedback_context/v1', current_race_id: card.race_id,
    racecard_source_sha256: card.source_sha256, source_database_sha256: 'e'.repeat(64),
    as_of: new Date(Date.now() - 60000).toISOString(), reviews: [], validated_calibration_candidates: [],
    storage_probe: { text: '日本語と引用符 " と改行\n', float: 0.0000001, nested: [1, null, true] },
    usage: 'AUDIT_CONTEXT_NOT_SCORE_ADOPTION' };
  return { card, context };
}

async function shared(root, context, label = 'edition1') {
  const result = spawnSync('python3', ['-c', writer, scripts, root, label], {
    input: JSON.stringify(context), encoding: 'utf8', timeout: 30000,
  });
  assert.equal(result.status, 0, result.stderr);
  const paths = JSON.parse(result.stdout);
  const reference = JSON.parse(await readFile(paths.path, 'utf8'));
  assert.equal(reference.schema, 'prism.feedback_context_reference/v1');
  const pool = join(dirname(dirname(paths.path)), '.feedback-context-pool');
  return { ...paths, reference, pool, blob: join(pool, reference.common.file) };
}

async function replaceReference(path, reference) {
  await writeFile(path, `${JSON.stringify(reference)}\n`);
}

test('Python shared writer and JS byte reader preserve every byte and share only common data', async t => {
  const root = await directory(t), { context } = fixture();
  const first = await shared(root, context);
  const secondContext = { ...context, current_race_id: 'ANOTHER-RACE', as_of: '2026-01-01T00:00:00Z',
    racecard_source_sha256: 'a'.repeat(64), source_database_sha256: 'b'.repeat(64) };
  const second = await shared(root, secondContext, 'edition2');
  assert.equal(first.blob, second.blob);
  assert.equal((await readdir(first.pool)).length, 1);
  assert.deepEqual(first.reference.bindings, Object.fromEntries(['as_of', 'current_race_id',
    'racecard_source_sha256', 'source_database_sha256'].map(key => [key, context[key]])));
  for (const saved of [first, second]) {
    const original = await readFile(saved.original);
    assert.deepEqual(await readFeedbackContextBytes(saved.path), original);
    assert.deepEqual(await readFeedbackContextBytes(`${saved.path}.gz`), original);
    assert.equal(sha(original), saved.reference.expanded_sha256);
  }
});

test('shared and raw specialist CLI inputs, provenance and predictions are equal', async t => {
  const root = await directory(t), { card, context } = fixture();
  const saved = await shared(root, context), cardPath = join(root, 'racecard.json');
  await writeFile(cardPath, JSON.stringify(card));
  const originals = [saved.original, saved.path, saved.blob, cardPath];
  const before = await Promise.all(originals.map(async path => sha(await readFile(path))));
  const finals = [];
  for (const [index, input] of [saved.original, saved.path].entries()) {
    const out = join(root, `run${index}`);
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
  const replayInputs = ({ as_of, ...inputs }) => inputs;
  const records = final => final.records.map(record => ({ id: record.forecaster_id,
    program: record.execution.program_id, version: record.execution.program_version,
    implementation: record.execution.implementation_sha256, input: record.execution.input_sha256,
    replay: replayInputs(record.execution.replay_input), picks: record.picks, tickets: record.tickets }));
  assert.deepEqual(records(finals[0]), records(finals[1]));
  assert.deepEqual(await Promise.all(originals.map(async path => sha(await readFile(path)))), before);
});

test('shared bindings and namespaced filenames reject crosscard or stage substitution', async t => {
  const root = await directory(t), { card, context } = fixture(), saved = await shared(root, context);
  assert.deepEqual(await readFeedbackContext(saved.path, { card }), context);
  for (const changed of [{ ...card, race_id: 'OTHER' }, { ...card, source_sha256: 'a'.repeat(64) }]) {
    await assert.rejects(readFeedbackContext(saved.path, { card: changed }), /identity/);
  }
  const named = join(dirname(saved.path), `feedback-context-numbered-v3-${card.source_sha256}-1234567890abcdef.json`);
  await writeFile(named, await readFile(saved.path));
  await assert.rejects(readFeedbackContext(named, { card: { ...card, entry_stage: 'DECLARATIONS' } }), /entry_stage/);
  const wrongSource = join(dirname(saved.path), `feedback-context-numbered-v3-${'a'.repeat(64)}-1234567890abcdef.json`);
  await writeFile(wrongSource, await readFile(saved.path));
  await assert.rejects(readFeedbackContext(wrongSource, { card }), /source identity/);
});

test('reference traversal, hash, size and binding tampering fail closed', async t => {
  const root = await directory(t), { context } = fixture(), saved = await shared(root, context);
  const changes = [
    [ref => { ref.common.file = `../${ref.common.file}`; }, /identity/],
    [ref => { ref.common.sha256 = 'a'.repeat(64); }, /identity/],
    [ref => { ref.common.bytes += 1; }, /hash or size/],
    [ref => { ref.common.bytes = MAX_FEEDBACK_BYTES + 1; }, /byte limit/],
    [ref => { ref.expanded_bytes += 1; }, /expanded.*byte limit/],
    [ref => { ref.expanded_bytes = MAX_FEEDBACK_BYTES + 1; }, /byte limit/],
    [ref => { ref.expanded_sha256 = 'a'.repeat(64); }, /expanded hash/],
    [ref => { ref.bindings.current_race_id = 'OTHER'; }, /expanded/],
    [ref => { ref.bindings.source_database_sha256 = 'invalid'; }, /identity/],
    [ref => { ref.bindings.as_of = { injected: true }; }, /identity/],
  ];
  for (const [mutate, pattern] of changes) {
    const reference = structuredClone(saved.reference);
    mutate(reference);
    await replaceReference(saved.path, reference);
    await assert.rejects(readFeedbackContextBytes(saved.path), pattern);
  }
});

test('changed common content and missing common blobs are rejected', async t => {
  const root = await directory(t), { context } = fixture(), saved = await shared(root, context);
  const original = await readFile(saved.blob), data = gunzipSync(original);
  const changed = JSON.parse(data);
  changed.parts.usage = JSON.stringify('ALTERED');
  await writeFile(saved.blob, gzipSync(Buffer.from(`${JSON.stringify(changed)}\n`)));
  await assert.rejects(readFeedbackContextBytes(saved.path), /hash or size/);
  await rm(saved.blob);
  await assert.rejects(readFeedbackContextBytes(saved.path), /unavailable/);
});

test('common fragments cannot inject additional root fields even with matching blob hash', async t => {
  const root = await directory(t), { context } = fixture(), saved = await shared(root, context);
  const common = JSON.parse(gunzipSync(await readFile(saved.blob)));
  common.parts.reviews = '[], "current_race_id": "INJECTED"';
  const bytes = Buffer.from(`${JSON.stringify(common)}\n`), digest = sha(bytes);
  const reference = structuredClone(saved.reference);
  reference.common = { file: `${digest}.json.gz`, sha256: digest, bytes: bytes.length };
  await writeFile(join(saved.pool, reference.common.file), gzipSync(bytes));
  await replaceReference(saved.path, reference);
  await assert.rejects(readFeedbackContextBytes(saved.path), /JSON|Unexpected/);
});

test('envelope, ancestor, pool and blob symlinks are rejected', async t => {
  const root = await directory(t), { context } = fixture();
  const envelope = await shared(root, context, 'envelope');
  const alias = join(dirname(envelope.path), 'alias.json');
  await symlink(envelope.path, alias);
  await assert.rejects(readFeedbackContextBytes(alias), /symlink/);
  const ancestor = join(root, 'storage-alias');
  await symlink(join(root, 'storage'), ancestor);
  await assert.rejects(readFeedbackContextBytes(join(ancestor, 'envelope', 'feedback-context-v3.json')), /symlink/);
  const realPool = `${envelope.pool}-real`;
  await rename(envelope.pool, realPool);
  await symlink(realPool, envelope.pool);
  await assert.rejects(readFeedbackContextBytes(envelope.path), /unavailable|symlink/);
  await rm(envelope.pool);
  await rename(realPool, envelope.pool);
  const realBlob = `${envelope.blob}-real`;
  await rename(envelope.blob, realBlob);
  await symlink(realBlob, envelope.blob);
  await assert.rejects(readFeedbackContextBytes(envelope.path), /unavailable|symlink/);
});

test('matching raw/gzip siblings remain compatible and conflicting siblings fail closed', async t => {
  const root = await directory(t), { context } = fixture(), saved = await shared(root, context);
  const original = await readFile(saved.original);
  await writeFile(`${saved.path}.gz`, gzipSync(original));
  assert.deepEqual(await readFeedbackContextBytes(saved.path), original);
  await writeFile(`${saved.path}.gz`, gzipSync(Buffer.concat([original, Buffer.from(' ')])));
  await assert.rejects(readFeedbackContextBytes(saved.path), /bytes disagree/);
});

test('callers cannot raise the hard 64 MiB expanded limit', async t => {
  const root = await directory(t), { context } = fixture(), saved = await shared(root, context);
  for (const maxExpandedBytes of [MAX_FEEDBACK_BYTES + 1, 0, 1.5, Infinity]) {
    await assert.rejects(readFeedbackContextBytes(saved.path, { maxExpandedBytes }), /invalid feedback byte limit/);
  }
});
