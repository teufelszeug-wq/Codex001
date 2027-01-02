#!/usr/bin/env node
/** Read-only saved handoff inspection; stdout metadata only. */
import { parseArgs } from 'node:util';
import { loadSavedPaperHandoff, savedPaperHandoffMetadata } from '../src/operations/saved_paper_handoff.mjs';

async function main() {
  const { values } = parseArgs({ options: {
    history: { type: 'string' }, race: { type: 'string' }, declarations: { type: 'boolean', default: false },
  } });
  const handoff = await loadSavedPaperHandoff(values);
  process.stdout.write(JSON.stringify(savedPaperHandoffMetadata(handoff)) + '\n');
}
// Ordinary errors must not quote arbitrary private text from saved sources.
main().catch(() => { console.error('saved paper handoff QA failed: invalid arguments or saved source contract'); process.exitCode = 2; });
