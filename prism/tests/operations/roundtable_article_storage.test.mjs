// Synthetic RAM-only Markdown I/O checks; no new real dialogue or publication.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { chmod, lstat, mkdir, mkdtemp, readFile, readdir, rm, symlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { formatForecastChanges, formatRoundtable } from '../../src/operations/roundtable.mjs';
import { writeRoundtableArticle } from '../../src/operations/roundtable_article_storage.mjs';

const script = fileURLToPath(new URL('../../scripts/render_roundtable.mjs', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '',
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-article-storage-cache' };
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const json = path => readFile(path, 'utf8').then(JSON.parse);
async function scratch(t) {
  const directory = await mkdtemp('/dev/shm/prism-article-storage-SYNTHETIC-');
  t.after(() => rm(directory, { recursive: true, force: true })); return directory;
}
async function fixture(t, declarations = false) {
  const directory = await scratch(t), folder = join(directory, race); await mkdir(folder);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: '合成記事保存 日本語 🐎', race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: declarations ? 'DECLARATIONS' : 'DRAW_CONFIRMED',
    off_at: '2030-11-15T15:40:00+09:00', captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-article-storage',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3].map(number => ({ horse_no: declarations ? null : number,
      frame_no: declarations ? null : number, horse_id: String(2021000000 + number),
      horse_name: `合成記事馬${number}`, jockey_name: `合成騎手${number}`, status: 'DECLARED',
      official_rating: 116 - number * 4, win_odds: number * 6, pedigree: { sire: '合成父' }, history: [] })) };
  let instant = Date.parse('2030-11-14T18:00:00+09:00');
  const panel = await runForecastPanel({ rawRacecard: card, directory, localProgram: false,
    now: () => new Date(instant++).toISOString() });
  const config = join(directory, 'config.json');
  await writeFile(config, JSON.stringify({ schema: 'prism.operations_config/v1', storage_policy: { reserve_bytes: 0 } }));
  return { directory, folder, config, output: join(directory, 'article.md'), declarations, ...panel };
}
function run(saved, extra = [], overrides = {}) {
  return spawnSync(process.execPath, [script, '--history', saved.directory, '--race', race,
    ...(saved.declarations ? ['--declarations'] : []), ...extra],
    { env: { ...env, ...overrides }, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30000 });
}
async function snapshot(directory, prefix = '') {
  const rows = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name), name = join(prefix, entry.name);
    if (entry.isDirectory()) rows.push(...await snapshot(path, name));
    else rows.push([name, sha(await readFile(path))]);
  }
  return rows.sort((a, b) => a[0].localeCompare(b[0]));
}
async function fakePython(saved, behavior) {
  // CI containers can refuse direct execution from /dev/shm. Keep the stub
  // as non-executable RAM data; the installed Node interpreter reads it only
  // when invoked in place of the article bridge, not in the parent renderer.
  const path = join(saved.directory, 'SYNTHETIC-python-preload.cjs');
  await writeFile(path, `
if (process.argv[1]?.endsWith('/write_roundtable_article.py')) {
const fs=require('node:fs'), p=require('node:path'), crypto=require('node:crypto');
const data=fs.readFileSync(0), args=process.argv.slice(2), out=args[args.indexOf('--out')+1];
const decision={schema:'prism.paper_storage_admission/v1',stage:'roundtable_markdown_write',
 payload_bytes:data.length,output_path:out,observed_at:new Date().toISOString(),probe_directory:fs.realpathSync(p.dirname(out)),
 free_bytes:100000000,reserve_bytes:0,required_free_bytes:Math.ceil(data.length/4096)*4096+8192,
 block_rounded_estimate_bytes:Math.ceil(data.length/4096)*4096,estimated_block_bytes:4096,metadata_allowance_bytes:8192,
 bytes_unit:'decimal_bytes',estimate_only:true,space_reserved:false,success_guaranteed:false,
 status:'ADMITTED',admitted:true,text_saved:true,mutable_target_replace:false};
const receipt={schema:'prism.roundtable_article_write/v1',race_id:'${race}',output_path:out,payload_bytes:data.length,
 payload_sha256:crypto.createHash('sha256').update(data).digest('hex'),status:'SAVED',text_saved:true,
 paper_storage_admission:decision,budget_decimal_bytes:Object.fromEntries(${JSON.stringify(['payload_bytes', 'free_bytes', 'reserve_bytes', 'required_free_bytes', 'block_rounded_estimate_bytes', 'estimated_block_bytes', 'metadata_allowance_bytes'])}.map(key=>[key,String(decision[key])]))};
${behavior}
process.exit(process.exitCode || 0);
}
`);
  await chmod(path, 0o600);
  return { PYTHON: process.execPath, NODE_OPTIONS: '--require ' + path };
}

