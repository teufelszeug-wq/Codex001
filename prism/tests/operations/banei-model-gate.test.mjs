// Synthetic boundary fixtures only; no real races, programs or provider calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { access, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { runForecastPanel, verifyRacecard } from '../../src/operations/forecast_panel.mjs';

const cli = fileURLToPath(new URL('../../scripts/run_forecast_panel.mjs', import.meta.url));

function fixture({ authority = 'NAR', venue = 'OBIHIRO', surface = 'BANEI' } = {}) {
  const nar = authority === 'NAR';
  return {
    schema: 'prism.official_racecard/v1', authority,
    race_id: `20301115-${authority}-${venue}-11`, race_name: '合成ばんえい境界試験',
    race_date: '2030-11-15', venue: nar ? '帯広' : '京都', race_no: 11,
    entry_stage: 'DRAW_CONFIRMED', off_at: '2030-11-15T20:00:00+09:00',
    captured_at: '2030-11-14T18:00:00+09:00',
    official_url: nar
      ? 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=03&k_raceDate=2030%2F11%2F15&k_raceNo=11'
      : 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-banei-boundary',
    source_verified: true,
    source_verification: nar ? 'NAR_RACECARD_IDENTITY_MATCH' : 'JRA_RACECARD_IDENTITY_MATCH',
    source_sha256: 'f'.repeat(64), course: { surface, distance_m: 200, direction: null },
    runners: [1, 2, 3].map(horse_no => ({
      horse_no, frame_no: horse_no, horse_name: `合成馬${horse_no}`, jockey_name: '合成騎手',
      status: 'DECLARED', win_odds: horse_no * 5,
    })),
  };
}

async function scratch(t) {
  const folder = await mkdtemp(join(tmpdir(), 'prism-banei-gate-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  return folder;
}

function separateModel(error) {
  return error.code === 'BANEI_SEPARATE_MODEL_REQUIRED' &&
    error.message.includes('BANEI_SEPARATE_MODEL_REQUIRED');
}

for (const variant of [
  { name: 'OBIHIRO identity even with DIRT surface', card: fixture({ surface: 'DIRT' }) },
  { name: 'NAR BANEI surface even with another venue identity', card: fixture({ venue: 'KOCHI' }) },
]) {
  test(`rejects ${variant.name} before model, clock or output work`, async t => {
    const folder = await scratch(t); const output = join(folder, 'not-created');
    let modelCalls = 0; let clockCalls = 0;
    const model = async () => { modelCalls++; throw new Error('model must not run'); };
    model.provider = 'openai';
    await assert.rejects(runForecastPanel({ rawRacecard: variant.card, directory: output,
      model, modelIdentity: 'openai:synthetic', now: () => { clockCalls++; throw new Error('clock must not run'); } }), separateModel);
    assert.equal(modelCalls, 0); assert.equal(clockCalls, 0);
    await assert.rejects(access(output), { code: 'ENOENT' });
  });
}

test('rejects local-program and local-rule generation without creating execution caches', async t => {
  const folder = await scratch(t);
  for (const localProgram of [true, false]) {
    const output = join(folder, String(localProgram));
    await assert.rejects(runForecastPanel({ rawRacecard: fixture(), directory: output, localProgram,
      now: () => '2030-11-14T19:00:00+09:00' }), separateModel);
    await assert.rejects(access(output), { code: 'ENOENT' });
  }
});

test('leaves existing ledger bytes available and parser support intact', async t => {
  const folder = await scratch(t); const saved = join(folder, 'retained-ledger.json');
  const bytes = 'synthetic retained historical record\n'; await writeFile(saved, bytes);
  const card = fixture(); const parsed = verifyRacecard(card);
  assert.equal(parsed.course.surface, 'BANEI'); assert.equal(parsed.race_id, card.race_id);
  await assert.rejects(runForecastPanel({ rawRacecard: card, directory: folder,
    now: () => '2030-11-14T19:00:00+09:00' }), separateModel);
  assert.equal(await readFile(saved, 'utf8'), bytes);
  assert.deepEqual(await readdir(folder), ['retained-ledger.json']);
});

test('does not relabel malformed source or JRA BANEI input as a separate-model result', async t => {
  const folder = await scratch(t);
  for (const card of [
    { ...fixture(), source_verified: false },
    fixture({ authority: 'JRA', venue: 'KYOTO', surface: 'BANEI' }),
  ]) {
    let modelCalls = 0;
    await assert.rejects(runForecastPanel({ rawRacecard: card, directory: join(folder, card.authority),
      model: async () => { modelCalls++; }, modelIdentity: 'openai:synthetic' }), error =>
      error.code !== 'BANEI_SEPARATE_MODEL_REQUIRED' && /verified official forecast racecard required/.test(error.message));
    assert.equal(modelCalls, 0);
  }
  assert.deepEqual(await readdir(folder), []);
});

for (const mode of ['specialists', 'local', 'openai']) {
  test(`actual ${mode} CLI refuses BANEI before provider requests or output creation`, async t => {
    const folder = await scratch(t), cardPath = join(folder, 'card.json'), output = join(folder, 'output');
    const providerLog = join(folder, 'forbidden-provider.log'), guard = join(folder, 'network-guard.mjs');
    await writeFile(cardPath, JSON.stringify(fixture()));
    await writeFile(guard, `import { appendFileSync } from 'node:fs';\nglobalThis.fetch = async () => { appendFileSync(${JSON.stringify(providerLog)}, 'forbidden\\n'); throw new Error('provider requests forbidden'); };\n`);
    const env = { ...process.env, PYTHON: '/workspace/.venv-prism/bin/python',
      OPENAI_API_KEY: 'synthetic-not-a-real-key', PRISM_OPENAI_MODEL: 'synthetic-no-network-model',
      TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-banei-test-cache' };
    const run = spawnSync(process.execPath, ['--import', guard, cli, '--card', cardPath,
      '--out', output, '--model', mode], { env, encoding: 'utf8', timeout: 30_000 });
    assert.equal(run.status, 1, run.stderr);
    assert.match(run.stderr, /BANEI_SEPARATE_MODEL_REQUIRED/);
    assert.equal(run.stdout, '');
    await assert.rejects(access(output), { code: 'ENOENT' });
    await assert.rejects(access(providerLog), { code: 'ENOENT' });
  });
}
