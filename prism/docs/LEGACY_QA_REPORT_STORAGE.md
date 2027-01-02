# Legacy QA report storage

`qa_roundtable.py` now admits a legacy `--out` report through the shared
operations storage policy and immutable JSON writer. Its QA verdict remains
separate from whether the report was saved.

```sh
python prism/scripts/qa_roundtable.py --racecard CARD.json --roundtable MEETING.json --characters PEOPLE.json --out NEW_REPORT.json [--config OPERATIONS.json]
```

Existing outputs, dangling links, empty paths and missing/invalid parents are
rejected before inputs, policy loading or capacity probing. No directory is
created. A new report serializes once to exact UTF-8 bytes. The shared writer
budgets its full temporary rounded to4096 bytes,8192 metadata bytes and the
common reserve; retained targets receive no space credit. Unique exclusive
temporaries, exclusive links and retained ENOSPC partials use the existing
writer. Bytecode writing is disabled before loading local helper modules.

Configuration follows explicit `--config`, then `PRISM_OPERATIONS_CONFIG`,
then the standard runtime configuration, with the existing standalone defaults
when no optional standard configuration exists. `--config` requires legacy
`--out`; it cannot be mixed with the saved operational read-only mode.

After a verified save, file and stdout retain the legacy report's exact bytes,
and PASS/FAIL exit0/2 remains. A capacity refusal returns a separate
`prism.roundtable_qa_write/v1` receipt with `status: INCOMPLETE`, the original
`audit_status`, `report_saved: false`, payload bytes/SHA and the shared decision.
Capacity with PASS exits1; capacity with FAIL exits2. Ordinary output/config
errors exit2 without a PASS report. ENOSPC may leave a linked target or partial
temporary; the receipt retains those flags and does not claim successful save.

Legacy stdout-only QA and current `--history/--race` QA do not load the storage
policy or probe/write output. The current mode still rejects `--out` and returns
only saved-contract metadata, with release/training claims unverified. This
change creates no prediction, dialogue or learning. Direct Markdown has its
[separate guard](ROUNDTABLE_ARTICLE_STORAGE.md); Node HTML, collectors, models,
restore, fallback and every remaining adapter are not certified by either route.
