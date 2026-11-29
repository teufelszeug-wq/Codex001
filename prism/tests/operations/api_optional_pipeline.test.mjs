// Synthetic pipeline fixtures only: these are not real race forecasts or AI calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { runForecastPanel } from '../../src/operations/forecast_panel.mjs';
import { createPreRaceLedger } from '../../src/operations/forecast_history.mjs';
import { settleForecast } from '../../src/operations/settlement.mjs';

const exporter = fileURLToPath(new URL('../../scripts/export_newspaper_inputs.mjs', import.meta.url));
const sha = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const withoutApi = { ...process.env, OPENAI_API_KEY: '', PRISM_OPENAI_MODEL: '' };

function clock() {
  let instant = Date.parse('2026-11-13T18:00:00+09:00');
  return () => new Date(instant++).toISOString();
}

function fixture() {
  return {
    schema: 'prism.official_racecard/v1', authority: 'JRA',
    race_id: '20261115-JRA-KYOTO-11', race_name: '架空API不要接続試験',
    race_date: '2026-11-15', venue: '京都', race_no: 11,
    entry_stage: 'DRAW_CONFIRMED', off_at: '2026-11-15T15:40:00+09:00',
    captured_at: '2026-11-13T17:00:00+09:00',
    official_url: 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-api-optional-test',
    source_verified: true, source_verification: 'JRA_RACECARD_IDENTITY_MATCH',
    source_sha256: 'f'.repeat(64),
    course: { surface: 'TURF', distance_m: 2200, direction: 'RIGHT' },
    runners: [1, 2, 3, 4].map(number => ({
      horse_no: number, frame_no: number, horse_id: String(2021000000 + number),
      horse_name: `架空接続馬${number}`, jockey_name: `架空騎手${number}`,
      status: number === 4 ? 'SCRATCHED' : 'DECLARED',
      official_rating: 116 - number * 4, win_odds: number * 6,
      pedigree: { sire: '架空共通父' },
      history: [0, 1].map(index => ({
        date: index ? '2026-09-13' : '2026-10-04', venue: '京都',
        surface: 'TURF', distance_m: 2200, field_size: 12,
        finish: number + index, rating: 117 - number * 4 - index,
        first_call: number + index, last_3f: 33 + number / 2 + index / 10,
        jockey_name: `架空騎手${number}`,
      })),
    })),
  };
}

