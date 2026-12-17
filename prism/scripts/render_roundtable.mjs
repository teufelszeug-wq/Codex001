#!/usr/bin/env node
import { parseArgs } from 'node:util';
import { formatForecastChanges, formatRoundtable } from '../src/operations/roundtable.mjs';
import { validateArticleOutput, writeRoundtableArticle } from '../src/operations/roundtable_article_storage.mjs';
import { loadSavedPaperHandoff } from '../src/operations/saved_paper_handoff.mjs';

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
  const { initial, roundtable, changes } = await loadSavedPaperHandoff({ history, race, declarations });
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
