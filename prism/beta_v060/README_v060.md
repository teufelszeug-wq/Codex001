# PRISM beta v0.6.0 SharedPipeline — independent live development trial
2026-12-30. Keep v058 archived forecasts, official legacy operation, and fixed v056 annual writer unchanged. From v059, wire one verified NAR html source through SharedStore, normalized card, 7 local reader routines, separate market, and actual config-driven CMYK paper rendering. No formal forecast or purchase.

## Real trial
Oi 10R Tokyo Cinderella Mile, 13 runners, 65 prior runs, one official HTML fetch saved before post. Source https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=20&k_raceDate=2026/12/30&k_raceNo=10
- cached official bytes (sha 8091832dd440dd3b81131b18299037f6cd535c0e600337883c1b46c184af6dc6), normalized version, separate market, and date-strict annual context all re-read with zero additional network requests. 2 successive runs same 7 reader scores and editorial order.
- 13/13 each for ability, course, Rio and N-Value; N-Value was initially HOLD because the existing v056 model expected nar_metrics from NAR evaluator. Fixed wiring: calculate class-relative finish and course metrics/starts before model. Separate simultaneous 13-head market input verified to keep ability hash and raw allocation unchanged. Probability uncalibrated; no bets.
- Agari partial: 11/13 with comparable evidence, using prior official complete-field records when exact race/identity/finish/time matches, otherwise separate observed entrant comparison. Do not call partial a full-field prediction or average it into main ranking. State 13/13 observations, no comparable workout/video ranking. Astrology separately editorial/no rank.
- 13/13 official current horse-rider aggregate record plus current official rider ID, prior 5-race rider-name continuity (not verified historical ID), dates and source. No unvalidated coefficient.
- Annual July12 backup sha 867d216c628141584258124a214a5b7eb65459c97fd8036869e183970b51b5ec, only horse_ability.sqlite extracted/read-only. 11/13 matched by official ID or exact name/DOB/pedigree, 81 history records, 47 result records, 19 complete-field sectional observations. 2 unmatched, no forced ID or score. Annual context remains evidence, not applied to calibrated weights.
- Latest config v1.4 read by paper_pipeline.py. A3 CMYK 290ppi proof from actual 13 heads, not approved newspaper design. The reported trial passed 6 shared-store tests and 2 saved-official-card acceptance tests; that actual fixture is private and is not supplied by normal CI.
- Next: adapter for other NAR and JRA; general robust DNF/foreign/no-history decoding; official complete field for unscored sectional horses; independent specialist training/video, official race incidents; connect year-wise jockey history, actual editor article/roundtable and approved front templates. Production and previous-day scheduling not switched; perform actual acceptance across race types.

## Run
Requires Python, lxml, Pillow and Noto Japanese fonts.
```
python live_pipeline.py --store /durable/shared --day 2026-12-30 --race-no 10 --revision 20261230-am --archive /path/official_card.html --annual-db /path/horse_ability.sqlite --out path_run1
python live_pipeline.py --store /durable/shared --day 2026-12-30 --race-no 10 --revision 20261230-am --annual-db /path/horse_ability.sqlite --out path_run2
python paper_pipeline.py --card path_run2/card.json --report path_run2/forecast.json --config mpaper_editorial_20261230.json --out path_run2/proof.pdf
PRISM_NAR_FIXTURE=/path/official_card.html python -m unittest -v test_shared_store acceptance_saved_official_card
```
Re-use same revision after successful acquisition. Explicit new revision only for new source update. Never acquire post-off as pre-off. No network attempt on cache hit.

## Offline CI and private-card acceptance

Normal CI runs `python -m unittest -v test_shared_store test_live_pipeline`:
6 shared-store tests and 2 synthetic orchestration/header contracts. They do not
verify the real 13-horse card, reader scores or rendered paper. No official fetch
or external fixture is needed. The unchanged saved-card acceptance tests are
preserved in `acceptance_saved_official_card.py` and run explicitly using the
`PRISM_NAR_FIXTURE` command above. Without that private fixture, real-card
acceptance is unverified rather than counted as CI coverage or silently skipped.
