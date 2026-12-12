# Low-storage official observations

`scripts/observe_official_sources.py` uses the same configuration resolution and
report-only preflight as `operations_runtime.py`: explicit `--config`, then
`PRISM_OPERATIONS_CONFIG`, then the XDG/home standard file. A standard symlink's
real target establishes relative configured paths. Pass the actual JST date
explicitly; a different calendar date fails before network access.

```sh
python prism/scripts/observe_official_sources.py --date 2026-12-12 \
  --out /private/new-unused-observation \
  --race-id 20261212-NAR-KOCHI-11 \
  --pending-result-race-id 20261206-NAR-SAGA-09 --discover
```

Use the configured Python and a new private output outside the source/cache and
canonical data trees. Its parent must exist. The existing race-day lock is held
through observation persistence; a competing holder returns BUSY without
creating output. Target selection is explicit and limited to32 entries. Forecast,
paper, settlement, review and model-execution counters stay zero.

Cards use the latest saved FINAL/UPDATE edition and its exact sourceSHA/capture
card. Merely staged inputs never become the baseline. Fresh material fields are
compared with that saved edition, preventing repeated treatment of an already
executed change. Before-off sources are retained before parsing, and parsed
observations are stored as gzip JSON in the new namespace. These gzip files are
observations, not automatically promoted forecast inputs.

Before every source fetch, retain the configured reserve plus the fetchers'
3,000,000-byte raw cap, a100,000-byte gzip cap and500,000 bytes for capture/receipt
metadata. Check the actual compressed output size and remaining bytes again
before its write. Larger outputs fail without pretending the raw was absent.
The model's separate20M+20M admission is unchanged. Neither check reserves space
or guarantees later writes. ENOSPC preserves partials and stops later requests.

For result-only work, `--result-max-source-bytes 1000000` explicitly tightens
the HTTP response read cap to1,000,000 bytes. The result fetcher reads at most
the selected cap plus one byte and rejects excess bytes before raw capture,
decoding or parsing. Admission uses that actual enforced cap, giving a
21,600,000-byte request budget with the default20,000,000-byte reserve.
The default raw cap stays3,000,000 bytes; card observation and the model's
40,000,000-byte policy are unchanged. An oversized response is unavailable,
not a verified Pending. Tightening this limit does not establish that all
official result pages will fit it.

Statuses distinguish verified Pending, ready result without settlement,
no material change, staged-only material change, unavailable/parse failures,
unverified baselines and capacity deferral. A legacy capture unavailable at its
current path remains UNVERIFIED, but a saved identity-matched URL can still be
used to observe fresh NAR result availability independently. This does not
authorize settlement or repair the old source with later bytes. Invalid fresh
Pending evidence is not a verified Pending. Deferred requests are not fetch
failures. Nonzero exit retains an INCOMPLETE receipt when possible.

`--discover` records JRA links for the operation day and following day, plus
same-day ordinary NAR and separate BANEI links. It does not archive navigation
HTML or parse every linked card. Stdout contains only counts and the receipt
path; private details and raw SHA/paths stay in the receipt. Historical access,
deadlines and predictive execution states remain separate.
