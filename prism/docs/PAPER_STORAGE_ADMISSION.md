# Paper storage admission

Publication and model admission are separate. Reusing a saved forecast no
longer bypasses the paper startup check. The publisher checks the selected
common reserve plus a fixed 2,000,000 byte working estimate on the edition
filesystem before history/edition/attempt creation. Known invalid paths,
resume identity errors and PUBLISHED immutability are checked first. This
allowance is not a bound on collector, model, restore, fallback-history or
other upstream writes. Their separate guards and limitations remain.

The renderer serializes the PDF, PNGs and layout into RAM using the existing
PDF options, PNG resolution and layout. Before creating output, it checks the
actual byte sizes rounded separately to 4096 bytes, plus the configured reserve
and a 500,000 byte receipt allowance. It rechecks the remaining plan between
files, uses exclusive writes and retains completed/incomplete outputs on
ENOSPC. These estimates do not reserve space or guarantee a later write.

`publish_newspaper.py --config ...` passes the shared reserve to rendering;
direct library callers can pass `reserve_bytes`, with a standalone 20M default.
The normal forecast policy remains 20M reserve plus 20M forecast allowance.
No new configuration key, generation API, key or contract is required.

Capacity deferral is reported as `paper_deferred`, INCOMPLETE and exit 1.
Secondary receipt-write errors retain the primary decision. A non-ENOSPC
secondary error is separately visible in `ordinary_errors` and exits 2; it is
not converted into a capacity-only outcome. Unknown input availability at an
early denial is not reported as validated input or unchanged official data.

Publisher JSON writes now use the actual UTF-8 payload serialized once in RAM.
Each new temporary is budgeted in full, rounded to 4096 bytes, plus an 8192 byte
metadata estimate and the selected common reserve. An existing mutable state
file is retained until replacement and gives no space credit. Unique exclusive
temporaries preserve interrupted writes; new JSON originals use an exclusive
link, while only unpublished publication state may be atomically replaced.
These are estimates, not reservations or guarantees.

The publisher requests `export_newspaper_inputs.mjs --stdout-payload`, validates
the returned JSON identity, and admits the exact returned UTF-8 bytes before
saving inputs. Command logs retain stdout byte count and SHA instead of another
full payload. The new stdout mode creates no output file and is mutually
exclusive with `--out`.

Direct legacy `--out` now sends its once-serialized UTF-8 bytes to the stdlib
`write_newspaper_input.py` bridge. It uses the same common policy and immutable
JSON writer: full new temporary budget, no old-target credit, exclusive link,
and retained ENOSPC partials. `--config` beats `PRISM_OPERATIONS_CONFIG`, then
the standard config location; no new policy key is introduced. The bridge uses
`PYTHON` or `python3` and disables bytecode writes. Standalone output therefore
requires stdlib Python; stdout payload export remains Node-only, even when
Python or a selected config is unavailable.

Known existing targets (including dangling symlinks) and invalid parents are
rejected before starting Python. Parents are never created. Successful legacy
output keeps its existing summary after the receipt's identity, exact budget,
bytes/SHA and actual saved bytes are checked. Decimal-string budget mirrors
allow exact BigInt checks without restricting the Python policy's integer
range. Capacity returns `prism.newspaper_input_write/v1`, INCOMPLETE,
`paper_deferred` and exit1; ordinary Node failures retain stderr/exit1. The
bridge's internal ordinary exit2 is not a legacy Node CLI exit-code change.
Malformed child receipts and unsaved outputs cannot become success. The
publication CI includes the exporter/bridge boundary and its Node regression.
Collector/model/restore/fallback writes still have their own boundaries.

Read-only QA remains available. Visual signoff validates existing artifacts
first and uses the small actual JSON budget, without the 2M startup gate. A
denied or ENOSPC state write returns INCOMPLETE without a saved signature or
publication claim; the old on-disk pending state remains. Secondary JSON
capacity decisions retain the primary failure, and an ordinary failure together
with a capacity deferral still exits 2. PUBLISHED editions are immutable, and a
successful render remains unsigned pending actual review of every PNG. A storage check, synthetic image, integrity reread or stored
review receipt does not create a new actual-view receipt or publication.
