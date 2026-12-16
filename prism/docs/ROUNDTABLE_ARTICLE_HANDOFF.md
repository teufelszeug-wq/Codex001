# Saved roundtable article handoff

`render_roundtable.mjs` formats an existing Markdown article from saved originals.
It does not generate a new meeting, execute a model, or render newspaper pages.

For numbered forecasts, both v1 and v2 must pass the normal ledger contract and
match the configured forecaster roster by ID and display name. Each panel must
have complete coverage and nonempty, unique execution IDs. The v1→v2 previous
hash, saved meeting digest and timestamps must agree; the final must follow the
initial, and the meeting may be recorded at the same time as the final.

Before any output, the saved `post_roundtable` comparison must exactly match
`compareFinalForecasts(initial, final.records)` in persisted JSON semantics.
The verifier normalizes omitted `undefined` fields and ignores object key order;
it preserves array order and all recorded values. A missing, stale or inconsistent
comparison is an ordinary error. It is never repaired from a later candidate.
The separate declarations preview keeps its existing validation and does not
require a numbered v2 final.

Choose exactly one output mode:

```sh
node prism/scripts/render_roundtable.mjs --history DIR --race RACE_ID --stdout-article
node prism/scripts/render_roundtable.mjs --history DIR --race RACE_ID --out ARTICLE.md
```

`--stdout-article` returns the same UTF-8 Markdown without creating a file,
probing disk space, or invoking Python/configuration. It supports read-only
verification while publication admission is deferred. `--out` retains its
exclusive `wx` write and silent success; its direct Markdown storage admission
remains unfinished. The separate guarded newspaper-input JSON route does not
make this Markdown, HTML or every upstream adapter guarded.

Formatting or checking saved articles does not produce a new conversation,
training sample, prediction ID, paper, image-view receipt or signature. A v2
article remains a v1/meeting/v2 handoff; it does not silently adopt a later UPDATE
or a post-final editorial candidate. Actual newspaper publication still requires
complete page QA, real display of every PNG, and a saved signature at real time.
