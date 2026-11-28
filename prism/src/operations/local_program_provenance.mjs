import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { getLocalProgram, localProgramInput, verifyLocalProgramExecution } from './local_specialist_programs.mjs';

const roster = JSON.parse(readFileSync(new URL('../../data/operations/forecast_roster.json', import.meta.url), 'utf8')).forecasters;
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

// The immutable program descriptor is only one part of provenance. Bind it to
// the actual named specialist and, when inputs are available, recompute the
// projected input hash rather than accepting any 64-character string.
export function verifyLocalSpecialistRecord(record, { agent, card, evidence = [] } = {}) {
  try {
    agent ??= roster.find(row => row.id === record?.forecaster_id);
    if (!agent || agent.id !== record?.forecaster_id || agent.name !== record?.display_name ||
        agent.method !== record?.execution?.method || !verifyLocalProgramExecution(record)) return false;
    const run = record.execution, descriptor = getLocalProgram(agent.method);
    if (JSON.stringify(run.input_fields) !== JSON.stringify(descriptor.input_fields)) return false;
    if (card) {
      const input = localProgramInput(agent.method, card, evidence);
      const expected = digest({ program_id: descriptor.program_id, program_version: descriptor.program_version,
        phase: run.phase, input });
      const sources = [...new Set([card.official_url, ...evidence.filter(row => row.method === agent.method).map(row => row.source_url)])];
      if (run.input_sha256 !== expected || JSON.stringify(run.input_sources) !== JSON.stringify(sources)) return false;
    }
    return true;
  } catch {
    return false;
  }
}
