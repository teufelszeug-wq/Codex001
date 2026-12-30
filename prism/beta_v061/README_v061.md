# PRISM beta v0.6.1 — independent optional evidence and newspaper entry point

v0.6.0 baseline retained. This is a separate beta development branch; unchanged formal writer and frozen yearly v056.

## Execution

Run from this code directory; use the data package in a sibling directory as shown. The historical DB and rider DB are read-only. Only the necessary snapshots are loaded; no network from evidence readers. Do not fetch the same NAR bulk data again.

```bash
python evidence_v061.py \
  --card ../v060_final_a/card.json --original-forecast ../v060_final_a/forecast.json \
  --source ../evidence_1030/cinderella_sources.json \
  --annual-db /path/to/annual/horse_ability.sqlite \
  --rider-db /path/to/riders.sqlite --nar-month /path/to/cached/nar_monthly/*.zip \
  --incident ../evidence_1030/incident_20260919_nakayama11.json \
  --store ../evidence_1030/shared --out ../new_output
```

Existing card SHA and forecast SHA are checked. Input/output revision is append-only. An existing output directory is rejected. Additional facts are collected once in the shared store, re-run reads the same hash. Current-source observed time, historical date and actual run time are separated. No future event data is admitted. If a race has already started, the computation cannot be labeled as a new pre-off prediction.

## Confirmed Dec 30 subtest

- 13/13 Cinderella Mile horses have prior-race all-finisher/full-field sectional comparison (27 horse-race observations). Nonfinishers are explicitly excluded from the timing denominator. No full-coverage claim for all previous races.
- Official training clocks for five horses; missing split lengths remain absent. Publisher's grades are source labels, not PRISM scoring. No exercise-load correction.
- Official TCK video chapters mapped to ten horses. Playback did not yield observable race motion; no image analysis, rating, or viewing claim. All 13 rows retain a reference/absence.
- Three cached 2026 NAR monthly packages: 37,195 eligible flat finished entries, 12/13 current rider display-name+affiliation matches, all 13 official pair records. Historical name matches and partial periods are not verified rider ID/full career; no new scoring weights.
- Official JRA past incident sample preserved separately. 2026-09-19 Nakayama 11R #12 Ammaliare (マンマリアーレ) identified as affected horse, not the horse responsible. Exact release time unknown; link/time and separate observed date retained.
- Main v060 order remains identical; no N-Value probability calibration, no ticket generation, no all-19 AI claim.
- A scenario that lacks training, rider, footage or market material must not block base reporting.

Tests: use fixture sibling paths as in trial; run
```bash
PRISM_NAR_FIXTURE=../cinderella_20261230_card.html python -m unittest -v test_live_pipeline test_shared_store test_evidence_v061
```

The generic paper module and its tests are separate from data evidence; preserve every original prediction and use the actual output time for printed copies. No report is formally approved merely by rendering it.

## Debut and paper verification

- Official examination facts recovered for Sonoda 2R all five first starters (six observations, 11/25, 12/8, 12/22) before 11:10 off. Trial types/locations/distances differ; no full-field comparable, calibrated rank. The original HOLD is retained.
- Mizusawa 1R Daria Mind passed 850m ability test 57.9s on 12/5. Researched after today's race started, explicitly not a new pre-off forecast.
- The mixed-surface Kasamatsu 2R entrant and Banei category remain unresolved; do not manufacture flat-race results.
- Generic paper preflight 42/42 archived flat-race predictions. Actual A3 CMYK 300dpi output inspected for five flat races across four venues and a separate Cinderella evidence sheet, including official past incident note. These are paper proofs, not a 42-page newspaper issuance. Layout includes color-coded frames and finish, centered full horse name and pedigree, right-side race rail, one prior start, editor/other reporter marks and editorial sections. Detailed five-run middle pages, photos, ICC and adopted design remain unfinished.
- Added 5 paper tests and 3 debut tests, combined 24/24 passing. Use `python -m unittest -v test_live_pipeline test_shared_store test_evidence_v061 test_generic_paper test_debut_evidence` with archived fixtures as above.
