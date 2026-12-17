/** Saved roundtable-to-final contract only; no publication or training credit. */
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { verifyForecastLedger, verifyForecastRecord } from './forecast_history.mjs';
import { verifyDeclarations } from './forecast_panel.mjs';
import { compareFinalForecasts, validateRoundtable } from './roundtable.mjs';
import { loadForecastRoster } from './specialist_forecasts.mjs';

const sha = value => createHash('sha256').update(value).digest('hex');
async function source(path) {
  const bytes = await readFile(path);
  const value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  return { value, descriptor: { path, bytes: bytes.length, sha256: sha(bytes) } };
}
function verifyRoster(record, roster) {
  const people = new Map(roster.forecasters.map(person => [person.id, person.name]));
  if (!Array.isArray(record.records) || record.records.length !== people.size ||
      new Set(record.records.map(row => row.forecaster_id)).size !== people.size ||
      new Set(record.records.map(row => row.execution_id)).size !== people.size ||
      record.records.some(row => !people.has(row.forecaster_id) || people.get(row.forecaster_id) !== row.display_name ||
        typeof row.execution_id !== 'string' || !row.execution_id.trim())) {
    throw new Error('roundtable article requires complete roster IDs and display names');
  }
  return record;
}
function numbered(record, race, version, roster) {
  verifyForecastRecord(record, race, version);
  verifyForecastLedger(record);
  return verifyRoster(record, roster);
}

/** Read each original once; descriptors bind the very bytes parsed/validated. */
export async function loadSavedPaperHandoff({ history, race, declarations = false }) {
  if (typeof history !== 'string' || !history.trim() || typeof race !== 'string' ||
      !/^\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}$/.test(race) || typeof declarations !== 'boolean') {
    throw new Error('invalid saved handoff identity');
  }
  const roster = await loadForecastRoster(), directory = join(resolve(history), race);
  const [initialSource, meetingSource, finalSource] = await Promise.all([
    source(join(directory, declarations ? 'declarations-v1.json' : 'v1.json')),
    source(join(directory, declarations ? 'declarations-roundtable-v1.json' : 'roundtable-v1.json')),
    declarations ? null : source(join(directory, 'v2.json')),
  ]);
  const initial = declarations ? verifyRoster(verifyDeclarations(initialSource.value, race), roster)
    : numbered(initialSource.value, race, 1, roster);
  if (!declarations && initial.metadata?.phase !== 'PRELIMINARY') {
    throw new Error('initial forecast is not the saved preliminary phase');
  }
  const roundtable = validateRoundtable(meetingSource.value, initial, roster);
  const meetingHash = sha(JSON.stringify(roundtable));
  let final = null, changes;
  if (!declarations) {
    final = numbered(finalSource.value, race, 2, roster);
    if (final.metadata?.phase !== 'FINAL' || final.previous_sha256 !== initial.content_sha256 ||
        !/^[a-f0-9]{64}$/.test(initial.metadata?.input_sha256 ?? '') ||
        !/^[a-f0-9]{64}$/.test(final.metadata?.input_sha256 ?? '') ||
        final.metadata?.input_sha256 !== initial.metadata?.input_sha256 ||
        final.metadata?.roundtable_sha256 !== meetingHash ||
        !(Date.parse(initial.saved_at) < Date.parse(final.saved_at)) ||
        !(Date.parse(roundtable.recorded_at) <= Date.parse(final.saved_at))) {
      throw new Error('final forecast does not match the saved roundtable');
    }
    // JSON persistence omits undefined optional fields. Compare semantics;
    // recomputation verifies a saved comparison and never repairs an original.
    const expected = JSON.parse(JSON.stringify(compareFinalForecasts(initial, final.records)));
    changes = final.metadata.post_roundtable;
    if (!isDeepStrictEqual(changes, expected)) {
      throw new Error('saved final comparison does not match the initial and final forecasts');
    }
  }
  return { race, declarations, initial, roundtable, final, changes,
    source: {
      initial_source: initialSource.descriptor, roundtable_source: meetingSource.descriptor,
      final_source: finalSource?.descriptor ?? null,
      initial_content_sha256: initial.content_sha256, final_content_sha256: final?.content_sha256 ?? null,
      roundtable_sha256: meetingHash,
      initial_saved_at: initial.saved_at, initial_off_at: initial.off_at,
      roundtable_opened_at: roundtable.opened_at, roundtable_recorded_at: roundtable.recorded_at,
      final_saved_at: final?.saved_at ?? null,
      initial_version: declarations ? 1 : initial.version, initial_phase: declarations ? 'DECLARATIONS' : initial.metadata.phase,
      final_version: final?.version ?? null, final_phase: final?.metadata.phase ?? null,
      initial_validation: declarations ? 'verifyDeclarations + current roster' : 'verifyForecastRecord + verifyForecastLedger + current roster',
      roundtable_validation: 'validateRoundtable',
      final_validation: declarations ? null : 'verifyForecastRecord + verifyForecastLedger + current roster + FINAL phase + initial/meeting binding',
      comparison_validation: declarations ? null : 'compareFinalForecasts JSON semantics equality',
    } };
}

/** Deliberately exclude all prose, diagnoses, picks, tickets and probabilities. */
export function savedPaperHandoffMetadata(handoff) {
  const { race, declarations, initial, roundtable, changes, source } = handoff;
  return {
    schema: 'prism.saved_paper_handoff/v1', status: 'VERIFIED_SAVED_HANDOFF_CONTRACT',
    release_status: 'UNVERIFIED', scope: declarations ? 'SAVED_DECLARATIONS_PREVIEW_ONLY' : 'SAVED_INITIAL_MEETING_FINAL_ONLY',
    layout_status: declarations ? 'DECLARATIONS_PREVIEW_ONLY' : 'VERIFIED_SAVED_FINAL',
    race_id: race, declarations, inspected_at: new Date().toISOString(), source,
    forecaster_count: initial.records.length,
    topics: roundtable.topics.map(topic => ({ id: topic.id, turn_count: topic.turns.length })),
    turns: roundtable.topics.reduce((sum, topic) => sum + topic.turns.length, 0),
    comparison_rows: changes?.length ?? 0,
    live_character_verification: 'UNVERIFIED', official_card_raw_verification: 'UNVERIFIED',
    semantic_content_verification: 'UNVERIFIED', independent_dialogue_verified: false, training_verified: false,
    new_dialogue_turns: 0, verified_training_codepoints: 0, model_updates: 0, papers_generated: 0,
  };
}