async function savedPanel(t, localProgram = true) {
  const directory = await mkdtemp(join(tmpdir(), 'prism-api-optional-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const card = fixture(), folder = join(directory, card.race_id);
  await mkdir(folder, { recursive: true });
  await writeFile(join(folder, 'racecard.json'), JSON.stringify(card));
  const result = await runForecastPanel({ rawRacecard: card, directory, localProgram, now: clock() });
  return { ...result, directory, folder, card };
}

function exportPaper(saved, name = 'paper-inputs.json') {
  const path = join(saved.directory, name);
  return { path, process: spawnSync(process.execPath, [exporter,
    '--history', saved.directory, '--race', saved.card.race_id, '--out', path],
  { env: withoutApi, encoding: 'utf8' }) };
}

async function writeForgedFinal(saved, mutate) {
  const value = structuredClone(saved.final);
  mutate(value);
  const { content_sha256: ignored, ...payload } = value;
  const rehashed = { ...payload, content_sha256: sha(payload) };
  // Rehashing intentionally models a malformed producer rather than a broken
  // outer checksum, so the exporter must check program provenance itself.
  await writeFile(join(saved.folder, 'v2.json'), JSON.stringify(rehashed));
  return rehashed;
}

test('runs 19 specialist programs without API, saves five-topic review and exports the genuine execution category', async t => {
  let providerRequests = 0;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => { providerRequests++; throw new Error('network forbidden in API-free test'); };
  t.after(() => { globalThis.fetch = originalFetch; });
  const saved = await savedPanel(t);
  const both = [...saved.initial.records, ...saved.final.records];
  assert.equal(providerRequests, 0);
  assert.equal(saved.initial.records.length, 19);
  assert.equal(saved.final.records.length, 19);
  assert.equal(new Set(both.map(row => row.execution_id)).size, 38);
  assert.equal(new Set(saved.final.records.map(row => row.execution.program_id)).size, 19);
  assert.ok(both.every(row => row.mode === 'independent_specialist_program' &&
    row.independent_execution === true && row.execution.provider === 'local_program' &&
    row.execution.response_id === undefined && row.execution.validation.predictive_performance === 'UNVALIDATED'));
  assert.ok(saved.final.records.every(row => row.tickets.length > 0 || row.skip_reason));
  assert.ok(saved.final.records.every(row => row.diagnoses.length === 3 &&
    row.diagnoses.every(horse => horse.horse_no !== 4 && horse.horse_name === `架空接続馬${horse.horse_no}`)));
  assert.ok(saved.final.records.flatMap(row => row.tickets).length > 0);
  assert.ok(saved.final.records.flatMap(row => row.tickets).every(ticket => ticket.stake_yen === 100));
  assert.equal(saved.roundtable.topics.length, 5);
  assert.equal(saved.roundtable.facilitator_id, 'PRISM-EDITOR-01');
  assert.equal(saved.roundtable.generation.independent_model_utterances, false);
  assert.ok(saved.final.records.every(row => Date.parse(row.execution.started_at) >= Date.parse(saved.roundtable.recorded_at)));
  const bytes = await Promise.all(['v1.json', 'v2.json', 'roundtable-v1.json'].map(name => readFile(join(saved.folder, name))));
  const rerun = await runForecastPanel({ rawRacecard: saved.card, directory: saved.directory,
    localProgram: true, now: () => saved.card.off_at });
  assert.equal(rerun.final.content_sha256, saved.final.content_sha256);
  for (const [index, name] of ['v1.json', 'v2.json', 'roundtable-v1.json'].entries()) {
    assert.deepEqual(await readFile(join(saved.folder, name)), bytes[index]);
  }
  const exported = exportPaper(saved);
  assert.equal(exported.process.status, 0, exported.process.stderr);
  const payload = JSON.parse(await readFile(exported.path, 'utf8'));
  assert.equal(payload.scope, 'RECORDED_LOCAL_SPECIALISTS');
  assert.equal(payload.executions.filter(row => row.independent_ai_verified).length, 0);
  assert.equal(payload.executions.filter(row => row.independent_local_program_verified).length, 19);
  assert.ok(payload.executions.every(row => row.independent_specialist_verified));
  assert.equal(payload.original_forecast_sha256, saved.final.content_sha256);
  const publicationGate = spawnSync('python3', ['-c', `
import json,sys
from prism_pre_day_gate import check_publication
p=json.load(sys.stdin)
card=p['card']; final=p['forecast']
race={'race_id':card['race_id'],'start_at':card['off_at'],'forecast_card':card,
      'runners':[{'name':r['horse_name']} for r in final['runners']]}
records={r['forecaster_id']:{**r,'saved_at':final['saved_at']} for r in final['records']}
print(json.dumps(check_publication(race,{'saved':True},p['roundtable']['topics'],records,'2026-11-14T20:00:00+09:00')))
`], { input: JSON.stringify(payload), encoding: 'utf8', env: { ...withoutApi,
    PYTHONPATH: fileURLToPath(new URL('../../src', import.meta.url)) } });
  assert.equal(publicationGate.status, 0, publicationGate.stderr);
  assert.deepEqual(JSON.parse(publicationGate.stdout).errors, []);
});

test('legacy local-rule forecasts remain provisional instead of becoming independent by having 19 names', async t => {
  const saved = await savedPanel(t, false);
  const exported = exportPaper(saved);
  assert.equal(exported.process.status, 0, exported.process.stderr);
  const payload = JSON.parse(await readFile(exported.path, 'utf8'));
  assert.equal(payload.scope, 'EDITORIAL_PROVISIONAL');
  assert.ok(payload.executions.every(row => !row.independent_ai_verified && !row.independent_specialist_verified));
  assert.ok(saved.final.records.every(row => row.independent_execution === false && row.execution.provider === 'local_rules'));
});

test('rehashed stored forecasts with a fabricated program implementation are rejected before newspaper export', async t => {
  const saved = await savedPanel(t);
  const forged = await writeForgedFinal(saved, value => {
    value.records[0].execution.implementation_sha256 = '0'.repeat(64);
  });
  assert.throws(() => createPreRaceLedger(forged), /local specialist program execution evidence/);
  const exported = exportPaper(saved);
  assert.notEqual(exported.process.status, 0);
  assert.match(exported.process.stderr, /local specialist program evidence|local.*provenance/);
  await assert.rejects(readFile(exported.path), { code: 'ENOENT' });
});

test('a structurally valid descriptor cannot be rebound from the statistics specialist to the editorial forecaster', async t => {
  const saved = await savedPanel(t);
  const forged = await writeForgedFinal(saved, value => {
    const editorial = value.records.find(row => row.forecaster_id === 'HONSHI');
    const statistics = value.records.find(row => row.execution.method === 'statistics');
    editorial.execution = { ...statistics.execution,
      started_at: editorial.execution.started_at, finished_at: editorial.execution.finished_at };
  });
  assert.throws(() => createPreRaceLedger(forged), /local specialist program execution evidence/);
  const exported = exportPaper(saved);
  assert.notEqual(exported.process.status, 0);
  assert.match(exported.process.stderr, /local specialist program evidence|local.*provenance/);
  await assert.rejects(readFile(exported.path), { code: 'ENOENT' });
});

test('a correctly shaped but unrelated input hash is rejected against the actual card before export', async t => {
  const saved = await savedPanel(t);
  await writeForgedFinal(saved, value => { value.records[0].execution.input_sha256 = 'a'.repeat(64); });
  const exported = exportPaper(saved);
  assert.notEqual(exported.process.status, 0);
  assert.match(exported.process.stderr, /local specialist program evidence|local.*provenance/);
  await assert.rejects(readFile(exported.path), { code: 'ENOENT' });
});

test('new pre-off probability captures reach post-race Brier/Log Loss without enriching old forecasts', async t => {
  const saved = await savedPanel(t);
  const withProbabilities = saved.final.records.filter(row => row.win_probabilities !== null);
  assert.ok(withProbabilities.length > 0);
  const winner = saved.final.runners[0].horse_no;
  const result = { schema: 'prism.official_result/v1', race_id: saved.final.race_id,
    official_source: 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=synthetic-probability-integration',
    source_sha256: 'e'.repeat(64), published_at: '2026-11-15T16:00:00+09:00',
    published_at_basis: 'SYNTHETIC_TEST_ONLY',
    finishers: saved.final.runners.map((horse, index) => ({ ...horse, finish: index + 1, status: String(index + 1) })),
    payouts: [{ type: 'WIN', horse_nos: [winner], payout_per_100_yen: 250 }], complete_payout_types: ['WIN'] };
  const settlement = { ...settleForecast({ forecast: saved.final, result, settled_at: '2026-11-15T16:01:00+09:00' }),
    official_result_source_sha256: result.source_sha256 };
  const run = spawnSync('python3', ['-c', `
import json,sys,tempfile,math
from pathlib import Path
from prism_learning.local_feedback import ingest_feedback,read_feedback_context
p=json.load(sys.stdin)
with tempfile.TemporaryDirectory() as tmp:
 db=Path(tmp)/'synthetic.sqlite'
 ingest_feedback(db,p['forecast'],p['result'],p['settlement'],card=p['card'],recorded_at='2026-11-15T16:02:00+09:00')
 context=read_feedback_context(db,as_of='2026-11-16T00:00:00+09:00',current_race_id='SYNTHETIC-NEXT')
 measured=[r for r in context['reviews'] if r['metrics']['brier_score'] is not None]
 assert measured
 winner=p['result']['finishers'][0]['horse_no']
 for r in measured:
  expected=sum((v-(int(n)==winner))**2 for n,v in r['win_probabilities'].items())
  assert abs(r['metrics']['brier_score']-expected)<1e-12
  assert abs(r['metrics']['log_loss']+math.log(max(r['win_probabilities'][str(winner)],1e-15)))<1e-12
  assert r['probability_model']['calibrated'] is False
  assert r['learning_status']=='REVIEW_RECORDED_NOT_AUTOMATICALLY_ADOPTED'
 print(json.dumps({'measured':len(measured),'reviews':len(context['reviews'])}))
`], { input: JSON.stringify({ forecast: saved.final, result, settlement, card: saved.card }),
    encoding: 'utf8', env: { ...withoutApi, PYTHONPATH: fileURLToPath(new URL('../../src', import.meta.url)) } });
  assert.equal(run.status, 0, run.stderr);
  const output = JSON.parse(run.stdout);
  assert.equal(output.measured, withProbabilities.length);
  assert.equal(output.reviews, 19);
});
