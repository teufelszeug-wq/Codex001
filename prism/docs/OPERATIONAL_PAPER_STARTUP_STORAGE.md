# Legacy operational renderer startup admission

`prism_ops.paper.render_operational_paper(bundle, out_dir, version='pre-v1', *,
config=None)` preserves its three positional arguments and successful
manifest/QA format. Existing or dangling outputs, empty paths and invalid raw
ancestors are rejected before bundle/config/HTML/dependency work. A racing
output still fails at exclusive directory creation; retained files are kept.

The renderer invokes the checkout's `scripts/storage_policy.py --stdout-policy`
using the current Python with `-B -S` and bytecode disabled. The helper calls the
existing shared loader: explicit config, then PRISM_OPERATIONS_CONFIG, then
XDG/home standard config. Its strict schema, unique keys, nonnegative integer
bytes and selected config path/source are checked without changing parent
sys.path/sys.modules. Helper errors or a missing checkout helper fail closed;
wheel-only rendering without repository scripts is intentionally unsupported.
The new read-only policy CLI does not probe capacity or create outputs.

Shared publication startup admission uses common reserve plus the existing
fixed2M working estimate (default20M+2M=22M) before HTML rendering, optional
imports, browser launch or mkdir. Capacity raises PaperStorageAdmissionError
with startup/config/false-start flags; it never returns an incomplete paper
that callers might cache. Pure HTML generation, cached paper returns and
confirm_visual_qa remain separate and available without a global capacity gate.

This estimate does not bound complete HTML/PDF/PNG/manifest writes, handle later
ENOSPC, or guard upstream models/stores/restore. Existing workflow/runtime
callers can still convert a generic exception to BLOCKED; structured capacity
propagation is separate work. Mechanical QA remains EXECUTED until actual
all-page visual review. This change creates no paper, view or signature.
