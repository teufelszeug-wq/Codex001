// Synthetic RAM-only exporter write/protocol checks; no official/API use.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { chmod, mkdir, mkdtemp, readFile, readdir, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';

const exporter = fileURLToPath(new URL('../../scripts/export_newspaper_inputs.mjs', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '',
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-legacy-export-cache' };

async function fixture(t) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-legacy-write-SYNTHETIC-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const folder = join(directory, race); await mkdir(folder);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: '合成保存 日本語 🐎', race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: 'DRAW_CONFIRMED', off_at: '2030-11-15T15:40:00+09:00',
    captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-legacy-storage',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3].map(horse_no => ({ horse_no, frame_no: horse_no, horse_id: String(2021000000 + horse_no),
      horse_name: `合成馬${horse_no}`, jockey_name: `合成騎手${horse_no}`, status: 'DECLARED',
      official_rating: 116 - horse_no * 4, win_odds: horse_no * 6, pedigree: { sire: '合成父' }, history: [] })) };
  await writeFile(join(folder, 'racecard.json'), JSON.stringify(card));
  let instant = Date.parse('2030-11-14T18:00:00+09:00');
  await runForecastPanel({ rawRacecard: card, directory, localProgram: false,
    now: () => new Date(instant++).toISOString() });
  const config = join(directory, 'config.json');
  await writeFile(config, JSON.stringify({ schema: 'prism.operations_config/v1', storage_policy: { reserve_bytes: 0 } }));
  return { directory, folder, config, output: join(directory, 'newspaper-inputs.json') };
}

function run(saved, extra, overrides = {}) {
  return spawnSync(process.execPath, [exporter, '--history', saved.directory, '--race', race, ...extra],
    { env: { ...env, ...overrides }, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000 });
}

async function fakePython(saved, behavior) {
  const path = join(saved.directory, 'synthetic-python');
  await writeFile(path, `#!${process.execPath}
const fs = require('node:fs'), crypto = require('node:crypto');
const data = fs.readFileSync(0), args = process.argv.slice(2), path = args[args.indexOf('--out') + 1];
const decision = {schema:'prism.paper_storage_admission/v1', stage:'publication_json_write', payload_bytes:data.length,
  output_path:path, free_bytes:10000000, reserve_bytes:0, required_free_bytes:Math.ceil(data.length/4096)*4096+8192,
  block_rounded_estimate_bytes:Math.ceil(data.length/4096)*4096, estimated_block_bytes:4096,
  metadata_allowance_bytes:8192, estimate_only:true,
  space_reserved:false, success_guaranteed:false, status:'ADMITTED', admitted:true,
  json_saved:true, mutable_target_replace:false};
const receipt = {schema:'prism.newspaper_input_write/v1', race_id:'${race}', output_path:path,
  payload_bytes:data.length, payload_sha256:crypto.createHash('sha256').update(data).digest('hex'),
  status:'SAVED', json_saved:true, paper_storage_admission:decision,
  budget_decimal_bytes:Object.fromEntries(['payload_bytes','free_bytes','reserve_bytes','required_free_bytes',
    'block_rounded_estimate_bytes','estimated_block_bytes','metadata_allowance_bytes'].map(key=>[key,String(decision[key])]))};
${behavior}
`);
  await chmod(path, 0o700);
  return path;
}

test('legacy CLI uses explicit shared config over stale env and retains the old success summary', async t => {
  const saved = await fixture(t), result = run(saved, ['--out', saved.output, '--config', saved.config],
    { PRISM_OPERATIONS_CONFIG: join(saved.directory, 'stale-missing.json') });
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  const summary = JSON.parse(result.stdout), bytes = await readFile(saved.output), payload = JSON.parse(bytes);
  assert.deepEqual(summary, { race_id: race, runners: 3, records: 19, independent_api: 0,
    independent_local_programs: 0, topics: 5 });
  assert.equal(bytes.toString('utf8'), JSON.stringify(payload) + '\n');
  assert.ok(bytes.length > bytes.toString('utf8').length);
  assert.ok(payload.card.race_name.includes('日本語 🐎'));
  assert.equal((await readdir(saved.directory)).filter(name => name.endsWith('.tmp')).length, 0);
});

