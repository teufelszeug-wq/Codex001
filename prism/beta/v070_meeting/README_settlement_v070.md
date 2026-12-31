# v0.7 candidate 3: post-race virtual settlement and review
The original pre-off ledgers, editorial proofs, and newspaper editions are immutable. This pipeline does not place wagers, create new picks, or claim a calibrated chance. No external AI API is required.

## Entry points
- `settle_virtual_v070.py`: ordinary 100-yen virtual tickets, strict receipt/card/forecast/ledger and timestamps; payout tables must be independently verified. Same ticket ID is counted once, no result or incomplete bet type is held. Refunds and specific special payout records are handled.
- `settle_triple_v070.py`: triple-only namespace, source-bound official announcement, confirmed three target races, explicit official payout unit, actual result and refund observations. Wrong targets, missing or unverifiable sale/payout evidence remain held. No assumptions about a jackpot.
- `nar_result_adapter_v070.py`: existing authorized NAR CSV ZIP plus saved capture receipt. Checks ZIP SHA/official URL, exact race card identities, race result ranks, and payout table completeness including dead heats. Copies amounts, never estimates them. Missing official payout rows, scratch or frame refund ambiguity, unavailable special payout tables are held.
- `edition_settlement_v070.py`: pinned source archive selection manifest, exact selected original proof members, complete issued race/ticket totals. Archive revisions not in manifest are never silently consumed. Each invocation uses a fresh directory. The ordinary and triple totals are separate. Missing or rejected result source is a per-race hold.
- `review_feedback_v070.py`: validated issued settlement output, re-checks original SHA and recomputes virtual settlement against structured adapter receipt. Reports frozen reference top picks and actual ranks as separate observations (not calibrated probabilities), condition and ticket-type summaries. Weekly/monthly `period()` combines explicitly pinned distinct editions.

## Workflow
Prepare a selection spec (schema PRISM_ARCHIVE_EDITION_SELECTION_v1) using previously recorded publication reference, exact archived member filenames and source archive SHA. A draft proof is not evidence of actual delivery; keep the release reference separate. Source ZIPs are read-only.

```sh
PYTHONPATH=v070_meeting python v070_meeting/edition_settlement_v070.py \
  --spec selection.json --archive-root path/to/verified/archives \
  --out /tmp/prism_new_settlement_snapshot \
  --nar-zip path/to/official/race.zip --nar-capture path/to/official/capture.txt
```
Before official results omit the two NAR arguments; the output is PENDING. `--triple-record` and `--triple-evidence-root` are optional; without them the separate triple result remains PENDING. The capture receipt is three lines: actual UTC observation timestamp, official NAR DataDownload URL, ZIP SHA256. Do not repeatedly fetch individual NAR HTML.
The runner may be invoked after verified result data changes with a **new** output directory; archive the original selection, source/result SHA and resulting receipt. Use only the selected published version for combined metrics and alternate day-of versions separately.

```sh
PYTHONPATH=v070_meeting python v070_meeting/review_feedback_v070.py \
  --edition /tmp/prism_new_settlement_snapshot \
  --expected-summary-sha256 SHA256_FROM_VERIFIED_SNAPSHOT \
  --output /tmp/prism_new_feedback.json
```
Persist result/feedback receipts distinct from the frozen originals. A weekly/monthly metric is not complete when tickets are pending; disclose the covered editions/date and denominator. Do not update rankings based on observed outcomes. This candidate supplies settlement and learning-input mechanics, not autonomous official acquisition, actual complete race-day settlement, or trained model changes.
