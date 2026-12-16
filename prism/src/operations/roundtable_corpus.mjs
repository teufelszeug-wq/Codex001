/** Read-only measurements of supplied saved sources, never training credit. */
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { verifyForecastLedger, verifyForecastRecord } from './forecast_history.mjs';
import { verifyDeclarations } from './forecast_panel.mjs';
import { validateRoundtable } from './roundtable.mjs';
import { loadForecastRoster } from './specialist_forecasts.mjs';

export const CORPUS_MANIFEST_SCHEMA = 'prism.roundtable_corpus_manifest/v1';
const sourceLimit = 512;
const sha = data => createHash('sha256').update(data).digest('hex');
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const nonempty = value => typeof value === 'string' && !!value.trim();
const offsetTime = value => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const own = (value, name) => Object.hasOwn(value, name);
const canonical = value => Array.isArray(value) ? value.map(canonical)
  : object(value) ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])])) : value;

function text(value) {
  // A lone surrogate has no distinct UTF-8 encoding. Do not silently replace
  // it and bind two different strings to the same replacement-character SHA.
  if (typeof value !== 'string' || /[\uD800-\uDFFF]/u.test(value)) throw new Error('valid Unicode turn text required');
  return value;
}
function metric() { return { turns: 0, codepoints: 0, utf8_bytes: 0 }; }
function add(result, value) {
  text(value);
  result.turns += 1;
  result.codepoints += [...value].length;
  result.utf8_bytes += Buffer.byteLength(value, 'utf8');
  return result;
}
function total(values) { return values.reduce((sum, value) => add(sum, value), metric()); }

/** Complete-string equality only: no trimming, normalization or partial reuse. */
export function measureTextReuse(baselineTexts, targetTexts) {
  if (!Array.isArray(baselineTexts) || !Array.isArray(targetTexts)) throw new Error('text arrays required');
  for (const value of baselineTexts) text(value);
  for (const value of targetTexts) text(value);
  const baseline = new Set(baselineTexts), observedTargets = new Set();
  const partitions = { baseline_reuse: metric(), within_target_duplicate: metric(), exact_unmatched: metric() };
  const classifications = targetTexts.map(value => {
    // Every baseline match is baseline reuse, including repeated target turns.
    const kind = baseline.has(value) ? 'baseline_reuse'
      : observedTargets.has(value) ? 'within_target_duplicate' : 'exact_unmatched';
    add(partitions[kind], value); observedTargets.add(value);
    return kind;
  });
  return { raw: total(targetTexts), partitions, classifications };
}

