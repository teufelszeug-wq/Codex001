// Synthetic RAM-only contracts, never new dialogue, forecasts or papers.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { forecastDigest } from '../../src/operations/forecast_history.mjs';

const script = fileURLToPath(new URL('../../scripts/qa_paper_handoff.mjs', import.meta.url));
const article = fileURLToPath(new URL('../../scripts/render_roundtable.mjs', import.meta.url));
const python = fileURLToPath(new URL('../../scripts/build_paper_handoff.py', import.meta.url));
const race = '20301115-JRA-KYOTO-11', privateText = 'SYNTHETIC_PRIVATE_HANDOFF_DO_NOT_EXPORT';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '', NODE: process.execPath,
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-saved-handoff-cache' };
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const json = path => readFile(path, 'utf8').then(JSON.parse);
async function fixture(t, declarations = false) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-saved-handoff-SYNTHETIC-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: privateText, race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: declarations ? 'DECLARATIONS' : 'DRAW_CONFIRMED', off_at: '2030-11-15T15:40:00+09:00',
    captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-saved-handoff',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH', source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3].map(number => ({ horse_no: declarations ? null : number,
      frame_no: declarations ? null : number, horse_id: String(2021000000 + number),
      horse_name: `合成馬${number}`, jockey_name: `合成騎手${number}`, status: 'DECLARED',
      official_rating: 116 - number * 4, win_odds: number * 6, pedigree: { sire: '合成父' }, history: [] })) };
  let instant = Date.parse('2030-11-14T18:00:00+09:00');
  const panel = await runForecastPanel({ rawRacecard: card, directory, localProgram: false,
    now: () => new Date(instant++).toISOString() });
  const folder = join(directory, race);
  return { directory, folder, declarations, ...panel,
    initialPath: join(folder, declarations ? 'declarations-v1.json' : 'v1.json'),
    meetingPath: join(folder, declarations ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json'),
    finalPath: join(folder, 'v2.json') };
}
function run(saved, extra = [], executable = 'node') {
  const args = executable === 'python' ? [python, '--saved-contract', '--history', saved.directory, '--race-id', race]
    : [script, '--history', saved.directory, '--race', race];
  if (saved.declarations) args.push('--declarations');
  return spawnSync(executable === 'python' ? 'python3' : process.execPath, [...args, ...extra], {
    env: { ...env, PYTHON: '/SYNTHETIC/missing-python', PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/missing-config' },
    encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000,
  });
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
function checked(result, declarations = false) {
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  assert.ok(!result.stdout.includes(privateText));
  const report = JSON.parse(result.stdout);
  assert.equal(report.schema, 'prism.saved_paper_handoff/v1');
  assert.equal(report.status, 'VERIFIED_SAVED_HANDOFF_CONTRACT');
  assert.equal(report.release_status, 'UNVERIFIED'); assert.equal(report.race_id, race);
  assert.equal(report.declarations, declarations); assert.equal(report.forecaster_count, 19);
  assert.equal(report.topics.length, 5); assert.equal(report.comparison_rows, declarations ? 0 : 19);
  assert.equal(report.layout_status, declarations ? 'DECLARATIONS_PREVIEW_ONLY' : 'VERIFIED_SAVED_FINAL');
  assert.equal(report.source.initial_phase, declarations ? 'DECLARATIONS' : 'PRELIMINARY');
  assert.equal(report.source.final_phase, declarations ? null : 'FINAL');
  for (const key of ['live_character_verification', 'official_card_raw_verification', 'semantic_content_verification']) {
    assert.equal(report[key], 'UNVERIFIED');
  }
  assert.equal(report.independent_dialogue_verified, false); assert.equal(report.training_verified, false);
  for (const key of ['new_dialogue_turns', 'verified_training_codepoints', 'model_updates', 'papers_generated']) assert.equal(report[key], 0);
  return report;
}

for (const declarations of [false, true]) {
  test(`metadata-only ${declarations ? 'declarations preview' : 'saved FINAL'} binds exact source bytes`, async t => {
    const saved = await fixture(t, declarations), before = await snapshot(saved.directory);
    const result = run(saved), report = checked(result, declarations);
    for (const [key, path] of [['initial_source', saved.initialPath], ['roundtable_source', saved.meetingPath],
      ...(!declarations ? [['final_source', saved.finalPath]] : [])]) {
      const bytes = await readFile(path); assert.deepEqual(report.source[key], { path, bytes: bytes.length, sha256: sha(bytes) });
    }
    if (declarations) assert.equal(report.source.final_source, null);
    const prose = saved.roundtable.topics.flatMap(topic => topic.turns.map(turn => turn.text));
    assert.ok(prose.every(text => !result.stdout.includes(text)));
    for (const key of ['records', 'diagnoses', 'picks', 'tickets', 'probability_model', 'text']) assert.ok(!result.stdout.includes('"' + key + '":'));
    assert.deepEqual(await snapshot(saved.directory), before);
  });
}

test('later UPDATE and post-final candidate are not loaded or selected over saved v2 FINAL', async t => {
  const saved = await fixture(t), original = checked(run(saved));
  await writeFile(join(saved.folder, 'v3.json'), privateText);
  await writeFile(join(saved.folder, 'final-candidate.json'), privateText);
  const before = await snapshot(saved.directory), next = checked(run(saved));
  assert.deepEqual({ ...next, inspected_at: null }, { ...original, inspected_at: null });
  assert.deepEqual(await snapshot(saved.directory), before);
});

for (const [name, mutate] of [
  ['phase UPDATE', final => { final.metadata.phase = 'UPDATE'; }],
  ['missing phase', final => { delete final.metadata.phase; }],
  ['changed input SHA', final => { final.metadata.input_sha256 = 'a'.repeat(64); }],
  ['changed previous SHA', final => { final.previous_sha256 = 'a'.repeat(64); }],
  ['changed meeting SHA', final => { final.metadata.roundtable_sha256 = 'a'.repeat(64); }],
  ['missing comparison', final => { delete final.metadata.post_roundtable; }],
  ['later candidate comparison', final => { final.metadata.post_roundtable[0].reason = privateText; }],
  ['missing roster member', final => { final.records.pop(); }],
  ['duplicate execution ID', final => { final.records[1].execution_id = final.records[0].execution_id; }],
  ['renamed roster', final => { final.records[0].display_name = privateText; }],
  ['after off', final => { final.saved_at = final.off_at; }],
]) {
  test('resealed invalid final is rejected without private source text: ' + name, async t => {
    const saved = await fixture(t), final = await json(saved.finalPath);
    mutate(final); final.content_sha256 = forecastDigest(final);
    await writeFile(saved.finalPath, JSON.stringify(final));
    const before = await snapshot(saved.directory), result = run(saved);
    assert.equal(result.status, 2); assert.equal(result.stdout, '');
    assert.match(result.stderr, /saved paper handoff QA failed/); assert.ok(!result.stderr.includes(privateText));
    assert.deepEqual(await snapshot(saved.directory), before);
  });
}

test('same-time initial and before-meeting finals cannot pass a resealed contract', async t => {
  const saved = await fixture(t), final = await json(saved.finalPath);
  for (const savedAt of [saved.initial.saved_at, new Date(Date.parse(saved.initial.saved_at) + 1).toISOString()]) {
    final.saved_at = savedAt; final.content_sha256 = forecastDigest(final);
    await writeFile(saved.finalPath, JSON.stringify(final));
    const result = run(saved); assert.equal(result.status, 2); assert.equal(result.stdout, '');
  }
});

test('missing FINAL never degrades into a preview or latest-version selection', async t => {
  const saved = await fixture(t); await rm(saved.finalPath);
  await writeFile(join(saved.folder, 'v3.json'), JSON.stringify(saved.final));
  const result = run(saved); assert.equal(result.status, 2); assert.equal(result.stdout, '');
});

test('both missing input SHAs fail despite re-sealed initial, meeting and final bindings', async t => {
  const saved = await fixture(t), initial = await json(saved.initialPath), meeting = await json(saved.meetingPath), final = await json(saved.finalPath);
  delete initial.metadata.input_sha256; initial.content_sha256 = forecastDigest(initial);
  meeting.initial_sha256 = initial.content_sha256;
  delete final.metadata.input_sha256; final.previous_sha256 = initial.content_sha256;
  final.metadata.roundtable_sha256 = sha(JSON.stringify(meeting)); final.content_sha256 = forecastDigest(final);
  await writeFile(saved.initialPath, JSON.stringify(initial)); await writeFile(saved.meetingPath, JSON.stringify(meeting));
  await writeFile(saved.finalPath, JSON.stringify(final));
  const result = run(saved); assert.equal(result.status, 2); assert.equal(result.stdout, '');
  assert.match(result.stderr, /saved paper handoff QA failed/);
});

test('an incorrect preliminary phase fails both metadata and article paths', async t => {
  const saved = await fixture(t), initial = await json(saved.initialPath);
  initial.metadata.phase = 'UPDATE'; initial.content_sha256 = forecastDigest(initial);
  await writeFile(saved.initialPath, JSON.stringify(initial));
  assert.equal(run(saved).status, 2);
  const result = spawnSync(process.execPath, [article, '--history', saved.directory, '--race', race, '--stdout-article'], { env, encoding: 'utf8' });
  assert.equal(result.status, 1); assert.equal(result.stdout, '');
});

test('strict UTF8 decoding refuses replacement-character source binding', async t => {
  const saved = await fixture(t), meeting = await readFile(saved.meetingPath);
  await writeFile(saved.meetingPath, Buffer.concat([meeting, Buffer.from([0xff])]));
  const result = run(saved); assert.equal(result.status, 2); assert.equal(result.stdout, '');
});

test('output/config options and unsafe race IDs are rejected without writing', async t => {
  const saved = await fixture(t), before = await snapshot(saved.directory);
  for (const extra of [['--out', join(saved.directory, 'forbidden.json')], ['--config', '/SYNTHETIC/missing'], ['--race', '../escape']]) {
    const result = run(saved, extra); assert.equal(result.status, 2); assert.equal(result.stdout, '');
  }
  assert.deepEqual(await snapshot(saved.directory), before);
});

for (const declarations of [false, true]) {
  test(`Python saved-contract entry matches Node ${declarations ? 'preview' : 'FINAL'} metadata and refuses out`, async t => {
    const saved = await fixture(t, declarations), before = await snapshot(saved.directory);
    const node = checked(run(saved), declarations), bridge = checked(run(saved, [], 'python'), declarations);
    assert.deepEqual({ ...bridge, inspected_at: null }, { ...node, inspected_at: null });
    const refused = run(saved, ['--out', join(saved.directory, 'forbidden.json')], 'python');
    assert.equal(refused.status, 2); assert.equal(refused.stdout, '');
    assert.deepEqual(await snapshot(saved.directory), before);
  });
}
