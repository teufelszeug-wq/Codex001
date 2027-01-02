# Exact-turn roundtable corpus measurement

`measure_roundtable_corpus.mjs` measures explicitly supplied saved sources. It
does not generate dialogue, export speech text, train a model, adopt rules or
evaluate the daily 100k target.

```sh
node prism/scripts/measure_roundtable_corpus.mjs --manifest MANIFEST.json
```

The UTF-8 manifest uses `prism.roundtable_corpus_manifest/v1` with nonempty
`baseline` and `targets` arrays. Each entry supplies `history`, `race_id` and an
optional boolean `declarations`. Relative history paths resolve beside the
manifest. At most512 pairs are accepted; missing references fail with stderr
and exit2 instead of producing a census with an empty reference set. There is
no `--out`, network, Python, disk-admission, DB or model-writing path.

Numbered pairs read conventional `v1.json` and `roundtable-v1.json`. Declaration
pairs use their separate declarations originals and no-bet contract. Every pair
must pass its normal initial and roundtable validators plus the configured
19-person roster/unique execution IDs before any counts are returned. The
report binds actual source paths, byte sizes and SHA256, original saved/meeting
times, and the cached settings provenance. Validation of saved bindings is not
a live Notion, official raw-card or semantic evidence recheck.

Within each side, identical source copies count once. Identity uses the verified
initial content hash plus sorted-object-key meeting JSON, preserving array and
text order. Valid pretty-printed copies and reordered meeting object keys can
deduplicate; this does not bypass the initial ledger's own order-sensitive seal.
Requested target volume remains separate from the distinct-source corpus.

For that target corpus, complete decoded turn strings are partitioned in order:

1. Any exact baseline match is reference reuse, including repeated occurrences.
2. Other strings already seen in the target corpus are within-target duplicates.
3. The first remaining occurrence is exact unmatched text.

Turn count, Unicode codepoints and derived UTF-8 text bytes partition exactly.
Actual JSON file bytes are a separate measurement. No whitespace, NFKC, partial
overlap or semantic normalization is applied. Unmatched text does not establish
semantic novelty, historical copying, pre-cutoff training eligibility or training
volume. The baseline is a supplied comparison set; its cross-race temporal
priority is not certified.

Per-turn output contains text hashes and recorded identity/provenance metadata,
without the speech text. Direct IDs, recorded v2 `INITIAL_PANEL_CONTEXT` sets,
legacy editorial nulls and unbound legacy turns remain separate. Missing fields
stay missing/null with explicit presence flags. Later input-set annotations and
post-final candidates are not read or adopted.

The status is `MEASURED_EXACT_TEXT_ONLY`. Verified training characters,
independent dialogue sessions, model updates and rule adoption remain0. The
legacy M-DISC `DailyGate` and old `qa_roundtable.py` adapter are unchanged;
this measurement is not wired into their gates or a model sampler. Operational
callers should coordinate reads with the existing shared race-day lock. No lock
or source directories are created by this command.
