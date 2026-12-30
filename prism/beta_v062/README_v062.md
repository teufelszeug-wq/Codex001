# PRISM beta v0.6.2 — pre-day issue
Separate beta snapshot; v0.6.1 prediction rules preserved, active-card handling and next-day shared-data execution added.
- Scope: the 2026-12-31 NAR issue, five venues, 59 races, 615 listed entrants (612 active, three official scratches). This entrypoint is date-specific; generalized scheduling is not yet implemented.
- The provider's published card and schedule are compared; historical evidence is cutoff before the publication date, not race day. Current odds, result fields and bodyweight are not required for a pre-day issue. No network calls inside forecast entrypoint; shared snapshot is versioned, independent of annual database.
- Run daily_preissue.py with --help for source/archive paths; daily_newspaper.py --root <run-dir> --out <new.pdf>. Both refuse to overwrite run data. Source originals must be supplied separately.
- Frozen v2 run: 58 full-field forecasts, one insufficient-evidence HOLD; seven local readers, not 19. Latest identity-registry matching recovered two races compared with v1. Original forecasts are retained. No calibrated probability, video, actual horse photo, or wager is represented.
- 39 A3 raster pages at CMYK 300dpi; PDF inspected and exact horse-name/coverage audit retained. ICC press proof not performed. User-facing layout remains beta; generic illustration clearly labelled.
- Test suite: 29 passed. Source archive, forecast snapshots, tests and PDF audit are preserved separately.
