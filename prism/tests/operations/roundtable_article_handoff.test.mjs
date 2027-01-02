// Synthetic RAM-only handoff checks: no real forecasts, dialogue, API or paper.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { forecastDigest } from '../../src/operations/forecast_history.mjs';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { compareFinalForecasts, formatForecastChanges, formatRoundtable } from '../../src/operations/roundtable.mjs';

const script = fileURLToPath(new URL('../../scripts/render_roundtable.mjs', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '', PYTHONDONTWRITEBYTECODE: '1',
  TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-roundtable-handoff-cache' };
const digest = data => createHash('sha256').update(data).digest('hex');
const json = path => readFile(path, 'utf8').then(JSON.parse);
const persisted = value => JSON.parse(JSON.stringify(value));

async function scratch(t) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-article-handoff-SYNTHETIC-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  return directory;
}

async function fixture(t, declarations = false) {
  const directory = await scratch(t), folder = join(directory, race);
  await mkdir(folder);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: '合成座談会の保存引継ぎ 🐎', race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: declarations ? 'DECLARATIONS' : 'DRAW_CONFIRMED',
    off_at: '2030-11-15T15:40:00+09:00', captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-article-handoff',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3].map(number => ({ horse_no: declarations ? null : number,
      frame_no: declarations ? null : number, horse_id: String(2021000000 + number),
      horse_name: `合成座談馬${number}`, jockey_name: `合成騎手${number}`, status: 'DECLARED',
      official_rating: 116 - number * 4, win_odds: number * 6, pedigree: { sire: '合成父' }, history: [] })) };
  let instant = Date.parse('2030-11-14T18:00:00+09:00');
  const panel = await runForecastPanel({ rawRacecard: card, directory, localProgram: false,
    now: () => new Date(instant++).toISOString() });
  return { directory, folder, ...panel, output: join(directory, 'article.md') };
}

function run(saved, extra, overrides = {}) {
  return spawnSync(process.execPath, [script, '--history', saved.directory, '--race', race, ...extra],
    { env: { ...env, ...overrides }, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000 });
}

async function snapshot(root, prefix = '') {
  const rows = [];
  for (const entry of await readdir(root, { withFileTypes: true })) {
    const name = join(prefix, entry.name), path = join(root, entry.name);
    if (entry.isDirectory()) rows.push(...await snapshot(path, name));
    else rows.push([name, digest(await readFile(path))]);
  }
  return rows.sort((a, b) => a[0].localeCompare(b[0]));
}

async function replaceFinal(saved, mutate, { comparison = false } = {}) {
  const final = await json(join(saved.folder, 'v2.json'));
  mutate(final);
  if (comparison) final.metadata.post_roundtable = persisted(compareFinalForecasts(saved.initial, final.records));
  final.content_sha256 = forecastDigest(final);
  await writeFile(join(saved.folder, 'v2.json'), JSON.stringify(final));
  return final;
}

test('valid nineteen final judgments including changed tickets and reasons are preserved exactly', async t => {
  const saved = await fixture(t);
  const final = await replaceFinal(saved, value => {
    const row = value.records[0];
    row.picks = [{ mark: '◎', horse_no: 2, horse_name: '合成座談馬2' }];
    row.tickets = [{ type: 'WIN', horse_nos: [2], stake_yen: 100 }];
    row.review_reason = 'SYNTHETIC 比較を更新 | 根拠は保存済み。\n二行目。';
  }, { comparison: true });
  assert.equal(final.metadata.post_roundtable.length, 19);
  assert.ok(final.metadata.post_roundtable.some(row => row.changed));
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output]);
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stdout, ''); assert.equal(result.stderr, '');
  const expected = formatRoundtable(saved.roundtable, saved.initial.race_name) + '\n' + formatForecastChanges(final.metadata.post_roundtable);
  assert.equal(await readFile(saved.output, 'utf8'), expected);
  assert.equal(expected.split('\n').filter(row => row.startsWith('| ')).length, 20);
  for (const row of final.records) assert.ok(expected.includes('| ' + row.display_name + ' |'));
  assert.match(expected, /SYNTHETIC 比較を更新 ｜ 根拠は保存済み。 二行目。/);
  assert.deepEqual((await snapshot(saved.directory)).filter(([name]) => name !== 'article.md'), before);
});

