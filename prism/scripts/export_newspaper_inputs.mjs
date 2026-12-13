#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { isDeepStrictEqual, parseArgs } from 'node:util';
import { verifyForecastRecord } from '../src/operations/forecast_history.mjs';
import { verifyDeclarations, verifyRacecard } from '../src/operations/forecast_panel.mjs';
import { loadForecastRoster } from '../src/operations/specialist_forecasts.mjs';
import { validateRoundtable } from '../src/operations/roundtable.mjs';
import { verifyLocalSpecialistRecord } from '../src/operations/local_program_provenance.mjs';
import { verifyLocalWinProbabilities } from '../src/operations/local_win_probabilities.mjs';
import { validateVideoObservationInputs } from '../src/operations/video_observation_inputs.mjs';

const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const read = path => readFile(path, 'utf8').then(JSON.parse);

async function main() {
  const { values: options } = parseArgs({ options: {
    history: { type: 'string' }, race: { type: 'string' }, out: { type: 'string' },
    'stdout-payload': { type: 'boolean', default: false },
  } });
  const hasOutput = options.out !== undefined;
  if (!options.history || !/^\d{8}-(JRA|NAR)-[A-Z]+-\d{2}$/.test(options.race ?? '') ||
      hasOutput === options['stdout-payload'] || (hasOutput && !options.out)) {
    throw new Error('usage: export_newspaper_inputs.mjs --history DIR --race RACE_ID (--out FILE | --stdout-payload)');
  }
  const directory = join(options.history, options.race);
  const files = await readdir(directory);
  const roster = await loadForecastRoster();
  const early = !files.includes('racecard.json');
  let cardPath = join(directory, early ? 'declarations-racecard.json' : 'racecard.json');
  let card = await read(cardPath);
  let initial, forecast;
  const versions = files.filter(name => /^v\d+\.json$/.test(name))
    .map(name => Number(name.slice(1, -5))).sort((a, b) => a - b);
  if (early) {
    initial = forecast = verifyDeclarations(await read(join(directory, 'declarations-v1.json')), options.race);
  } else {
    if (!versions.length || versions[0] !== 1 || versions.some((v, i) => v !== i + 1)) throw new Error('paper forecast version chain missing');
    let previous;
    for (const version of versions) {
      const value = verifyForecastRecord(await read(join(directory, `v${version}.json`)), options.race, version);
      if (previous && (value.previous_sha256 !== previous.content_sha256 || Date.parse(value.saved_at) <= Date.parse(previous.saved_at))) {
        throw new Error('paper forecast revision chain mismatch');
      }
      if (version === 1) initial = value;
      previous = value;
    }
    forecast = previous;
  }
  // Match the saved edition's capture even when repeated observations have
  // identical HTML. Keep interrupted observations; never take a first match
  // when different normalized originals claim the same source and time.
  if (forecast.metadata?.source_sha256) {
    const metadata = forecast.metadata;
    const namespace = new RegExp(`^racecard-v${forecast.version}-source-[a-f0-9]{64}-[a-f0-9]{16}\\.json$`);
    const candidates = [...new Set([
      `racecard-v${forecast.version}.json`, `v${forecast.version}-racecard.json`,
      ...files.filter(name => namespace.test(name)).sort(),
      early ? 'declarations-racecard.json' : 'racecard.json',
    ])].filter(name => files.includes(name));
    const matched = [];
    for (const name of candidates) {
      const candidate = await read(join(directory, name));
      if (candidate.race_id === forecast.race_id && candidate.source_sha256 === metadata.source_sha256 &&
          (!metadata.captured_at || candidate.captured_at === metadata.captured_at)) {
        matched.push({ card: candidate, path: join(directory, name) });
      }
    }
    if (!matched.length) throw new Error('paper latest forecast racecard original missing');
    if (matched.some(candidate => !isDeepStrictEqual(candidate.card, matched[0].card))) {
      throw new Error('paper latest forecast racecard source is ambiguous');
    }
    card = matched[0].card;
    cardPath = matched[0].path;
  }
  if (card.race_id !== options.race) throw new Error('paper latest racecard identity mismatch');
  const normalized = verifyRacecard(card);
  const video = normalized.video_observations ?? [];
  validateVideoObservationInputs(video, normalized, forecast.saved_at);
  if (JSON.stringify(video) !== JSON.stringify(forecast.metadata?.unscored_video_observations ?? [])) {
    throw new Error('paper unscored observations differ from the saved forecast inputs');
  }
  if (!Number.isFinite(Date.parse(forecast.saved_at)) || Date.parse(forecast.saved_at) >= Date.parse(card.off_at)) throw new Error('paper forecast was not saved before off');
  const roundtable = validateRoundtable(await read(join(directory,
    early ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json')), initial, roster);
  if (forecast.metadata?.roundtable_sha256 && forecast.metadata.roundtable_sha256 !== digest(roundtable)) {
    throw new Error('paper final forecast and roundtable mismatch');
  }
  const runners = normalized.active_runners;
  const identity = row => early ? row.horse_id : row.horse_no;
  const expectedHorses = new Map(runners.map(row => [identity(row), row.horse_name]));
  const expectedAgents = new Map(roster.forecasters.map(row => [row.id, row]));
  const records = forecast.records;
  if (records.length !== expectedAgents.size || new Set(records.map(row => row.forecaster_id)).size !== records.length) throw new Error('paper forecaster coverage mismatch');
  const executions = [];
  const executionIds = new Set();
  const responseIds = new Set();
  for (const record of records) {
    const agent = expectedAgents.get(record.forecaster_id);
    if (!agent || agent.name !== record.display_name || !record.execution_id || executionIds.has(record.execution_id) ||
        record.diagnoses.length !== runners.length || new Set(record.diagnoses.map(identity)).size !== runners.length ||
        !record.diagnoses.every(row => expectedHorses.get(identity(row)) === row.horse_name && typeof row.reason === 'string' && row.reason.trim()) ||
        !record.picks.every(row => expectedHorses.get(identity(row)) === row.horse_name) ||
        (!record.picks.length && !record.skip_reason) || !Array.isArray(record.tickets) ||
        record.tickets.some(ticket => ticket.stake_yen !== 100)) throw new Error(`paper original incomplete: ${record.forecaster_id}`);
    const api = record.execution?.provider === 'openai' && typeof record.execution.response_id === 'string' && !!record.execution.response_id.trim();
    const localProgram = record.execution?.provider === 'local_program' && verifyLocalSpecialistRecord(record, {
      agent, card: normalized, evidence: forecast.metadata?.supplemental_evidence ?? [],
    });
    if (record.execution?.provider === 'local_program' && !localProgram) throw new Error('paper local specialist program evidence missing or mismatched');
    if (Object.hasOwn(record, 'probability_model') && !verifyLocalWinProbabilities(record, {
      raceId: forecast.race_id, offAt: forecast.off_at, runners: forecast.runners,
      card: normalized, evidence: forecast.metadata?.supplemental_evidence ?? [],
    })) throw new Error('paper local win probability provenance mismatch');
    executionIds.add(record.execution_id);
    if (record.execution?.provider === 'openai' && (!api || responseIds.has(record.execution.response_id))) throw new Error('paper API execution proof missing or duplicated');
    if (api) responseIds.add(record.execution.response_id);
    executions.push({ forecaster_id: agent.id, name: agent.name, execution_id: record.execution_id,
      provider: record.execution?.provider ?? 'unknown', response_id: record.execution?.response_id ?? null,
      independent_ai_verified: api,
      independent_local_program_verified: localProgram,
      independent_specialist_verified: api || localProgram,
      program_id: record.execution?.program_id ?? null,
      program_version: record.execution?.program_version ?? null,
      validation: record.execution?.validation ?? null,
      label: api ? '外部APIによる個別実行' : localProgram ? '固有専門プログラム実行・予測精度未検証' : record.execution?.provider === 'local_rules'
        ? '独立AI未実行・担当別ルール計算' : '独立AI実行未確認',
      prediction_present: record.picks.length > 0, pass_reason: record.skip_reason ?? null });
  }
  const payload = { schema: 'prism.newspaper_inputs/v1', race_id: options.race,
    exported_at: new Date().toISOString(), card, forecast, roundtable, executions,
    scope: early ? 'DECLARATIONS_PREVIEW' : executions.every(row => row.independent_ai_verified) ? 'RECORDED_API_FORECASTS'
      : executions.every(row => row.independent_local_program_verified) ? 'RECORDED_LOCAL_SPECIALISTS'
        : executions.every(row => row.independent_specialist_verified) ? 'RECORDED_MIXED_SPECIALISTS' : 'EDITORIAL_PROVISIONAL',
    original_forecast_sha256: forecast.content_sha256,
    source_paths: { card: cardPath,
      forecast: join(directory, early ? 'declarations-v1.json' : `v${forecast.version}.json`),
      roundtable: join(directory, early ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json') } };
  const encoded = JSON.stringify(payload) + '\n';
  if (options['stdout-payload']) {
    // The publisher admits these exact UTF-8 bytes before a private file write.
    // Emit only the validated payload; no output directory or file is created.
    process.stdout.write(encoded);
    return;
  }
  await writeFile(options.out, encoded, { flag: 'wx' });
  console.log(JSON.stringify({ race_id: options.race, runners: runners.length, records: records.length,
    independent_api: executions.filter(row => row.independent_ai_verified).length,
    independent_local_programs: executions.filter(row => row.independent_local_program_verified).length, topics: roundtable.topics.length }));
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
