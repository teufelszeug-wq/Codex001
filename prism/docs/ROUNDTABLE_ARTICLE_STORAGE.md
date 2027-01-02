# Direct roundtable Markdown storage

The direct `render_roundtable.mjs --out` path now checks exact UTF-8 bytes
through shared operations storage policy and the immutable serialized-byte
writer. The existing initial/meeting/final validators and saved final-comparison
checks run before article bytes are submitted to the writer.

```sh
node prism/scripts/render_roundtable.mjs --history HISTORY --race RACE_ID --out NEW_ARTICLE.md [--config OPERATIONS.json]
node prism/scripts/render_roundtable.mjs --history HISTORY --race RACE_ID --stdout-article
```

Known existing/dangling outputs and bad parents are rejected before originals,
Python or configuration are loaded. No parent directory is created. A valid new
output uses one UTF-8 Buffer, a stdlib Python bridge (`PYTHON` or `python3` with
bytecode disabled), and `--config > PRISM_OPERATIONS_CONFIG > standard config`.
The complete temporary is rounded to4096 bytes and budgets8192 metadata bytes
plus the common reserve. There is no old-target credit. Unique exclusive temp
and link creation retain ENOSPC partials and any linked target.

The Node caller verifies the receipt schema/identity, bytes/SHA, exact decimal
BigInt budget/arithmetic, actual destination volume, timing and ENOSPC flags.
Success also requires a regular output file with the submitted bytes. Existing
successful `--out` stays silent/exit0; ordinary errors stay stderr/exit1. A typed
capacity receipt uses `INCOMPLETE`, `text_saved: false`, `paper_deferred` and
exit1, including when ENOSPC may have left a partial or linked target.

The bridge validates nonempty strict UTF-8 and syntactic race identity; it does
not certify meeting provenance from Markdown text. The Node CLI owns normal
source validation. This is an article export, not a paper publication or view.
`--stdout-article` bypasses Python, config loading, capacity probes and writes;
an explicit `--config` in stdout mode is ignored, as in the JSON stdout path.

JSON callers retain their public API, stage, flags and explicitly mutable
state behavior. Markdown has its own `roundtable_markdown_write` stage and
`text_saved` flag. Node HTML/collectors/models/restore/fallback/all other adapters
are not certified by this change. No paper, dialogue, training or adoption is
created by replaying a saved article.
