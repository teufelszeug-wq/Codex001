# PRISM local operations — Dec31 saved timestamp fallback

A saved ISO timestamp at a datetime boundary can parse successfully while its conversion to JST raises OverflowError. The beta index and detail render then abort, and a fakeapp HTTP response disconnects. The shared formatter now uses its existing escaped original-string fallback for that conversion failure. Normal timestamps retain their existing JST display.

Only the formatter exception tuple changes. VERSION remains 0.1.0b12; app/archive, Host/Origin/CSRF/CSP, asset resolver, runtime, existing lock, and 40M/20M/22M policies are unchanged. No protected original was edited to demonstrate the issue.

The RAM synthetic beta suite passed 69 tests at 2026-12-31T12:47:16.565511+09:00–2026-12-31T12:47:25.451056+09:00. The new 3 tests and UI26 are subsets of69. Index/detail boundary cases preserve other saved content, and fakeapp HTTP checks cover200, MIME, no-store, same-origin, normalJST, escaped raw strings, and no submit. Corrected red regressions produced8 error subcases against the original UI. The initial HTTP fixture TypeError is separately retained and resolved; none of these are actual daily incidents.

The same391-source membership is frozen at SHA256 `8038b83407953e0f1d618754948c1ea37a02e82ac1237ee2f4d81600448622a4`; unchanged388 files matched the prior source manifest and the3 patched source/test bytes were read from RAM. This freeze excludes the dated documentation/report snapshots.

This file and its JSON/CI companions are prepublication snapshots. Actual published HEAD/tree, CI responses/log counts, local source/reader transition, and final synchronization are recorded in PR12 and the private final-sync receipt without backdating this snapshot. The latest daily remains the09:10 run; this audit did not execute another worker, fresh horsecard, forecast, settlement, or newspaper. Realarchive failure, current browser acceptance, formalPRODUCTION, real7/30days, performance, calibration, and adoption are not newly certified.
