# PRISM beta v0.6.4 / source-only branch

The existing beta_v061 directory retains its established dependency layout. This branch adds reversible v0.6.3 team orchestration and v0.6.4 cancellation-aware validation, printable ledger references, and separate three-race virtual ledger trial. The name of the directory is retained intentionally; it is not a claim that the previous branch was modified.

No purchase is performed by the trial. Each virtual point is 100 yen; forecasts and settlements are separate. Missing source coverage is disclosed rather than invented, and post-off replays cannot be claimed as original pre-off predictions. Probability calibration and full independent specialist models remain unfinished.

## Portable check
Run `python -m unittest test_v064_public` from this directory with the preceding v061 dependencies installed. The public synthetic test covers official scratch evidence, stable ledger ID, virtual amount, no-purchase status, hold, cutoff, and input digest checks. Real cards, frozen forecasts, rosters, receipts, PDF outputs and run logs are not included. The team wrapper additionally requires an authorized locally supplied legacy roster JSON and an immutable snapshot directory; its actual-card regression cannot be reproduced from this public branch alone. The research-specific daily data import scripts are not synchronized.

The triple ledger currently has a narrowly scoped date and three-race trial entry point; a reusable scheduling integration and automatic settlement are not implemented. A separate wrap-up page and actual outputs are kept outside this public source-only branch.

No default branch, old branch, merge or PR is changed by this update.
