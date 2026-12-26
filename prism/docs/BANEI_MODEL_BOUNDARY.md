# BANEI generation boundary

The ordinary `specialists`, `local` and `openai` forecasting routes do not
establish a separate BANEI model. A verified NAR OBIHIRO identity, or a NAR card
with `course.surface=BANEI`, requires that separate route. No such execution is
claimed by this change.

Python partitions official OBIHIRO URLs before prepare, raw acquisition, mkdir,
capacity checks or ordinary generation. Direct prepare, stored-card panel and
refresh entrypoints are guarded too. `run_race_day` excludes these targets from
new ordinary forecasts and same-day model refreshes while retaining the existing
ledger and independent generic settlement behavior.

`run_forecast_batch` reports total `input_urls`, ordinary `requested_urls`,
`separate_model_input_urls` and unique `separate_model_targets`. Duplicate URLs
do not inflate separate target counts. The scheduler reports ordinary
`discovered` and total `discovered_all`. Separate targets carry
`BANEI_SEPARATE_MODEL_REQUIRED`; they are not ordinary successes, errors or
storage deferrals.

Node `runForecastPanel()` independently rejects the same cards before models,
API requests, cache reuse or output creation, with error code
`BANEI_SEPARATE_MODEL_REQUIRED`. The existing CLI catches this as a nonzero
generation result. An openai invocation with no credential may still fail its
earlier readiness check; neither path executes a model or creates output.
`--check-agents` remains readiness-only.

Racecard parsing, historical ledger reads and independent settlement remain
available. A malformed JRA/BANEI card stays an ordinary validation error.
Implementing and validating a dedicated BANEI model is still a separate task;
these guards do not prove BANEI forecasts, predictive performance or production
readiness.
