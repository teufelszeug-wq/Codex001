# PRISM candidate 17 — official daily turf rail evidence

Candidate 16 remains frozen. The separate module reads the official JRA daily
result PDF, with the original URL, capture timestamp and SHA-256, and extracts
an unambiguous printed calendar date, venue, meeting/day and turf A/B/C/D
setting from the summary page. The PDF's own identity must match its official
URL; each source-validated archived race result has to match the date, venue,
meeting and day independently. The result's distance, surface, inside/outside
route, going and class are unchanged; turf setting is distinct from those
fields. Never project the turf letter onto dirt. Unavailable evidence is
unknown; conflicting identity/rail sources are excluded from the clock
library. No interpolation across days or meetings.

The historical reference algorithm is unchanged in threshold (3 distinct
prior days, 3 races, 24 finishers, at least 5 finishers per race). Only strict
condition matching changes. An old limited unknown-rail value may disappear
when rail information confirms that its comparators are different. This is a
quality improvement in the evidence, not a claim of forecasting skill.
Every prior clock and benchmark source now has a linked proof if the rail is
supplemented. Unknown-rail values remain limited and cannot produce a ranking.
No target-result labels enter this test. No win probability, expected value,
tickets, actual purchase or publication.

## Reproduction

Previous candidate archive must be extracted and manifest-verified. With
existing official archive at ROOT and official daily PDF/capture pairs in
RAIL_SOURCES, run:

`python verify_jra_rail_archives_v070.py ROOT BASELINE RAIL_SOURCES OUT --at 2027-01-02T05:39:58+09:00`

Output records date/venue and capture evidence, exact old/new prior-row
transitions, and report SHA/proofs for every retrospective card.
New unit tests cover same/other rail, unavailable/ambiguous header,
meeting/date mismatch, duplicate conflicting evidence, dirt separation,
immutability, and minimum threshold. Actual PDF receipt rejection tests
include mismatched SHA, filename/URL and pre-event/future capture.
