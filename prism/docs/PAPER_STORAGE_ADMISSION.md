# Paper storage admission

Publication and model admission are separate. Reusing a saved forecast no
longer bypasses the paper startup check. The publisher checks the selected
common reserve plus a fixed 2,000,000 byte working estimate on the edition
filesystem before history/edition/attempt creation. Known invalid paths,
resume identity errors and PUBLISHED immutability are checked first. This
allowance is not a bound on collector, model, restore, fallback-history or
upstream input-export writes. Their separate guards and limitations remain.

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

Existing-paper QA and visual-review APIs remain available. PUBLISHED editions
are immutable, and a successful render remains unsigned pending actual review
of every PNG. A storage check, synthetic image, integrity reread or stored
review receipt does not create a new actual-view receipt or publication.
