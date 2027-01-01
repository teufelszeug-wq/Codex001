# v0.7 candidate 11: calendar-aware virtual review reports
Use the already-issued, preserved virtual result receipts only. This extends
review_feedback_v070's period() by recording calendar coverage and separate
hit denominators. No new predictions, new tickets, actual purchases, source
downloads, re-settlement or model changes.

Input JSON (one authorized published edition revision per date):
```json
{"schema":"PRISM_PERIOD_REPORT_INPUT_v1","scope_start":"2027-01-01",
 "as_of":"2027-01-11T00:10:00+09:00","editions":[
 {"date":"2027-01-04","feedback":"day04/final_feedback.json",
  "feedback_sha256":"VERIFIED_SHA","summary":"day04/edition_summary.json",
  "summary_sha256":"VERIFIED_SHA","expected_flat_races":24,"fact_only_races":12}
 ]}
```
The dates, expected flat-race coverage and fact-only count must be taken
from the independently recorded official schedule/issued selection, not
guessed from a draft. The example is schematic. Summary and feedback are
both pinned by SHA, publication link, race identity and frozen forecast SHA,
ordinary virtual unit, ticket IDs, totals and observation time. The source
daily settlement verification remains the source of authenticity; this
report does not independently certify the public results. Only dates with
all expected published flat races and settled ordinary result receipts can
qualify for full calendar coverage. Missing day or partial issue remains
partial; no-racing day coverage is not yet implemented. Separate triple
remains distinct even when ordinary data is complete. An unsubmitted person
never has a zero-percent return or loss assigned.

Run (from directory containing the modules):
```sh
python period_editorial_v070.py --spec approved_period_spec.json \
  --input-root path/to/verified_receipts --out new_period_report.json
python -m unittest -v test_period_editorial_v070
```
The CLI rejects a future as-of and existing output. Weekly buckets use JST
Monday–Sunday; month uses the calendar month. Early first week, current
week/month, missing days and incomplete settlements are partial; included
observed virtual ROI must not be labeled the entire week/month. A
consecutive-hit streak needs one actual (virtual) ordinary winning ticket
in every consecutive *complete* calendar week. Partial periods neither
qualify nor bridge missing weeks. Ticket-hit percentage uses only WIN/LOSE
distinct tickets; race-hit percentage requires all submitted tickets final
and at least one WIN/LOSE. Refunded and special payout counts are separate.
Uncalibrated reference ranking statistics are distinct. Do not treat any
one-day or sparse subgroup performance as predictive confidence.
