#!/usr/bin/env node
/** Read-only exact-turn measurements; never exports prose or training credit. */
import { parseArgs } from 'node:util';
import { measureCorpusFile } from '../src/operations/roundtable_corpus.mjs';

async function main() {
  const { values } = parseArgs({ options: { manifest: { type: 'string' } } });
  if (typeof values.manifest !== 'string' || !values.manifest.trim()) {
    throw new Error('usage: measure_roundtable_corpus.mjs --manifest FILE');
  }
  const report = await measureCorpusFile(values.manifest);
  process.stdout.write(JSON.stringify(report) + '\n');
}
main().catch(error => { console.error(error.message); process.exitCode = 2; });
