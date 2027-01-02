// Synthetic sources only: no official/network/model-training/publication credit.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { forecastDigest } from '../../src/operations/forecast_history.mjs';
import { CORPUS_MANIFEST_SCHEMA, measureCorpusManifest, measureTextReuse } from '../../src/operations/roundtable_corpus.mjs';

const script = fileURLToPath(new URL('../../scripts/measure_roundtable_corpus.mjs', import.meta.url));
const race = '20301115-JRA-KYOTO-11';
const env = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '',
  PYTHONDONTWRITEBYTECODE: '1', TMPDIR: '/dev/shm', XDG_CACHE_HOME: '/dev/shm/prism-corpus-cache' };
const sha = data => createHash('sha256').update(data).digest('hex');
const json = path => readFile(path, 'utf8').then(JSON.parse);
const metric = texts => ({ turns: texts.length, codepoints: texts.reduce((n, text) => n + [...text].length, 0),
  utf8_bytes: texts.reduce((n, text) => n + Buffer.byteLength(text), 0) });
function partitionSum(partitions) {
  return Object.values(partitions).reduce((sum, row) => ({ turns: sum.turns + row.turns,
    codepoints: sum.codepoints + row.codepoints, utf8_bytes: sum.utf8_bytes + row.utf8_bytes }),
  { turns: 0, codepoints: 0, utf8_bytes: 0 });
}
async function scratch(t) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-corpus-SYNTHETIC-'));
  t.after(() => rm(directory, { recursive: true, force: true })); return directory;
}
async function fixture(t, declarations = false) {
  const directory = await scratch(t);
  const card = { schema: 'prism.official_racecard/v1', authority: 'JRA', race_id: race,
    race_name: '合成文字集計', race_date: '2030-11-15', venue: '京都', race_no: 11,
    entry_stage: declarations ? 'DECLARATIONS' : 'DRAW_CONFIRMED',
    off_at: '2030-11-15T15:40:00+09:00', captured_at: '2030-11-14T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-corpus',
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
    spec: { history: directory, race_id: race, declarations } };
}
const manifest = (baseline, targets) => ({ schema: CORPUS_MANIFEST_SCHEMA, baseline, targets });
async function cli(saved, value, extra = [], overrides = {}) {
  const path = join(saved.directory, 'manifest.json'); await writeFile(path, JSON.stringify(value));
  return spawnSync(process.execPath, [script, '--manifest', path, ...extra],
    { env: { ...env, ...overrides }, encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30_000 });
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
function reverseKeys(value) {
  return Array.isArray(value) ? value.map(reverseKeys) : value && typeof value === 'object'
    ? Object.fromEntries(Object.entries(value).reverse().map(([key, item]) => [key, reverseKeys(item)])) : value;
}
async function copySource(t, saved, mutate = value => value) {
  const directory = await scratch(t), folder = join(directory, race); await mkdir(folder);
  const initial = await readFile(saved.initialPath);
  await writeFile(join(folder, saved.declarations ? 'declarations-v1.json' : 'v1.json'), '\n' + initial.toString('utf8') + '\n');
  const meeting = mutate(await json(saved.meetingPath));
  await writeFile(join(folder, saved.declarations ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json'), JSON.stringify(meeting, null, 4));
  return { history: directory, race_id: race, declarations: saved.declarations };
}

// Exact strings and accounting are independent of source/meeting generation.
test('baseline wins on every occurrence, then target duplicates; all three partitions balance', () => {
  const baseline = ['基準🐎'], targets = ['新規', '基準🐎', '新規', '基準🐎', '別'];
  const report = measureTextReuse(baseline, targets);
  assert.deepEqual(report.classifications, ['exact_unmatched', 'baseline_reuse', 'within_target_duplicate', 'baseline_reuse', 'exact_unmatched']);
  assert.deepEqual(report.raw, metric(targets)); assert.deepEqual(partitionSum(report.partitions), report.raw);
  assert.deepEqual(report.partitions.baseline_reuse, metric(['基準🐎', '基準🐎']));
  assert.deepEqual(report.partitions.within_target_duplicate, metric(['新規']));
});
test('Unicode codepoints and UTF8 bytes differ from UTF16 units and do not normalize text', () => {
  const targets = ['🐎', 'é', 'e\u0301', 'Ａ', 'A', ' A', 'A ', 'A\n', 'A'];
  const report = measureTextReuse([], targets);
  assert.deepEqual(report.raw, metric(targets));
  assert.equal(report.partitions.within_target_duplicate.turns, 1);
  assert.equal(report.partitions.exact_unmatched.turns, 8);
  assert.equal(measureTextReuse([], ['🐎']).raw.codepoints, 1);
  assert.equal(measureTextReuse([], ['🐎']).raw.utf8_bytes, 4);
  assert.deepEqual(partitionSum(report.partitions), report.raw);
});
test('sparse text arrays cannot hide absent values from validation', () => {
  assert.throws(() => measureTextReuse(new Array(1), []), /Unicode/);
  assert.throws(() => measureTextReuse([], new Array(1)), /Unicode/);
});
for (const invalid of [undefined, 9, {}, '\ud800', '\udfff']) {
  test('invalid text is rejected without replacement SHA: ' + String(invalid), () => {
    assert.throws(() => measureTextReuse([], [invalid]), /Unicode/);
  });
}

test('validated source copies dedup separately while requested occurrence totals stay visible', async t => {
  const saved = await fixture(t), copy = await copySource(t, saved, reverseKeys);
  const report = await measureCorpusManifest(manifest([saved.spec, copy], [saved.spec, copy, saved.spec]));
  assert.equal(report.status, 'MEASURED_EXACT_TEXT_ONLY');
  assert.equal(report.baseline.requested_sources, 2); assert.equal(report.baseline.distinct_sources, 1);
  assert.equal(report.baseline.duplicate_source_copies, 1);
  assert.equal(report.targets.requested_sources, 3); assert.equal(report.targets.distinct_sources, 1);
  assert.equal(report.targets.duplicate_source_copies, 2);
  assert.equal(report.targets.raw_requested_text.codepoints, report.targets.distinct_source_text.codepoints * 3);
  assert.equal(report.targets.exact_text_partitions.baseline_reuse.turns, report.targets.distinct_source_text.turns);
  assert.equal(report.targets.exact_text_partitions.exact_unmatched.turns, 0);
  const [a, b] = report.targets.sources;
  assert.equal(a.source_identity_sha256, b.source_identity_sha256);
  assert.notEqual(a.roundtable_source.sha256, b.roundtable_source.sha256);
  assert.ok(report.targets.sources.every(source => source.initial_source.bytes > 0 && source.roundtable_source.bytes > 0));
});

test('source-unique target text partitions reuse and repeated unmatched turns without exporting prose', async t => {
  const saved = await fixture(t);
  const privateText = 'SYNTHETIC private target 🐎 e\u0301';
  const copy = await copySource(t, saved, meeting => {
    meeting.topics[0].turns[0].text = privateText; meeting.topics[1].turns[0].text = privateText;
    return meeting;
  });
  const report = await measureCorpusManifest(manifest([saved.spec], [copy]));
  assert.deepEqual(report.targets.exact_text_partitions.exact_unmatched, metric([privateText]));
  assert.deepEqual(report.targets.exact_text_partitions.within_target_duplicate, metric([privateText]));
  assert.deepEqual(partitionSum(report.targets.exact_text_partitions), report.targets.distinct_source_text);
  assert.equal(report.targets.turns.filter(row => row.text_sha256 === sha(Buffer.from(privateText))).length, 2);
  assert.ok(!JSON.stringify(report).includes(privateText));
  assert.equal(report.training_characters_verified, 0); assert.equal(report.training_eligibility_verified, false);
  assert.equal(report.semantic_novelty_verified, false); assert.equal(report.daily_gate_evaluated, false);
  assert.equal(report.legacy_DailyGate_unchanged, true); assert.equal(report.model_training_updates, 0);
  assert.equal(report.baseline_temporal_priority_verified, false);
  assert.equal(report.baseline_reuse_is_historical_copying_proof, false);
  assert.ok(Number.isFinite(Date.parse(report.measured_at)));
});

test('recorded v2 panel context is counted without fabricating an independent execution', async t => {
  const saved = await fixture(t), report = await measureCorpusManifest(manifest([saved.spec], [saved.spec]));
  const editorial = report.targets.turns.find(turn => turn.classification === 'RECORDED_INITIAL_PANEL_CONTEXT');
  assert.ok(editorial); assert.equal(editorial.recorded_execution_id, null);
  assert.equal(editorial.execution_id_field_present, false);
  assert.equal(editorial.recorded_initial_execution_id, null);
  assert.equal(editorial.recorded_source_initial_execution_ids.length, 19);
  assert.equal(editorial.generation_mode, 'PROGRAM_ASSEMBLED');
  assert.ok(report.targets.turns.filter(turn => turn.classification === 'DIRECT_INITIAL_EXECUTION_ID')
    .every(turn => turn.recorded_source_initial_execution_ids.length === 1));
  assert.equal(report.independent_dialogue_verified, false); assert.equal(report.new_meetings, 0);
});

test('legacy editorial null and missing ID sets remain recorded null, not reconstructed panel IDs', async t => {
  const saved = await fixture(t);
  const copy = await copySource(t, saved, meeting => {
    delete meeting.generation.evidence_provenance_schema;
    for (const turn of meeting.topics.flatMap(topic => topic.turns)) {
      delete turn.evidence_basis.source_scope; delete turn.evidence_basis.source_initial_execution_ids;
    }
    return meeting;
  });
  const report = await measureCorpusManifest(manifest([saved.spec], [copy]));
  assert.ok(report.targets.provenance.LEGACY_EDITORIAL_NULL > 0);
  assert.equal(report.targets.provenance.RECORDED_INITIAL_PANEL_CONTEXT, 0);
  assert.ok(report.targets.turns.every(turn => turn.recorded_source_initial_execution_ids === null));
  assert.ok(report.targets.turns.every(turn => turn.source_initial_execution_ids_field_present === false));
});

test('entirely historical missing provenance stays UNBOUND and generation unrecorded', async t => {
  const saved = await fixture(t);
  const copy = await copySource(t, saved, meeting => {
    delete meeting.generation; delete meeting.character_registry;
    for (const turn of meeting.topics.flatMap(topic => topic.turns)) {
      delete turn.evidence_basis; delete turn.character_provenance; delete turn.generation_mode; delete turn.character_id;
    }
    return meeting;
  });
  const report = await measureCorpusManifest(manifest([saved.spec], [copy]));
  assert.ok(report.targets.provenance.LEGACY_UNBOUND > 0);
  assert.ok(report.targets.turns.every(turn => turn.generation_mode === null && turn.character_provenance === null));
  assert.equal(report.targets.sources[0].generation, null);
});

test('declarations retain their separate unnumbered initial/meeting source contract', async t => {
  const saved = await fixture(t, true), report = await measureCorpusManifest(manifest([saved.spec], [saved.spec]));
  assert.equal(report.targets.sources[0].declarations, true);
  assert.match(report.targets.sources[0].initial_validation, /verifyDeclarations/);
  assert.ok(report.targets.sources[0].initial_source.path.endsWith('declarations-v1.json'));
  assert.equal(report.targets.distinct_source_text.turns, saved.roundtable.topics.flatMap(topic => topic.turns).length);
});

for (const [name, mutate] of [
  ['missing baseline', value => { delete value.baseline; }],
  ['empty baseline', value => { value.baseline = []; }],
  ['missing targets', value => { delete value.targets; }],
  ['empty targets', value => { value.targets = []; }],
  ['unknown schema', value => { value.schema = 'invented'; }],
  ['unknown key', value => { value.sidecar = 'later candidate'; }],
  ['bad race', value => { value.baseline[0].race_id = '../escape'; }],
  ['bad declarations', value => { value.baseline[0].declarations = 'true'; }],
]) {
  test(name + ' fails closed with no ordinary census stdout', async t => {
    const saved = await fixture(t), value = manifest([structuredClone(saved.spec)], [saved.spec]); mutate(value);
    const p = await cli(saved, value); assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.ok(p.stderr);
  });
}

test('later missing baseline does not silently shrink to the valid first baseline', async t => {
  const saved = await fixture(t);
  const p = await cli(saved, manifest([saved.spec, { history: join(saved.directory, 'missing'), race_id: race }], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.match(p.stderr, /ENOENT/);
});

test('initial identity/hash and complete roster must validate before counting', async t => {
  const saved = await fixture(t), initial = await json(saved.initialPath);
  initial.records[0].display_name = 'SYNTHETIC wrong author'; initial.content_sha256 = forecastDigest(initial);
  await writeFile(saved.initialPath, JSON.stringify(initial));
  const p = await cli(saved, manifest([saved.spec], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.match(p.stderr, /invalid initial source contract/);
});

test('corrupt baseline UTF8 fails without leaking the raw source snippet', async t => {
  const saved = await fixture(t); await writeFile(saved.meetingPath, Buffer.from([0xff]));
  const p = await cli(saved, manifest([saved.spec], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.match(p.stderr, /invalid UTF-8 JSON source/);
});

test('malformed JSON never echoes source prose in a parse error', async t => {
  const saved = await fixture(t), secret = 'SYNTHETIC-PRIVATE-PROSE'; await writeFile(saved.meetingPath, secret);
  const p = await cli(saved, manifest([saved.spec], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.ok(!p.stderr.includes(secret));
});

test('malformed turn identity cannot leak source prose through validator diagnostics', async t => {
  const saved = await fixture(t), meeting = await json(saved.meetingPath), secret = 'SYNTHETIC-PRIVATE-TURN-ID';
  meeting.topics[0].turns[0].turn_id = secret; await writeFile(saved.meetingPath, JSON.stringify(meeting));
  const p = await cli(saved, manifest([saved.spec], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.match(p.stderr, /invalid saved roundtable source contract/);
  assert.ok(!p.stderr.includes(secret));
});

test('escaped lone-surrogate source text is rejected instead of hashed as replacement UTF8', async t => {
  const saved = await fixture(t), meeting = await json(saved.meetingPath); meeting.topics[0].turns[0].text = '\ud800';
  await writeFile(saved.meetingPath, JSON.stringify(meeting));
  const p = await cli(saved, manifest([saved.spec], [saved.spec]));
  assert.equal(p.status, 2); assert.equal(p.stdout, ''); assert.match(p.stderr, /Unicode/);
});

test('stdout-only CLI ignores invalid Python/config and reads no sidecar/candidate or output file', async t => {
  const saved = await fixture(t);
  await writeFile(join(saved.folder, 'later-input-set-only.json'), 'SYNTHETIC malformed after-final annotation');
  await writeFile(join(saved.folder, 'roundtable-candidate.json'), 'SYNTHETIC malformed candidate');
  const path = join(saved.directory, 'manifest.json'); await writeFile(path, JSON.stringify(manifest([saved.spec], [saved.spec])));
  const before = await snapshot(saved.directory);
  const p = spawnSync(process.execPath, [script, '--manifest', path], { env: { ...env,
    PYTHON: '/SYNTHETIC/missing-python', PRISM_OPERATIONS_CONFIG: '/SYNTHETIC/missing-config' },
  encoding: 'utf8', maxBuffer: 8_000_000, timeout: 30000 });
  assert.equal(p.status, 0, p.stderr); assert.equal(p.stderr, '');
  const report = JSON.parse(p.stdout); assert.equal(report.status, 'MEASURED_EXACT_TEXT_ONLY');
  assert.equal(report.sidecars_or_after_final_candidates_consumed, false);
  assert.equal(report.manifest_source.bytes, (await readFile(path)).length);
  assert.equal(report.manifest_source.sha256, sha(await readFile(path)));
  assert.deepEqual(await snapshot(saved.directory), before);
  const rejected = await cli(saved, manifest([saved.spec], [saved.spec]), ['--out', join(saved.directory, 'forbidden.json')]);
  assert.equal(rejected.status, 2); assert.equal(rejected.stdout, ''); assert.match(rejected.stderr, /Unknown option/);
});
