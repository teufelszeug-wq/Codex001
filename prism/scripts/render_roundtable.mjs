#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { isDeepStrictEqual, parseArgs } from 'node:util';
import { verifyForecastLedger, verifyForecastRecord } from '../src/operations/forecast_history.mjs';
import { verifyDeclarations } from '../src/operations/forecast_panel.mjs';
import { loadDeclarations, loadForecast, loadRoundtable } from '../src/operations/forecast_store.mjs';
import { compareFinalForecasts, formatForecastChanges, formatRoundtable, validateRoundtable } from '../src/operations/roundtable.mjs';
import { loadForecastRoster } from '../src/operations/specialist_forecasts.mjs';
import { validateArticleOutput, writeRoundtableArticle } from '../src/operations/roundtable_article_storage.mjs';

function verifyNumberedForecast(record, roster) {
  verifyForecastLedger(record);
  const people = new Map(roster.forecasters.map(person => [person.id, person.name]));
  if (record.records.length !== people.size ||
      new Set(record.records.map(row => row.forecaster_id)).size !== people.size ||
      new Set(record.records.map(row => row.execution_id)).size !== people.size ||
      record.records.some(row => !people.has(row.forecaster_id) || people.get(row.forecaster_id) !== row.display_name ||
        typeof row.execution_id !== 'string' || !row.execution_id.trim())) {
    throw new Error('roundtable article requires complete roster IDs and display names');
  }
  return record;
}

async function main() {
  const { values } = parseArgs({ options: {
    history: { type: 'string' }, race: { type: 'string' }, out: { type: 'string' }, config: { type: 'string' },
    declarations: { type: 'boolean', default: false },
    'stdout-article': { type: 'boolean', default: false },
  } });
  const { history, race, out, declarations } = values;
  const hasOutput = out !== undefined;
  if (!history || !race || hasOutput === values['stdout-article'] || (hasOutput && !out)) {
    throw new Error('usage: node prism/scripts/render_roundtable.mjs --history DIRECTORY --race RACE_ID (--out ARTICLE.md | --stdout-article) [--declarations]');
  }
  if (hasOutput) await validateArticleOutput(out);
  const roster = await loadForecastRoster();
  const initial = declarations ? verifyDeclarations(await loadDeclarations(history, race), race)
    : verifyNumberedForecast(verifyForecastRecord(await loadForecast(history, race), race, 1), roster);
  const roundtable = validateRoundtable(await loadRoundtable(history, race, { declarations }),
    initial, roster);
  let changes;
  if (!declarations) {
    const final = verifyNumberedForecast(verifyForecastRecord(await loadForecast(history, race, 2), race, 2), roster);
    const digest = createHash('sha256').update(JSON.stringify(roundtable)).digest('hex');
    if (final.previous_sha256 !== initial.content_sha256 || final.metadata?.roundtable_sha256 !== digest ||
        !(Date.parse(initial.saved_at) < Date.parse(final.saved_at)) ||
        !(Date.parse(roundtable.recorded_at) <= Date.parse(final.saved_at))) {
      throw new Error('final forecast does not match the saved roundtable');
    }
    // Compare JSON semantics: persisted JSON omits undefined optional fields.
    // Recompute only to verify; never repair an original or publish a later
    // candidate as the final judgment saved after this meeting.
    const expected = JSON.parse(JSON.stringify(compareFinalForecasts(initial, final.records)));
    changes = final.metadata.post_roundtable;
    if (!isDeepStrictEqual(changes, expected)) {
      throw new Error('saved final comparison does not match the initial and final forecasts');
    }
  }
  let article = formatRoundtable(roundtable, initial.race_name);
  if (changes !== undefined) article += '\n' + formatForecastChanges(changes);
  if (values['stdout-article']) {
    process.stdout.write(article);
    return;
  }
  const deferred = await writeRoundtableArticle(out, Buffer.from(article, 'utf8'), race, values.config);
  if (deferred !== null) {
    process.stdout.write(deferred);
    process.exitCode = 1;
  }
}
main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
