import { readFileSync } from 'node:fs';
import { verifyRacecard } from '../src/operations/forecast_panel.mjs';
import { verifyLocalSpecialistRecord } from '../src/operations/local_program_provenance.mjs';

// Keep the CLI outside the provenance module: importing the forecast panel
// from that module's own top-level await would create a circular import wait.
const input = JSON.parse(readFileSync(0, 'utf8'));
const card = input.rawRacecard ? verifyRacecard(input.rawRacecard) : null;
console.log(JSON.stringify(input.records.map(record => !!card && verifyLocalSpecialistRecord(record, {
  card, evidence: input.evidence ?? [],
}))));