test('legacy CLI returns typed capacity deferral before creating any output or temporary', async t => {
  const saved = await fixture(t);
  await writeFile(saved.config, JSON.stringify({ schema: 'prism.operations_config/v1', storage_policy: { reserve_bytes: Number.MAX_SAFE_INTEGER - 10_000_000 } }));
  const before = await readdir(saved.directory), result = run(saved, ['--out', saved.output, '--config', saved.config]);
  assert.equal(result.status, 1); assert.equal(result.stderr, '');
  const receipt = JSON.parse(result.stdout), [decision] = receipt.paper_deferred;
  assert.equal(receipt.status, 'INCOMPLETE'); assert.equal(receipt.json_saved, false);
  assert.equal(decision.status, 'DEFERRED_INSUFFICIENT_STORAGE'); assert.equal(decision.admitted, false);
  assert.ok(decision.payload_bytes > 0); assert.ok(decision.free_bytes < decision.required_free_bytes);
  assert.deepEqual(await readdir(saved.directory), before);
});

for (const reserve of ['9007199254740993', '1' + '0'.repeat(310)]) {
  test(`valid arbitrary integer policy (${reserve.length} digits) retains exact capacity tokens`, async t => {
    const saved = await fixture(t);
    await writeFile(saved.config, '{"schema":"prism.operations_config/v1","storage_policy":{"reserve_bytes":' + reserve + '}}');
    const before = await readdir(saved.directory), result = run(saved, ['--out', saved.output, '--config', saved.config]);
    assert.equal(result.status, 1); assert.equal(result.stderr, '');
    const receipt = JSON.parse(result.stdout), budget = receipt.budget_decimal_bytes;
    assert.equal(budget.reserve_bytes, reserve); assert.equal(receipt.status, 'INCOMPLETE');
    assert.ok(result.stdout.includes('"reserve_bytes": ' + reserve + ','));
    assert.equal(BigInt(budget.required_free_bytes), BigInt(reserve) + BigInt(budget.block_rounded_estimate_bytes) + 8192n);
    assert.deepEqual(await readdir(saved.directory), before);
  });
}

for (const kind of ['existing', 'dangling', 'directory', 'missing-parent']) {
  test(`known ${kind} output fails before missing Python or stale config`, async t => {
    const saved = await fixture(t); let output = saved.output;
    if (kind === 'existing') await writeFile(output, 'SYNTHETIC retained original');
    if (kind === 'dangling') await symlink(join(saved.directory, 'absent-original'), output);
    if (kind === 'directory') await mkdir(output);
    if (kind === 'missing-parent') output = join(saved.directory, 'missing-directory', 'output.json');
    const before = await readdir(saved.directory), result = run(saved, ['--out', output],
      { PYTHON: join(saved.directory, 'missing-python'), PRISM_OPERATIONS_CONFIG: join(saved.directory, 'missing-config') });
    assert.equal(result.status, 1); assert.equal(result.stdout, '');
    assert.match(result.stderr, kind === 'missing-parent' ? /ENOENT/ : /EEXIST/);
    assert.doesNotMatch(result.stderr, /writer failed/); assert.deepEqual(await readdir(saved.directory), before);
    if (kind === 'existing') assert.equal(await readFile(output, 'utf8'), 'SYNTHETIC retained original');
  });
}

test('stdout mode bypasses missing Python and explicit/inherited invalid config without writes', async t => {
  const saved = await fixture(t), before = await readdir(saved.directory);
  const result = run(saved, ['--stdout-payload', '--config', join(saved.directory, 'missing-explicit')],
    { PYTHON: join(saved.directory, 'missing-python'), PRISM_OPERATIONS_CONFIG: join(saved.directory, 'missing-env') });
  assert.equal(result.status, 0, result.stderr); assert.equal(JSON.parse(result.stdout).schema, 'prism.newspaper_inputs/v1');
  assert.deepEqual(await readdir(saved.directory), before);
});

test('missing Python for valid absent output stays an ordinary legacy error', async t => {
  const saved = await fixture(t), before = await readdir(saved.directory);
  const result = run(saved, ['--out', saved.output, '--config', saved.config], { PYTHON: join(saved.directory, 'missing-python') });
  assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, /writer failed.*ENOENT/);
  assert.deepEqual(await readdir(saved.directory), before);
});