test('stdout article equals legacy UTF8 bytes without Python/config/probes or any output file', async t => {
  const saved = await fixture(t), legacy = run(saved, ['--out', saved.output]);
  assert.equal(legacy.status, 0, legacy.stderr);
  const bytes = await readFile(saved.output), before = await snapshot(saved.directory);
  const stdout = run(saved, ['--stdout-article'], { PYTHON: '/SYNTHETIC/missing-python',
    PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/missing-config' });
  assert.equal(stdout.status, 0, stdout.stderr); assert.equal(stdout.stderr, '');
  assert.deepEqual(Buffer.from(stdout.stdout, 'utf8'), bytes);
  assert.ok(bytes.length > stdout.stdout.length);
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('persisted comparison object-key order is semantic rather than a text-order requirement', async t => {
  const saved = await fixture(t);
  await replaceFinal(saved, value => {
    value.metadata.post_roundtable = value.metadata.post_roundtable.map(row => Object.fromEntries(Object.entries(row).reverse()));
  });
  const result = run(saved, ['--stdout-article']);
  assert.equal(result.status, 0, result.stderr); assert.match(result.stdout, /座談会後の最終判断/);
});

test('legacy optional undefined reason omitted by saved JSON remains valid and uses existing fallback text', async t => {
  const saved = await fixture(t);
  const final = await replaceFinal(saved, value => { delete value.records[0].review_reason; delete value.records[0].skip_reason; }, { comparison: true });
  assert.equal(Object.hasOwn(final.metadata.post_roundtable[0], 'reason'), false);
  const result = run(saved, ['--stdout-article']);
  assert.equal(result.status, 0, result.stderr); assert.match(result.stdout, /担当の評価を維持。/);
});

for (const [name, mutate, pattern] of [
  ['missing saved comparison', value => { delete value.metadata.post_roundtable; }, /saved final comparison/],
  ['empty comparison', value => { value.metadata.post_roundtable = []; }, /saved final comparison/],
  ['comparison candidate reason', value => { value.metadata.post_roundtable[0].reason = 'SYNTHETIC later candidate'; }, /saved final comparison/],
  ['comparison candidate pick', value => { value.metadata.post_roundtable[0].final_pick = null; }, /saved final comparison/],
  ['stale comparison after changed final reason', value => { value.records[0].review_reason = 'SYNTHETIC different saved final reason'; }, /saved final comparison/],
  ['duplicate final author', value => { value.records[1].forecaster_id = value.records[0].forecaster_id; }, /forecast record contract/],
  ['missing final author', value => { value.records.pop(); }, /complete roster/],
  ['unknown final author with no name', value => { value.records[0].forecaster_id = 'SYNTHETIC-UNKNOWN'; delete value.records[0].display_name; }, /complete roster/],
  ['renamed final author', value => { value.records[0].display_name = 'SYNTHETIC false author'; }, /complete roster/],
  ['missing final execution ID', value => { delete value.records[0].execution_id; }, /complete roster/],
  ['duplicate final execution ID', value => { value.records[1].execution_id = value.records[0].execution_id; }, /complete roster/],
  ['damaged final all-runner diagnosis', value => { value.records[0].diagnoses.pop(); }, /forecast record contract/],
  ['missing diagnosis reason', value => { value.records[0].diagnoses[0].reason = ''; }, /forecast record contract/],
  ['non-runner ticket', value => { value.records[0].tickets = [{ type: 'WIN', horse_nos: [99], stake_yen: 100 }]; }, /forecast record contract/],
  ['broken previous link', value => { value.previous_sha256 = 'e'.repeat(64); }, /final forecast does not match/],
  ['broken meeting link', value => { value.metadata.roundtable_sha256 = 'e'.repeat(64); }, /final forecast does not match/],
  ['same time as initial', value => { value.saved_at = '2030-11-14T09:00:00.020Z'; }, /final forecast does not match/],
  ['saved after off', value => { value.saved_at = value.off_at; }, /forecast record contract/],
  ['wrong final identity', value => { value.race_id = '20301115-JRA-TOKYO-11'; }, /identity or content hash/],
]) {
  test(`${name} remains an ordinary error before any Markdown output even with resealed hash`, async t => {
    const saved = await fixture(t);
    if (name === 'same time as initial') {
      await replaceFinal(saved, value => { value.saved_at = saved.initial.saved_at; });
    } else await replaceFinal(saved, mutate);
    const before = await snapshot(saved.directory);
    for (const extra of [['--out', saved.output], ['--stdout-article']]) {
      const result = run(saved, extra);
      assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, pattern);
      assert.deepEqual(await snapshot(saved.directory), before);
    }
  });
}

test('a final timestamp equal to meeting recorded_at is valid when later than the initial', async t => {
  const saved = await fixture(t);
  await replaceFinal(saved, value => { value.saved_at = saved.roundtable.recorded_at; });
  const result = run(saved, ['--stdout-article']);
  assert.equal(result.status, 0, result.stderr);
});

test('a final timestamp before the meeting remains invalid despite valid hash and pre-off ledger shape', async t => {
  const saved = await fixture(t);
  assert.ok(Date.parse(saved.initial.saved_at) + 1 < Date.parse(saved.roundtable.recorded_at));
  await replaceFinal(saved, value => { value.saved_at = new Date(Date.parse(saved.initial.saved_at) + 1).toISOString(); });
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output]);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /final forecast does not match/);
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('an unsealed final hash fails before either output mode', async t => {
  const saved = await fixture(t), value = await json(join(saved.folder, 'v2.json'));
  value.metadata.post_roundtable[0].reason = 'SYNTHETIC unsealed change';
  await writeFile(join(saved.folder, 'v2.json'), JSON.stringify(value));
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output]);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /identity or content hash/);
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('numbered initial coverage is also required before article generation', async t => {
  const saved = await fixture(t), initial = await json(join(saved.folder, 'v1.json'));
  initial.records.pop(); initial.content_sha256 = forecastDigest(initial);
  await writeFile(join(saved.folder, 'v1.json'), JSON.stringify(initial));
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output]);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /complete roster/);
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('declarations renders its original article without numbered v1/v2 or final comparisons', async t => {
  const saved = await fixture(t, true), before = await snapshot(saved.directory);
  assert.equal((await readdir(saved.folder)).includes('v2.json'), false);
  const stdout = run(saved, ['--declarations', '--stdout-article']);
  assert.equal(stdout.status, 0, stdout.stderr);
  assert.equal(stdout.stdout, formatRoundtable(saved.roundtable, saved.declarations.race_name));
  assert.doesNotMatch(stdout.stdout, /座談会後の最終判断/);
  assert.deepEqual(await snapshot(saved.directory), before);
  const legacy = run(saved, ['--declarations', '--out', saved.output]);
  assert.equal(legacy.status, 0, legacy.stderr); assert.equal(legacy.stdout, '');
  assert.equal(await readFile(saved.output, 'utf8'), stdout.stdout);
});

for (const extra of [[], ['--out', ''], ['--stdout-article', '--out', ''], ['--stdout-article', '--out', '/SYNTHETIC/forbidden.md']]) {
  test(`output mode ${JSON.stringify(extra)} is rejected before reading absent history`, async t => {
    const directory = await scratch(t), result = run({ directory: join(directory, 'missing-history') }, extra);
    assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /usage:/);
    assert.deepEqual(await readdir(directory), []);
  });
}

test('legacy Markdown output remains exclusive and preserves a prior original', async t => {
  const saved = await fixture(t); await writeFile(saved.output, 'SYNTHETIC retained Markdown original\n');
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output]);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /EEXIST/);
  assert.deepEqual(await snapshot(saved.directory), before);
});
