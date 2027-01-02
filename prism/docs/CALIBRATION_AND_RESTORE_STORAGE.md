# Calibration and restore storage admission

Calibration candidates and ZIP extraction now check estimated storage before
creating directories, opening a writable database, initializing schema or
extracting new files. The library default reserve is 20,000,000 decimal bytes;
operation entry points pass the shared configuration reserve. Forecast admission
remains a separate 20,000,000 + 20,000,000 byte policy.

## Calibration candidates

`build_calibration_candidate(..., reserve_bytes=...)` reads eligible saved
feedback and the candidate identity through a read-only connection. An existing
candidate returns its original payload without a capacity probe or writable
connection. New SQL values are serialized once and reused. The estimate uses
twice their actual UTF-8 string bytes, rounded to 4096 bytes, plus 1,000,000 bytes
of working/journal allowance and the reserve. This does not reserve disk space
or guarantee a later insert.

Candidate reads support quiescent rollback-journal databases. WAL headers and
WAL/journal sidecars are rejected before connecting, as ordinary unsupported
source errors. `immutable=1` is not used to hide WAL commits. Generic feedback,
context and entity readers retain their existing behavior. A corrupt or
unrelated existing database is not replaced by empty history. A genuinely new
path retains the standalone API's previous empty-history behavior, subject to
admission; it must not substitute for a missing operational original.

An existing source is checked again before a `mode=rw` connection, which cannot
silently create a missing database. A new path is created exclusively only after
admission. The operation's shared lock still owns concurrency: identity checks
are not a snapshot guarantee against arbitrary external writers. SQLite FULL
and filesystem ENOSPC become typed deferrals after rollback/close; unrelated
database, permission, identity and input errors remain ordinary errors. Partial
files are retained for inspection.

`run_local_feedback.py --config ... calibrate ...` propagates the selected common
reserve and returns status `INCOMPLETE`, exit 1, and `candidate_created=false` on
capacity deferral. It does not certify calibration adoption or predictive gain.

## ZIP extraction

`restore_checkpoint` and `restore_history` validate the archive, all selected
payloads/dependencies and existing conflicts before extraction admission. The
plan includes only missing targets. On each actual destination filesystem it
rounds each payload to 4096 bytes, allows 4096 bytes per new file/directory and
65,536 working bytes, then adds the configured reserve. These are estimates,
not exact allocation or success guarantees. Identical retained extraction
targets are skipped without temporary replacement writes or an extraction
capacity probe. Downstream feedback reconstruction has its own DB admission.

ENOSPC retains completed and incomplete targets, reports unverified partials,
stops dependent work and returns a typed deferral. A conflicting or corrupt
record remains an ordinary error. Existing files are never replaced to repair
a partial. Checkpoint, race-day and newspaper entry points preserve deferred
details and exit 1; explicit common configuration takes priority over an old
environment selection, including subsequent newspaper model work.

The operational checkpoint API accepts `prism.operational_checkpoint/v1`.
Private `prism.forward_evidence_bundle/v2` archives are a separate format:
passing one to that API is a schema error, not a capacity failure. Applying the
shared admission helper to a validated forward-bundle extraction plan does not
implement its full restore adapter, automatic runtime relocation, Node HTML
reparse, or complete DB/catalog recovery.
