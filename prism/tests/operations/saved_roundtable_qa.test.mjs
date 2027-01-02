// Synthetic RAM-only saved-contract checks; no new real dialogue/training/release.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { chmod, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { forecastDigest } from '../../src/operations/forecast_history.mjs';

const nodeScript = fileURLToPath(new URL('../../scripts/qa_saved_roundtable.mjs', import.meta.url));
const pythonScript = fileURLToPath(new URL('../../scripts/qa_roundtable.py', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const secret = 'SYNTHETIC_PRIVATE_SPEECH_DO_NOT_ECHO';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '', NODE: process.execPath,
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-saved-qa-cache' };
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const json = path => readFile(path, 'utf8').then(JSON.parse);
async function scratch(t) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-saved-qa-SYNTHETIC-'));
  t.after(() => rm(directory, { recursive: true, force: true })); return directory;
}
async function fixture(t, declarations = false) {
  const directory = await scratch(t);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: '合成保存座談会QA', race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: declarations ? 'DECLARATIONS' : 'DRAW_CONFIRMED',
    off_at: '2030-11-15T15:40:00+09:00', captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-saved-qa',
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
    meetingPath: join(folder, declarations ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json') };
}
function run(saved, { python = false, extra = [], overrides = {} } = {}) {
  return spawnSync(python ? 'python3' : process.execPath,
    [python ? pythonScript : nodeScript, '--history', saved.directory, '--race', race,
      ...(saved.declarations ? ['--declarations'] : []), ...extra],
    { env: { ...env, ...overrides }, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000 });
}
function checked(result) {
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  const report = JSON.parse(result.stdout);
  assert.equal(report.status, 'VERIFIED_SAVED_CONTRACT'); assert.equal(report.release_status, 'UNVERIFIED');
  assert.equal(report.race_id, race); assert.equal(report.forecaster_count, 19);
  assert.equal(report.independent_dialogue_verified, false); assert.equal(report.training_verified, false);
  assert.equal(report.new_dialogue_turns, 0); assert.equal(report.verified_training_codepoints, 0);
  assert.equal(report.model_updates, 0); assert.equal(report.live_character_verification, 'UNVERIFIED');
  assert.equal(report.official_card_raw_verification, 'UNVERIFIED');
  assert.equal(report.final_forecast_verification, 'UNVERIFIED');
  assert.equal(report.semantic_content_verification, 'UNVERIFIED');
  return report;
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
async function fakeNode(saved, body) {
  const path = join(saved.directory, 'SYNTHETIC-child.mjs');
  await writeFile(path, '#!/usr/bin/env node\n' + body); await chmod(path, 0o700); return path;
}

for (const declarations of [false, true]) {
  test(`current ${declarations ? 'declarations' : 'numbered'} sources use normal validators and metadata only`, async t => {
    const saved = await fixture(t, declarations), before = await snapshot(saved.directory);
    assert.equal(saved.roundtable.topics.at(-1).turns.at(-1).speaker_id, 'PRISM-EDITOR-01');
    const nodeResult = run(saved, { overrides: { PYTHON: '/SYNTHETIC/missing', PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/missing' } });
    const node = checked(nodeResult);
    const bridge = checked(run(saved, { python: true }));
    assert.deepEqual({ ...node, inspected_at: null }, { ...bridge, inspected_at: null });
    assert.equal(node.declarations, declarations); assert.equal(node.topics.length, 5);
    assert.equal(node.recorded_source_id_set_turns, node.turns);
    assert.equal(node.character_provenance_status, 'VERIFIED_CACHED_CONTRACT');
    assert.equal(node.character_registry_participants, 20);
    assert.equal(node.character_source_access.live_status, 'NOT_RECHECKED');
    assert.equal(node.provenance.LEGACY_EDITORIAL_NULL, 0);
    assert.ok(node.provenance.RECORDED_INITIAL_PANEL_CONTEXT > 0);
    for (const [field, path] of [['initial_source', saved.initialPath], ['roundtable_source', saved.meetingPath]]) {
      const bytes = await readFile(path); assert.deepEqual(node.source[field], { path, bytes: bytes.length, sha256: sha(bytes) });
    }
    const texts = saved.roundtable.topics.flatMap(topic => topic.turns.map(turn => turn.text));
    assert.equal(node.text_codepoints, texts.reduce((sum, text) => sum + [...text].length, 0));
    assert.ok(texts.every(text => !nodeResult.stdout.includes(text)));
    assert.deepEqual(await snapshot(saved.directory), before);
  });
}

test('historical editorial nulls and absent ID sets remain recorded as absent', async t => {
  const saved = await fixture(t), meeting = await json(saved.meetingPath);
  delete meeting.generation.evidence_provenance_schema;
  for (const topic of meeting.topics) for (const turn of topic.turns) {
    delete turn.evidence_basis.source_scope; delete turn.evidence_basis.source_initial_execution_ids;
  }
  await writeFile(saved.meetingPath, JSON.stringify(meeting));
  const before = await snapshot(saved.directory), report = checked(run(saved, { python: true }));
  assert.ok(report.provenance.LEGACY_EDITORIAL_NULL > 0);
  assert.equal(report.recorded_source_id_set_turns, 0);
  assert.equal(report.character_provenance_status, 'VERIFIED_CACHED_CONTRACT');
  assert.deepEqual(await snapshot(saved.directory), before);
});

test('originals without provenance do not borrow a registry or certify a live cache', async t => {
  const saved = await fixture(t), meeting = await json(saved.meetingPath);
  delete meeting.generation.character_provenance_schema; delete meeting.generation.evidence_provenance_schema;
  meeting.character_registry = { participants: [secret], source_access: { live_status: secret } };
  for (const topic of meeting.topics) for (const turn of topic.turns) {
    delete turn.character_provenance; delete turn.evidence_basis;
    delete turn.character_id; delete turn.generation_mode;
  }
  await writeFile(saved.meetingPath, JSON.stringify(meeting));
  const before = await snapshot(saved.directory), result = run(saved, { python: true }), report = checked(result);
  assert.equal(report.character_provenance_status, 'UNVERIFIED');
  assert.equal(report.recorded_character_provenance_turns, 0);
  assert.ok(report.provenance.LEGACY_UNBOUND > 0);
  assert.equal(report.character_source_access, null); assert.equal(report.character_registry_participants, null);
  assert.ok(!result.stdout.includes(secret)); assert.deepEqual(await snapshot(saved.directory), before);
});

const corruptions = [
  ['initial hash', (initial) => { initial.race_name = secret; }],
  ['resealed duplicate execution ID', initial => { initial.records[1].execution_id = initial.records[0].execution_id; initial.content_sha256 = forecastDigest(initial); }],
  ['resealed wrong roster name', initial => { initial.records[1].display_name = secret; initial.content_sha256 = forecastDigest(initial); }],
  ['initial schema', initial => { initial.schema = secret; initial.content_sha256 = forecastDigest(initial); }],
  ['missing topic', (_, meeting) => { meeting.topics.splice(1, 1); }],
  ['speaker identity', (_, meeting) => { meeting.topics[0].turns[1].speaker_id = secret; }],
  ['reply chain', (_, meeting) => { meeting.topics[0].turns[1].responds_to = 9999; }],
  ['independent claim', (_, meeting) => { meeting.generation.independent_model_utterances = true; }],
  ['invented character settings', (_, meeting) => { meeting.topics[0].turns[1].character_provenance.settings_version = secret; }],
  ['missing turn provenance', (_, meeting) => { delete meeting.topics[0].turns[1].character_provenance; }],
  ['invented source ID set', (_, meeting) => { meeting.topics[0].turns[0].evidence_basis.source_initial_execution_ids = [secret]; }],
  ['post-off meeting', (_, meeting) => { meeting.recorded_at = '2030-11-15T15:40:00+09:00'; }],
];
for (const [name, mutate] of corruptions) {
  test('invalid saved contract rejected without source prose: ' + name, async t => {
    const saved = await fixture(t), initial = await json(saved.initialPath), meeting = await json(saved.meetingPath);
    mutate(initial, meeting); meeting.topics[0].turns[0].text = secret;
    await writeFile(saved.initialPath, JSON.stringify(initial)); await writeFile(saved.meetingPath, JSON.stringify(meeting));
    const before = await snapshot(saved.directory);
    for (const python of [false, true]) {
      const result = run(saved, { python }); assert.equal(result.status, 2); assert.equal(result.stdout, '');
      assert.match(result.stderr, /saved roundtable QA failed/); assert.ok(!result.stderr.includes(secret));
    }
    assert.deepEqual(await snapshot(saved.directory), before);
  });
}

test('mixed output/legacy modes and missing current arguments fail before output', async t => {
  const saved = await fixture(t), before = await snapshot(saved.directory);
  for (const extra of [['--out', join(saved.directory, 'forbidden.json')], ['--racecard', '/SYNTHETIC/card'],
    ['--roundtable', '/SYNTHETIC/discussion'], ['--characters', '/SYNTHETIC/characters']]) {
    const result = run(saved, { python: true, extra }); assert.equal(result.status, 2); assert.equal(result.stdout, '');
  }
  for (const args of [['--history', saved.directory], ['--race', race], ['--declarations']]) {
    const result = spawnSync('python3', [pythonScript, ...args], { env, encoding: 'utf8' });
    assert.equal(result.status, 2); assert.equal(result.stdout, '');
  }
  const direct = run(saved, { extra: ['--out', join(saved.directory, 'forbidden.json')] });
  assert.equal(direct.status, 2); assert.equal(direct.stdout, ''); assert.deepEqual(await snapshot(saved.directory), before);
});

test('legacy CLI input/output contract remains the same golden report', async t => {
  const directory = await scratch(t), card = { race_id: 'SYNTHETIC-LEGACY', off_at: '2030-11-15T15:00:00+09:00',
    runners: [{ horse_name: '合成馬' }] };
  const characters = [{ url: 'https://example.com/editor', name: '篠宮律' }, { url: 'https://example.com/rio', name: 'りお' }];
  const speeches = characters.map(person => ({ character_url: person.url, name: person.name,
    character_version: 'SYNTHETIC-v1', verified_at: '2030-11-14T12:00:00+09:00', text: '合成馬', execution_mode: 'assembled' }));
  const discussion = { race_id: card.race_id, completed_at: '2030-11-14T13:00:00+09:00',
    topics: ['全頭診断', 'コース馬場', '調教・状態・取材', '本命比較・反論', '買い目'].map(title => ({ title, speeches })) };
  for (const [name, value] of Object.entries({ card, discussion, characters })) await writeFile(join(directory, name + '.json'), JSON.stringify(value));
  const output = join(directory, 'legacy-report.json');
  const result = spawnSync('python3', [pythonScript, '--racecard', join(directory, 'card.json'), '--roundtable',
    join(directory, 'discussion.json'), '--characters', join(directory, 'characters.json'), '--out', output], { env, encoding: 'utf8' });
  assert.equal(result.status, 0, result.stderr); assert.equal(result.stderr, '');
  assert.deepEqual(JSON.parse(result.stdout), { schema: 'prism.roundtable_qa/v1', race_id: card.race_id,
    status: 'PASS', runner_count: 1, topics: 5, speeches: 10, characters_verified: 2, characters_in_speeches: 2,
    text_chars: 39, missing_horses: [], failures: [], independent_execution_claims: 0 });
  assert.equal(await readFile(output, 'utf8'), result.stdout);
});

test('Python bridge rejects malformed child output and unsupported credit', async t => {
  const saved = await fixture(t), valid = checked(run(saved));
  const cases = [
    'process.stderr.write(' + JSON.stringify(secret) + '); process.exitCode = 2;',
    'process.stdout.write("not JSON");',
    'process.stdout.write(Buffer.from([0xff]));',
    ...[
      value => { value.status = 'PASS'; },
      value => { value.release_status = 'PASS'; },
      value => { value.new_dialogue_turns = 1; },
      value => { value.provenance.LEGACY_UNBOUND += 1; },
      value => { value.source.initial_source.sha256 = 'a'.repeat(64); },
      value => { value.source.text = secret; },
      value => { value.inspected_at = '2030-01-01T00:00:00'; },
      value => { value.character_source_access.live_status = 'LIVE_VERIFIED'; },
      value => { value.recorded_source_id_set_turns = 0; },
    ].map(mutate => { const value = structuredClone(valid); mutate(value); return 'process.stdout.write(' + JSON.stringify(JSON.stringify(value)) + ');'; }),
  ];
  for (const body of cases) {
    const launcher = await fakeNode(saved, body), before = await snapshot(saved.directory);
    const result = run(saved, { python: true, overrides: { NODE: launcher } });
    assert.equal(result.status, 2); assert.equal(result.stdout, ''); assert.ok(!result.stderr.includes(secret));
    assert.match(result.stderr, /saved roundtable QA failed/); assert.deepEqual(await snapshot(saved.directory), before);
  }
  const missing = run(saved, { python: true, overrides: { NODE: '/SYNTHETIC/missing-node' } });
  assert.equal(missing.status, 2); assert.equal(missing.stdout, '');
});
