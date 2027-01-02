# Feedback database admission

`ingest_feedback()` validates the supplied forecast, result, settlement, card,
fixed100yen tickets and recorded probability provenance before preparing an
append-only feedback insert. It never fills missing saved probabilities.

An exact existing feedback identity is checked with a read-only SQLite
connection. Matching input returns `created=false` without a capacity probe,
writable connection or schema initialization. A changed input hash remains an
immutability error. A valid unrelated database with no `lf_feedback` table is
preserved until a new insert is admitted; other database errors propagate.

For a new identity, actual UTF-8 SQL string values are serialized once and
reused for insertion. The estimate is:

```
required free = configured reserve
              + round_up(2 * serialized SQL string bytes, 4096)
              + 1,000,000 bytes of working/journal allowance
```

This is an estimate, not exact SQLite growth, a reservation or a write-success
guarantee. The standalone API defaults to a20,000,000-byte reserve. Operational
settlement, feedback restoration and the feedback CLI pass the common config's
reserve, using explicit config before environment and the XDG/home standard
file. Forecast admission remains its separate20M+20M policy.

Insufficient capacity raises `FeedbackStorageAdmissionError` before any
writable database open, mkdir or schema creation. Existing identity is checked
again in the write connection. An unexpected `SQLITE_FULL` after estimated
admission is also a typed deferral after transaction rollback/connection close;
partials are retained and journal settings are unchanged. Other operational
errors remain ordinary failures.

`run_local_feedback.py --db /private/learning.sqlite --config /private/config.json
ingest ...` returns1 and an `INCOMPLETE`/capacity receipt on deferral. Settlement
keeps existing result/settlement/review artifacts, creates no successful learning
receipt and reports `SETTLEMENT_REVIEW_SAVED_DB_DEFERRED_STORAGE`. The common
runtime treats storage-only deferred settlements/restoration as `INCOMPLETE`,
while retaining ordinary errors as failures. Context/entity reads remain outside
the admission gate. Calibration-candidate writes and earlier source/archive
artifact writes are separate existing operations; this guard covers feedback
ingestion only.

Resume from exact saved FINAL/UPDATE versions after actual durable space is
sufficient. Reuse their card/sourceSHA, official result and immutable settlement/
review; ingest idempotently, then verify latest-race-agent dedup and the next
input from the actual DB. Saved review originals and queued candidates are not
successful DB ingestion, adopted rules or predictive validation.
