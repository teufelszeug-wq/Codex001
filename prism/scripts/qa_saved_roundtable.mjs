#!/usr/bin/env node
/** Verify saved initial/meeting contracts; stdout metadata only, no release credit. */
import { parseArgs } from 'node:util';
import { loadSavedRoundtableSource } from '../src/operations/roundtable_corpus.mjs';

async function main() {
  const { values } = parseArgs({ options: {
    history: { type: 'string' }, race: { type: 'string' },
    declarations: { type: 'boolean', default: false },
  } });
  if (typeof values.history !== 'string' || !values.history.trim() ||
      typeof values.race !== 'string' || !values.race.trim()) throw new Error('invalid arguments');
  const source = await loadSavedRoundtableSource({ history: values.history,
    race_id: values.race, declarations: values.declarations });
  const provenance = { DIRECT_INITIAL_EXECUTION_ID: 0, RECORDED_INITIAL_PANEL_CONTEXT: 0,
    LEGACY_EDITORIAL_NULL: 0, LEGACY_UNBOUND: 0 };
  let codepoints = 0, utf8Bytes = 0, characterTurns = 0, recordedSets = 0;
  for (const turn of source.turns) {
    provenance[turn.metadata.classification] += 1;
    codepoints += [...turn.text].length;
    utf8Bytes += Buffer.byteLength(turn.text, 'utf8');
    if (turn.metadata.character_provenance !== null) characterTurns += 1;
    if (turn.metadata.source_initial_execution_ids_field_present) recordedSets += 1;
  }
  const descriptor = source.descriptor;
  const report = {
    schema: 'prism.saved_roundtable_qa/v1', status: 'VERIFIED_SAVED_CONTRACT',
    release_status: 'UNVERIFIED', scope: 'SAVED_INITIAL_AND_ROUNDTABLE_ONLY',
    race_id: source.race_id, declarations: source.declarations,
    inspected_at: new Date().toISOString(), source: descriptor,
    forecaster_count: source.qa.forecaster_count, topics: source.qa.topics,
    turns: source.turns.length, text_codepoints: codepoints, text_utf8_bytes: utf8Bytes,
    provenance, recorded_character_provenance_turns: characterTurns,
    recorded_source_id_set_turns: recordedSets,
    character_provenance_status: characterTurns === source.turns.length ? 'VERIFIED_CACHED_CONTRACT' : 'UNVERIFIED',
    character_registry_participants: characterTurns === source.turns.length ? source.qa.character_registry_participants : null,
    character_source_access: characterTurns === source.turns.length ? source.qa.character_source_access : null,
    live_character_verification: 'UNVERIFIED', official_card_raw_verification: 'UNVERIFIED',
    final_forecast_verification: 'UNVERIFIED', semantic_content_verification: 'UNVERIFIED',
    independent_dialogue_verified: false, training_verified: false,
    new_dialogue_turns: 0, verified_training_codepoints: 0, model_updates: 0,
  };
  process.stdout.write(JSON.stringify(report) + '\n');
}
// Malformed source values may contain private prose. Never forward them.
main().catch(() => { console.error('saved roundtable QA failed: invalid arguments or saved source contract'); process.exitCode = 2; });