async function jsonSource(path) {
  const bytes = await readFile(path);
  let value;
  try { value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch { throw new Error('invalid UTF-8 JSON source: ' + path); }
  return { value, file: { path, bytes: bytes.length, sha256: sha(bytes) } };
}
function verifyRoster(initial, roster) {
  const people = new Map(roster.forecasters.map(person => [person.id, person.name]));
  const records = initial?.records;
  if (!Array.isArray(records) || records.length !== people.size ||
      new Set(records.map(row => row?.forecaster_id)).size !== people.size ||
      new Set(records.map(row => row?.execution_id)).size !== people.size ||
      records.some(row => !object(row) || people.get(row.forecaster_id) !== row.display_name ||
        !people.has(row.forecaster_id) || !nonempty(row.execution_id))) {
    throw new Error('complete initial roster IDs, display names and unique execution IDs required');
  }
}
function verifyDeclarationShape(initial) {
  // The public declaration validator has a distinct unnumbered contract; do
  // not map it into numbered ledger records or invent frame/horse numbers.
  const runners = initial.runners;
  if (!Array.isArray(runners) || !runners.length ||
      new Set(runners.map(row => row?.horse_id)).size !== runners.length ||
      runners.some(row => !object(row) || !nonempty(row.horse_id) || !nonempty(row.horse_name) ||
        row.horse_no !== null || row.frame_no !== null) ||
      !offsetTime(initial.saved_at) || !offsetTime(initial.off_at) ||
      !(Date.parse(initial.saved_at) < Date.parse(initial.off_at))) {
    throw new Error('invalid declaration initial runner or time contract');
  }
  const horses = new Map(runners.map(row => [row.horse_id, row.horse_name]));
  for (const record of initial.records) {
    if (!Array.isArray(record.diagnoses) || record.diagnoses.length !== horses.size ||
        new Set(record.diagnoses.map(row => row?.horse_id)).size !== horses.size ||
        record.diagnoses.some(row => !object(row) || horses.get(row.horse_id) !== row.horse_name ||
          row.horse_no !== null || !nonempty(row.reason)) ||
        !Array.isArray(record.picks) || record.picks.some(row => !object(row) ||
          horses.get(row.horse_id) !== row.horse_name || row.horse_no !== null) ||
        !Array.isArray(record.tickets) || record.tickets.length || record.stake_yen !== 0 || !nonempty(record.skip_reason)) {
      throw new Error('invalid declaration initial diagnosis or no-bet contract');
    }
  }
}
function specification(value) {
  if (!object(value) || Object.keys(value).some(key => !['history', 'race_id', 'declarations'].includes(key)) ||
      !nonempty(value.history) || typeof value.race_id !== 'string' ||
      !/^\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}$/.test(value.race_id) ||
      (own(value, 'declarations') && typeof value.declarations !== 'boolean')) {
    throw new Error('source requires history, race_id and optional boolean declarations');
  }
  return value;
}
function provenance(turn) {
  if ((own(turn, 'generation_mode') && turn.generation_mode !== 'PROGRAM_ASSEMBLED') ||
      (own(turn, 'character_id') && turn.character_id !== turn.speaker_id)) {
    throw new Error('unsupported or mismatched recorded turn identity/mode');
  }
  const basis = turn.evidence_basis;
  const hasRecordedSet = object(basis) && own(basis, 'source_initial_execution_ids');
  const direct = nonempty(turn.execution_id);
  const classification = direct ? 'DIRECT_INITIAL_EXECUTION_ID'
    : object(basis) && basis.source_scope === 'INITIAL_PANEL_CONTEXT' && hasRecordedSet
      ? 'RECORDED_INITIAL_PANEL_CONTEXT'
      : object(basis) && own(basis, 'initial_execution_id') && basis.initial_execution_id === null
        ? 'LEGACY_EDITORIAL_NULL' : 'LEGACY_UNBOUND';
  return {
    classification,
    // Null here explicitly means absent in the supplied original, never a
    // reconstructed singleton/panel set from an after-final input annotation.
    recorded_execution_id: direct ? turn.execution_id : null,
    execution_id_field_present: own(turn, 'execution_id'),
    recorded_initial_execution_id: object(basis) && own(basis, 'initial_execution_id') ? basis.initial_execution_id : null,
    initial_execution_id_field_present: object(basis) && own(basis, 'initial_execution_id'),
    recorded_source_scope: object(basis) && own(basis, 'source_scope') ? basis.source_scope : null,
    recorded_source_initial_execution_ids: hasRecordedSet ? basis.source_initial_execution_ids : null,
    source_initial_execution_ids_field_present: hasRecordedSet,
    generation_mode: own(turn, 'generation_mode') ? turn.generation_mode : null,
    character_id: own(turn, 'character_id') ? turn.character_id : null,
    character_provenance: own(turn, 'character_provenance') ? turn.character_provenance : null,
  };
}
async function loadPair(spec, baseDirectory, roster) {
  specification(spec);
  const history = resolve(baseDirectory, spec.history), directory = join(history, spec.race_id);
  const declarations = spec.declarations === true;
  const initialFile = join(directory, declarations ? 'declarations-v1.json' : 'v1.json');
  const meetingFile = join(directory, declarations ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json');
  const [initialSource, meetingSource] = await Promise.all([jsonSource(initialFile), jsonSource(meetingFile)]);
  const initial = initialSource.value, meeting = meetingSource.value;
  try {
    if (declarations) verifyDeclarations(initial, spec.race_id);
    else verifyForecastLedger(verifyForecastRecord(initial, spec.race_id, 1));
    verifyRoster(initial, roster);
    if (declarations) verifyDeclarationShape(initial);
  } catch { throw new Error('invalid initial source contract: ' + initialFile); }
  // Existing validators can quote malformed field values. Keep diagnostics
  // useful without echoing arbitrary source prose into an ordinary error.
  try { validateRoundtable(meeting, initial, roster); }
  catch { throw new Error('invalid saved roundtable source contract: ' + meetingFile); }
  const turns = meeting.topics.flatMap(topic => topic.turns.map(turn => {
    text(turn.text);
    return { text: turn.text, metadata: { topic_id: topic.id, turn_id: turn.turn_id,
      speaker_id: turn.speaker_id, ...provenance(turn) } };
  }));
  const identity = sha(JSON.stringify({ initial_content_sha256: initial.content_sha256,
    roundtable: canonical(meeting) }));
  return { identity, race_id: spec.race_id, declarations, turns,
    qa: { forecaster_count: initial.records.length,
      topics: meeting.topics.map(topic => ({ id: topic.id, turn_count: topic.turns.length })),
      character_registry_participants: meeting.character_registry?.participants?.length ?? null,
      character_source_access: meeting.character_registry?.source_access ?? null },
    descriptor: { source_identity_sha256: identity, race_id: spec.race_id, declarations,
      initial_content_sha256: initial.content_sha256,
      initial_saved_at: initial.saved_at, initial_off_at: initial.off_at,
      roundtable_opened_at: meeting.opened_at, roundtable_recorded_at: meeting.recorded_at,
      roundtable_canonical_sha256: sha(JSON.stringify(canonical(meeting))),
      initial_source: initialSource.file, roundtable_source: meetingSource.file,
      initial_validation: declarations ? 'verifyDeclarations + declaration shape + current roster' : 'verifyForecastRecord + verifyForecastLedger + current roster',
      roundtable_validation: 'validateRoundtable',
      generation: meeting.generation ? { method: meeting.generation.method,
        independent_model_utterances: meeting.generation.independent_model_utterances,
        character_provenance_schema: meeting.generation.character_provenance_schema ?? null,
        evidence_provenance_schema: meeting.generation.evidence_provenance_schema ?? null } : null,
      character_registry_schema: meeting.character_registry?.schema ?? null,
      character_settings_version: meeting.character_registry?.schema ? meeting.character_registry.settings_version : null } };
}
/** Normal saved-source validation shared by metadata-only QA and the census. */
export async function loadSavedRoundtableSource(spec, { baseDirectory = process.cwd() } = {}) {
  return loadPair(spec, baseDirectory, await loadForecastRoster());
}

function uniqueSources(sources) {
  const seen = new Set(), unique = [], requested = [];
  for (const source of sources) {
    const duplicate = seen.has(source.identity);
    requested.push({ ...source.descriptor, duplicate_source_copy_excluded: duplicate });
    if (!duplicate) { seen.add(source.identity); unique.push(source); }
  }
  return { unique, requested, duplicate_source_copies: sources.length - unique.length };
}
function provenanceCounts(turns) {
  const result = { DIRECT_INITIAL_EXECUTION_ID: 0, RECORDED_INITIAL_PANEL_CONTEXT: 0,
    LEGACY_EDITORIAL_NULL: 0, LEGACY_UNBOUND: 0 };
  for (const turn of turns) result[turn.metadata.classification] += 1;
  return result;
}

/** Explicit source census; validates every reference before returning any count. */
export async function measureCorpusManifest(manifest, { baseDirectory = process.cwd(), manifestSource = null } = {}) {
  if (!object(manifest) || manifest.schema !== CORPUS_MANIFEST_SCHEMA ||
      Object.keys(manifest).some(key => !['schema', 'baseline', 'targets'].includes(key)) ||
      !Array.isArray(manifest.baseline) || !manifest.baseline.length ||
      !Array.isArray(manifest.targets) || !manifest.targets.length ||
      manifest.baseline.length + manifest.targets.length > sourceLimit) {
    throw new Error('explicit nonempty baseline and targets corpus manifest required (at most512 supplied pairs)');
  }
  if (manifestSource !== null && (!object(manifestSource) ||
      Object.keys(manifestSource).sort().join(',') !== 'bytes,path,sha256' ||
      !nonempty(manifestSource.path) || !Number.isSafeInteger(manifestSource.bytes) || manifestSource.bytes < 0 ||
      typeof manifestSource.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(manifestSource.sha256))) {
    throw new Error('invalid manifest source descriptor');
  }
  const roster = await loadForecastRoster();
  // Read/validate sequentially and keep no external side effects. An invalid
  // later baseline or target aborts instead of silently shrinking the corpus.
  const baselineSources = [], targetSources = [];
  for (const spec of manifest.baseline) baselineSources.push(await loadPair(spec, baseDirectory, roster));
  for (const spec of manifest.targets) targetSources.push(await loadPair(spec, baseDirectory, roster));
  const baseline = uniqueSources(baselineSources), targets = uniqueSources(targetSources);
  const baselineTurns = baseline.unique.flatMap(source => source.turns);
  const targetTurns = targets.unique.flatMap(source => source.turns);
  const measured = measureTextReuse(baselineTurns.map(turn => turn.text), targetTurns.map(turn => turn.text));
  const perTurn = targetTurns.map((turn, index) => ({ ...turn.metadata,
    text_sha256: sha(Buffer.from(turn.text, 'utf8')), codepoints: [...turn.text].length,
    utf8_bytes: Buffer.byteLength(turn.text, 'utf8'), exact_text_class: measured.classifications[index] }));
  let offset = 0;
  const targetSourceRanges = targets.unique.map(source => {
    const row = { source_identity_sha256: source.identity, race_id: source.race_id,
      first_turn_index: offset, turn_count: source.turns.length };
    offset += source.turns.length; return row;
  });
  return {
    schema: 'prism.roundtable_corpus_census/v1', status: 'MEASURED_EXACT_TEXT_ONLY',
    measured_at: new Date().toISOString(),
    scope: 'only explicitly supplied baseline/target source pairs; not a complete history/catalog census',
    manifest_source: manifestSource,
    source_copy_identity: 'verified initial content hash plus sorted-object-key roundtable JSON; array order and text unchanged',
    baseline: { requested_sources: baselineSources.length, distinct_sources: baseline.unique.length,
      duplicate_source_copies: baseline.duplicate_source_copies,
      distinct_source_text: total(baselineTurns.map(turn => turn.text)),
      provenance: provenanceCounts(baselineTurns), sources: baseline.requested },
    targets: { requested_sources: targetSources.length, distinct_sources: targets.unique.length,
      duplicate_source_copies: targets.duplicate_source_copies,
      raw_requested_text: total(targetSources.flatMap(source => source.turns.map(turn => turn.text))),
      distinct_source_text: measured.raw, exact_text_partitions: measured.partitions,
      provenance: provenanceCounts(targetTurns), sources: targets.requested,
      source_turn_ranges: targetSourceRanges, turns: perTurn },
    comparison: 'decoded complete turn strings, no trim/NFKC/partial or semantic matching; characters are Unicode codepoints',
    original_sources_modified: false, conventional_originals_only: true,
    sidecars_or_after_final_candidates_consumed: false,
    baseline_temporal_priority_verified: false,
    baseline_reuse_is_historical_copying_proof: false,
    baseline_temporal_policy: 'descriptive supplied comparison; no target-cutoff or point-in-time training eligibility certification',
    semantic_novelty_verified: false, partial_text_reuse_reviewed: false,
    official_source_authenticity_verified: false, semantic_evidence_entailment_verified: false,
    live_character_sources_rechecked: false,
    training_eligibility_verified: false, training_characters_verified: 0,
    independent_dialogue_verified: false, independent_model_sessions_verified: 0,
    new_meetings: 0, model_training_updates: 0, model_parameters_changed: false,
    model_ingestion_requested: false, adopted_rules: 0,
    daily_gate_evaluated: false, legacy_DailyGate_unchanged: true,
  };
}

export async function measureCorpusFile(path) {
  const absolute = resolve(path), source = await jsonSource(absolute);
  return measureCorpusManifest(source.value, { baseDirectory: resolve(absolute, '..'), manifestSource: source.file });
}
