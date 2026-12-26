# Saved operational roundtable QA

The legacy `qa_roundtable.py` interface expects `topics[].speeches`, flat
character fields and `completed_at`. Operational saved meetings use
`topics[].turns`, nested cached provenance and `recorded_at`. These contracts
are distinct; converting one into the other would hide missing evidence.

Use the explicit read-only operational mode:

```sh
python prism/scripts/qa_roundtable.py --history HISTORY --race RACE_ID
node prism/scripts/qa_saved_roundtable.mjs --history HISTORY --race RACE_ID
```

Add `--declarations` only for the separate unnumbered declarations originals.
The operational mode accepts no `--out` and cannot mix legacy card, character
or discussion arguments. The old legacy invocation and output behavior remain.

Both operational entry points use the census's shared saved-source loader:
normal initial ledger/declaration validation, the complete configured roster
and unique initial execution IDs, then the existing roundtable validator.
They read conventional initial and meeting originals, preserve historical
missing provenance, and never read later annotations, candidates or final
forecasts. No speech text is exported. Metadata binds paths, bytes, SHA256,
original saved/meeting times and the inspection time separately.
The Python entry point requires Node (`NODE` or `node`); the direct Node
command does not depend on Python or the operations configuration.

Success is `VERIFIED_SAVED_CONTRACT`, with `release_status: UNVERIFIED`.
Exit0 confirms this saved contract only. Cached provenance is reported as
verified only when its existing extension passed the canonical-cache checks.
Historical absent extensions and missing source-ID sets are not reconstructed.
The Python bridge verifies the child metadata and selected-source bytes before
accepting success. Invalid source/arguments/child results fail with exit2 and
a generic error without echoing private speech text.

This does not recheck official card/raw sources, live Notion settings, video,
semantic evidence, final comparisons, publication, training eligibility or
model execution. It gives no new dialogue or training credit and does not wire
the corpus measurement into DailyGate, a 100k gate or a sampler. The legacy
release gate remains separate; its `--out` now uses the
[immutable report storage guard](LEGACY_QA_REPORT_STORAGE.md).
Coordinate operational reads with
the existing race-day lock; neither command creates a lock or source directory.
