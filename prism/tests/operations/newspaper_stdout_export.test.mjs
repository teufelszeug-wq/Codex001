// Synthetic RAM fixtures only; no official fetch, production paper or API use.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';

const exporter = fileURLToPath(new URL('../../scripts/export_newspaper_inputs.mjs', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '',
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm',
  XDG_CACHE_HOME: '/dev/shm/prism-paper-2130-cache' };
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

async function scratch(t) {
  const root = await mkdtemp(join(tmpdir(), 'prism-stdout-export-SYNTHETIC-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  return root;
}

async function fixture(t) {
  const directory = await scratch(t), folder = join(directory, race);
  await mkdir(folder);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA',
    race_id: race, race_name: '合成標準出力エクスポート試験', race_date: '2030-11-15',
    venue: '京都', race_no: 11, entry_stage: 'DRAW_CONFIRMED',
    off_at: '2030-11-15T15:40:00+09:00', captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-stdout-export',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH',
    source_sha256: 'f'.repeat(64), course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3].map(horse_no => ({ horse_no, frame_no: horse_no,
      horse_id: String(2021000000 + horse_no), horse_name: `合成出力馬${horse_no}`,
      jockey_name: `合成騎手${horse_no}`, status: 'DECLARED', official_rating: 116 - horse_no * 4,
      win_odds: horse_no * 6, pedigree: { sire: '合成父' }, history: [] })) };
  await writeFile(join(folder, 'racecard.json'), JSON.stringify(card));
  let instant = Date.parse('2030-11-14T18:00:00+09:00');
  await runForecastPanel({ rawRacecard: card, directory, localProgram: false,
    now: () => new Date(instant++).toISOString() });
  return { directory, folder, card };
}

function run(directory, extra) {
  return spawnSync(process.execPath, [exporter, '--history', directory, '--race', race, ...extra],
    { env, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000 });
}

async function tree(root, prefix = '') {
  const files = [];
  for (const entry of await readdir(root, { withFileTypes: true })) {
    const relative = join(prefix, entry.name), path = join(root, entry.name);
    if (entry.isDirectory()) files.push(...await tree(path, relative));
    else files.push([relative, sha(await readFile(path))]);
  }
  return files.sort((a, b) => a[0].localeCompare(b[0]));
}

for (const out of ['forbidden-output.json', '']) {
  test(`rejects stdout mode with ${out ? 'legacy output' : 'explicit empty output'} before reading inputs`, async t => {
    const directory = await scratch(t), missing = join(directory, 'missing-history');
    const output = out ? join(directory, out) : '';
    const result = run(missing, ['--stdout-payload', '--out', output]);
    assert.equal(result.status, 1); assert.equal(result.stdout, '');
    assert.match(result.stderr, /usage:.*--out FILE \| --stdout-payload/);
    assert.deepEqual(await readdir(directory), []);
  });
}

test('requires an explicit output mode before reading any history', async t => {
  const directory = await scratch(t), result = run(join(directory, 'missing-history'), []);
  assert.equal(result.status, 1); assert.equal(result.stdout, '');
  assert.match(result.stderr, /usage:/); assert.deepEqual(await readdir(directory), []);
});

test('stdout mode emits only a complete validated UTF-8 payload without writing files', async t => {
  const saved = await fixture(t), before = await tree(saved.directory);
  const result = run(saved.directory, ['--stdout-payload']);
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  assert.ok(result.stdout.endsWith('\n'));
  const payload = JSON.parse(result.stdout);
  assert.equal(payload.schema, 'prism.newspaper_inputs/v1'); assert.equal(payload.race_id, race);
  assert.equal(payload.card.race_name, saved.card.race_name);
  assert.equal(payload.executions.length, 19); assert.equal(payload.forecast.records.length, 19);
  assert.equal(payload.roundtable.topics.length, 5);
  assert.equal(payload.scope, 'EDITORIAL_PROVISIONAL');
  assert.deepEqual(await tree(saved.directory), before);
});

test('legacy out mode retains its summary while payload fields match stdout mode', async t => {
  const saved = await fixture(t), output = join(saved.directory, 'legacy-inputs.json');
  const legacy = run(saved.directory, ['--out', output]);
  assert.equal(legacy.status, 0, legacy.stderr);
  const summary = JSON.parse(legacy.stdout), diskPayload = JSON.parse(await readFile(output, 'utf8'));
  assert.equal(summary.race_id, race); assert.equal(summary.records, 19); assert.equal(summary.topics, 5);
  assert.equal(summary.schema, undefined); assert.equal(summary.forecast, undefined);
  const stdout = run(saved.directory, ['--stdout-payload']);
  assert.equal(stdout.status, 0, stdout.stderr);
  const ramPayload = JSON.parse(stdout.stdout);
  delete diskPayload.exported_at; delete ramPayload.exported_at;
  assert.deepEqual(ramPayload, diskPayload);
});

test('legacy out mode preserves an existing output instead of overwriting it', async t => {
  const saved = await fixture(t), output = join(saved.directory, 'retained.json');
  const bytes = Buffer.from('SYNTHETIC retained original\n'); await writeFile(output, bytes);
  const before = await tree(saved.directory), result = run(saved.directory, ['--out', output]);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /EEXIST/);
  assert.deepEqual(await readFile(output), bytes); assert.deepEqual(await tree(saved.directory), before);
});

test('invalid saved source remains an ordinary error with no payload or output', async t => {
  const saved = await fixture(t);
  await writeFile(join(saved.folder, 'racecard.json'), JSON.stringify({ ...saved.card, source_verified: false }));
  const before = await tree(saved.directory), result = run(saved.directory, ['--stdout-payload']);
  assert.equal(result.status, 1); assert.equal(result.stdout, '');
  assert.match(result.stderr, /verified official forecast racecard required/);
  assert.deepEqual(await tree(saved.directory), before);
});