for (const declarations of [false, true]) {
  test(`validated ${declarations ? 'declaration' : 'numbered'} article uses exact UTF8 and silent immutable save`, async t => {
    const saved = await fixture(t, declarations), before = await snapshot(saved.directory);
    const result = run(saved, ['--out', saved.output, '--config', saved.config],
      { PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/missing-inherited-config' });
    assert.equal(result.status, 0, result.stderr); assert.equal(result.stdout, ''); assert.equal(result.stderr, '');
    const expected = formatRoundtable(saved.roundtable, (saved.initial ?? saved.declarations).race_name) +
      (declarations ? '' : '\n' + formatForecastChanges(saved.final.metadata.post_roundtable));
    const bytes = await readFile(saved.output); assert.deepEqual(bytes, Buffer.from(expected, 'utf8'));
    assert.ok(bytes.length > expected.length); assert.deepEqual((await snapshot(saved.directory)).filter(([name]) => name !== 'article.md'), before);
  });
}

test('stdout article ignores explicit and inherited bad config/Python without output changes', async t => {
  const saved = await fixture(t), before = await snapshot(saved.directory);
  const result = run(saved, ['--stdout-article', '--config', '/SYNTHETIC/explicit-missing-config'],
    { PYTHON: '/SYNTHETIC/missing-python', PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/inherited-missing-config' });
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  assert.equal(result.stdout, formatRoundtable(saved.roundtable, saved.initial.race_name) + '\n' + formatForecastChanges(saved.final.metadata.post_roundtable));
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('typed capacity denial precedes all output and temporary creation', async t => {
  const saved = await fixture(t); await writeFile(saved.config, '{"schema":"prism.operations_config/v1","storage_policy":{"reserve_bytes":9007199254740993}}');
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output, '--config', saved.config]);
  assert.equal(result.status, 1); assert.equal(result.stderr, ''); const receipt = JSON.parse(result.stdout), [decision] = receipt.paper_deferred;
  assert.equal(receipt.status, 'INCOMPLETE'); assert.equal(receipt.text_saved, false); assert.equal(receipt.dependent_work_started, false);
  assert.equal(receipt.budget_decimal_bytes.reserve_bytes, '9007199254740993'); assert.equal(decision.stage, 'roundtable_markdown_write');
  assert.ok(result.stdout.includes('"reserve_bytes": 9007199254740993,')); assert.deepEqual(await snapshot(saved.directory), before);
});

test('arbitrary integer policy tokens beyond Number range remain exact on deferral', async t => {
  const saved = await fixture(t), reserve = '1' + '0'.repeat(310);
  await writeFile(saved.config, '{"schema":"prism.operations_config/v1","storage_policy":{"reserve_bytes":' + reserve + '}}');
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output, '--config', saved.config]);
  assert.equal(result.status, 1); assert.equal(result.stderr, ''); assert.equal(JSON.parse(result.stdout).budget_decimal_bytes.reserve_bytes, reserve);
  assert.ok(result.stdout.includes('"reserve_bytes": ' + reserve + ',')); assert.deepEqual(await snapshot(saved.directory), before);
});

test('retained and dangling outputs reject before absent input/Python/config', async t => {
  const directory = await scratch(t), existing = join(directory, 'old.md'), dangling = join(directory, 'dangling.md');
  await writeFile(existing, 'SYNTHETIC retained original'); await symlink(join(directory, 'absent-original'), dangling);
  for (const output of [existing, dangling]) {
    const result = run({ directory: join(directory, 'missing-inputs') }, ['--out', output, '--config', '/SYNTHETIC/missing-config'], { PYTHON: '/SYNTHETIC/missing-python' });
    assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /EEXIST/);
  }
  // The dangling link is retained; snapshot's readFile intentionally cannot
  // dereference it, so compare the retained ordinary file and directory names.
  assert.equal(await readFile(existing, 'utf8'), 'SYNTHETIC retained original');
  assert.deepEqual((await readdir(directory)).sort(), ['dangling.md', 'old.md']);
});

test('bad or missing output parent and empty path cannot create directories', async t => {
  const directory = await scratch(t), parent = join(directory, 'parent-file'); await writeFile(parent, 'SYNTHETIC');
  for (const output of [join(directory, 'missing', 'article.md'), join(parent, 'article.md'), '']) {
    const result = run({ directory: '/SYNTHETIC/missing-inputs' }, ['--out', output], { PYTHON: '/SYNTHETIC/missing-python' });
    assert.equal(result.status, 1); assert.equal(result.stdout, '');
  }
  assert.deepEqual(await readdir(directory), ['parent-file']);
});

test('ordinary bridge/config failures retain stderr exit1 and no article', async t => {
  const saved = await fixture(t), before = await snapshot(saved.directory);
  for (const [extra, overrides] of [[['--out', saved.output, '--config', '/SYNTHETIC/missing-config'], {}],
    [['--out', saved.output], { PYTHON: '/SYNTHETIC/missing-python' }]]) {
    const result = run(saved, extra, overrides); assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.ok(result.stderr.trim());
    assert.deepEqual(await snapshot(saved.directory), before);
  }
});

test('ordinary invalid source still fails before Python without creating an article', async t => {
  const saved = await fixture(t), path = join(saved.folder, 'v2.json'), final = await json(path);
  final.metadata.post_roundtable[0].reason = 'SYNTHETIC unsealed change'; await writeFile(path, JSON.stringify(final));
  const before = await snapshot(saved.directory), result = run(saved, ['--out', saved.output], { PYTHON: '/SYNTHETIC/missing-python' });
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /identity or content hash/);
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('forged child identity, arithmetic, stage, metadata and unsupported flags fail closed', async t => {
  const saved = await fixture(t);
  const behaviors = [
    'process.stdout.write("invalid JSON");',
    'receipt.payload_sha256="a".repeat(64); process.stdout.write(JSON.stringify(receipt));',
    'receipt.race_id="SYNTHETIC-wrong"; process.stdout.write(JSON.stringify(receipt));',
    'decision.stage="publication_json_write"; process.stdout.write(JSON.stringify(receipt));',
    'decision.required_free_bytes++; receipt.budget_decimal_bytes.required_free_bytes=String(decision.required_free_bytes); process.stdout.write(JSON.stringify(receipt));',
    'receipt.budget_decimal_bytes.reserve_bytes="00"; process.stdout.write(JSON.stringify(receipt));',
    'decision.observed_at="2030-01-01T00:00:00"; process.stdout.write(JSON.stringify(receipt));',
    'decision.probe_directory="/SYNTHETIC/wrong-volume"; process.stdout.write(JSON.stringify(receipt));',
    'decision.json_saved=true; process.stdout.write(JSON.stringify(receipt));',
    'receipt.extra_body="SYNTHETIC unknown field"; process.stdout.write(JSON.stringify(receipt));',
    'process.stderr.write("SYNTHETIC stderr"); process.stdout.write(JSON.stringify(receipt));',
  ];
  for (const behavior of behaviors) {
    const python = await fakePython(saved, behavior), before = await snapshot(saved.directory);
    const result = run(saved, ['--out', saved.output], python);
    assert.equal(result.status, 1); assert.equal(result.stdout, '');
    assert.match(result.stderr, /roundtable article writer (?:receipt|storage decision|budget)/);
    assert.deepEqual(await snapshot(saved.directory), before);
  }
});

test('a success receipt cannot replace actual file readback', async t => {
  const saved = await fixture(t);
  for (const [name, behavior] of [
    ['missing', 'process.stdout.write(JSON.stringify(receipt));'],
    ['wrong', 'fs.writeFileSync(out,"SYNTHETIC wrong retained bytes"); process.stdout.write(JSON.stringify(receipt));'],
    ['symlink', 'fs.symlinkSync("SYNTHETIC-missing",out); process.stdout.write(JSON.stringify(receipt));'],
  ]) {
    const output = join(saved.directory, name + '.md'), python = await fakePython(saved, behavior);
    const result = run(saved, ['--out', output], python); assert.equal(result.status, 1); assert.equal(result.stdout, '');
    assert.doesNotMatch(result.stderr, /spawnSync/);
    assert.match(result.stderr, name === 'missing' ? /ENOENT/ : /output bytes mismatch/);
    if (name === 'wrong') assert.equal(await readFile(output, 'utf8'), 'SYNTHETIC wrong retained bytes');
    if (name === 'symlink') assert.equal((await lstat(output)).isSymbolicLink(), true);
  }
});

test('valid synthetic ENOSPC before/after link keeps target and partial flags without success', async t => {
  const saved = await fixture(t);
  for (const committed of [false, true]) {
    const output = join(saved.directory, committed ? 'after-link.md' : 'before-link.md');
    const python = await fakePython(saved, `
const temporary=out+'.'+'a'.repeat(32)+'.tmp'; fs.writeFileSync(temporary,data.subarray(0,8));
${committed ? 'fs.writeFileSync(out,data);' : ''}
delete decision.text_saved; decision.status='DEFERRED_INSUFFICIENT_STORAGE';decision.admitted=false;
Object.assign(decision,{storage_exhausted:true,errno:28,failure_basis:'ENOSPC_DURING_PAPER_WRITE',partial_work_may_exist:true,
 partial_files_retained:true,dependent_work_allowed:false,target_committed:${committed},temporary_path:temporary,
 completed_new_files:${committed ? '[out]' : '[]'}});
delete receipt.paper_storage_admission; Object.assign(receipt,{status:'INCOMPLETE',text_saved:false,dependent_work_started:false,paper_deferred:[decision]});
process.stdout.write(JSON.stringify(receipt));process.exitCode=1;`);
    const result = run(saved, ['--out', output], python); assert.equal(result.status, 1); assert.equal(result.stderr, '');
    const receipt = JSON.parse(result.stdout), [decision] = receipt.paper_deferred;
    assert.equal(receipt.text_saved, false); assert.equal(decision.target_committed, committed);
    assert.equal((await readFile(decision.temporary_path)).length, 8);
    if (committed) assert.ok((await readFile(output)).length > 8);
  }
});

test('malformed ENOSPC flags cannot be accepted as a capacity receipt', async t => {
  const saved = await fixture(t), python = await fakePython(saved, `
delete decision.text_saved;decision.status='DEFERRED_INSUFFICIENT_STORAGE';decision.admitted=false;
decision.storage_exhausted=true;decision.errno=28;decision.failure_basis='ENOSPC_DURING_PAPER_WRITE';
delete receipt.paper_storage_admission;Object.assign(receipt,{status:'INCOMPLETE',text_saved:false,dependent_work_started:false,paper_deferred:[decision]});
process.stdout.write(JSON.stringify(receipt));process.exitCode=1;`);
  const result = run(saved, ['--out', saved.output], python);
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /invalid.*deferral/);
});

test('storage helper rejects a non-Buffer or bad race before invoking Python', async t => {
  const directory = await scratch(t), output = join(directory, 'never.md');
  await assert.rejects(writeRoundtableArticle(output, 'SYNTHETIC string', race), /Buffer/);
  await assert.rejects(writeRoundtableArticle(output, Buffer.from('SYNTHETIC'), 'wrong'), /race identity/);
  assert.deepEqual(await readdir(directory), []);
});