for (const [name, behavior, pattern] of [
  ['malformed stdout', "process.stdout.write('not-json');", /invalid.*receipt/],
  ['wrong hash', "receipt.payload_sha256='f'.repeat(64); console.log(JSON.stringify(receipt));", /identity mismatch/],
  ['SAVED exit one', "console.log(JSON.stringify(receipt)); process.exitCode=1;", /invalid.*deferral array/],
  ['admitted deferral', "receipt.status='INCOMPLETE'; receipt.json_saved=false; receipt.dependent_work_started=false; receipt.paper_deferred=[decision]; console.log(JSON.stringify(receipt)); process.exitCode=1;", /invalid.*deferral/],
  ['array-like deferral', "receipt.paper_deferred={0:decision,length:1}; console.log(JSON.stringify(receipt)); process.exitCode=1;", /invalid.*deferral array/],
  ['wrong budget arithmetic', "decision.required_free_bytes++; receipt.budget_decimal_bytes.required_free_bytes=String(decision.required_free_bytes); console.log(JSON.stringify(receipt));", /invalid.*storage decision/],
  ['wrong budget mirror', "receipt.budget_decimal_bytes.reserve_bytes='1'; console.log(JSON.stringify(receipt));", /invalid.*storage decision/],
  ['ENOSPC without partial flags', "delete receipt.paper_storage_admission; receipt.status='INCOMPLETE'; receipt.json_saved=false; receipt.dependent_work_started=false; decision.status='DEFERRED_INSUFFICIENT_STORAGE'; decision.admitted=false; decision.storage_exhausted=true; receipt.paper_deferred=[decision]; console.log(JSON.stringify(receipt)); process.exitCode=1;", /invalid.*deferral/],
  ['forged success without output', 'console.log(JSON.stringify(receipt));', /ENOENT/],
  ['forged success with changed bytes', "fs.writeFileSync(path,'SYNTHETIC mismatch'); console.log(JSON.stringify(receipt));", /output bytes mismatch/],
]) {
  test(`${name} remains ordinary and never emits a success or capacity receipt`, async t => {
    const saved = await fixture(t), python = await fakePython(saved, behavior);
    const result = run(saved, ['--out', saved.output, '--config', saved.config], { PYTHON: python });
    assert.equal(result.status, 1); assert.equal(result.stdout, ''); assert.match(result.stderr, pattern);
  });
}

test('child is forced to disable bytecode even when parent requested it', async t => {
  const saved = await fixture(t), python = await fakePython(saved,
    "if(process.env.PYTHONDONTWRITEBYTECODE !== '1') throw new Error('bytecode enabled'); fs.writeFileSync(path,data,{flag:'wx'}); console.log(JSON.stringify(receipt));");
  const result = run(saved, ['--out', saved.output, '--config', saved.config], { PYTHON: python, PYTHONDONTWRITEBYTECODE: '0' });
  assert.equal(result.status, 0, result.stderr); assert.equal(JSON.parse(result.stdout).records, 19);
});

for (const stage of ['fsync', 'unlink']) {
  test(`real bridge ENOSPC at ${stage} preserves actual partial/committed state and returns capacity`, async t => {
    const saved = await fixture(t), python = join(saved.directory, 'synthetic-full-python');
    await writeFile(python, `#!/usr/bin/env python3
import errno, os, runpy, sys
from pathlib import Path
def full(*args, **kwargs): raise OSError(errno.ENOSPC, 'SYNTHETIC ${stage} full')
os.${stage} = full
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
`);
    await chmod(python, 0o700);
    const result = run(saved, ['--out', saved.output, '--config', saved.config], { PYTHON: python });
    assert.equal(result.status, 1, result.stderr); assert.equal(result.stderr, '');
    const receipt = JSON.parse(result.stdout), [decision] = receipt.paper_deferred;
    assert.equal(receipt.status, 'INCOMPLETE'); assert.equal(receipt.json_saved, false);
    assert.equal(decision.storage_exhausted, true); assert.equal(decision.errno, 28);
    assert.equal(decision.target_committed, stage === 'unlink');
    const partial = await readFile(decision.temporary_path);
    assert.equal(partial.length, receipt.payload_bytes);
    assert.equal(createHash('sha256').update(partial).digest('hex'), receipt.payload_sha256);
    assert.deepEqual(decision.completed_new_files, stage === 'unlink' ? [saved.output] : []);
    if (stage === 'unlink') assert.deepEqual(await readFile(saved.output), partial);
    else assert.equal((await readdir(saved.directory)).includes('newspaper-inputs.json'), false);
  });
}
