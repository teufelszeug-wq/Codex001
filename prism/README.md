# PRISM Development Master Plan v3

## ローカルベータを使う

保存済みレースの検索、19担当の予想・全頭診断、座談会全文、既刊PDF/PNG、版別仮想精算・振り返りを一つの画面にまとめたベータです。

```sh
python3 -B prism/scripts/run_prism_beta.py
```

標準の共通設定を使い、`http://127.0.0.1:8787/`で閲覧できます。明示した処理実行を有効にする場合は`--allow-run`を付けます。[起動・使い方と確認範囲](docs/BETA.md)。既存原本を保持し、容量不足は保留として表示します。正式運用・性能改善の認定とは別です。


Earlier handoff: [December17 direct Markdown admission](docs/LOCAL_OPERATIONS_20261217_0330.md)
and [measurements](reports/local-operations-20261217T0330.json).
Direct article output now admits exact UTF8 bytes through common immutable storage;
stdout stays Python/config/probe independent. Four saved v2 article replays match
69725bytes and prior hashes, with12originals unchanged; all physical writes deferred.
New15Python/14Node are subsets of targeted68/70; initial CI stub EACCES fixed
in tests only, final local Node341pass, full Python repeat0. No newpaper/view/
signature/dialogue/training. Current35capacity-held races/Criticalscope remains.

Earlier handoff: [December17 daily continuation and legacy QA storage](docs/LOCAL_OPERATIONS_20261217_0310.md)
and [measurements](reports/local-operations-20261217T0310.json).
Legacy QA report output now uses common immutable byte admission, preserves
verdict separately from write status and retains ENOSPC partials. New14Python
focused tests and existing19Node compatibility pass; full local rerun0.
Actual03:08 day17 forecast35ordinaryNAR targets remain capacity-deferred;
new scoped35pre-day paper misses, no rawcard/model/paper/training output.
Existing originals/DB, prior Critical scopes and other successes remain.

Earlier handoff: [December16 21:20 saved roundtable QA](docs/LOCAL_OPERATIONS_20261216_2120.md)
and [measurements](reports/local-operations-20261216T2120.json).
Explicit operational QA reuses normal initial/meeting validators, returns metadata
only and checks child receipts against actual source bytes/SHA. Existing4R/20topics/
370turns retain272directIDs/98editorialnulls and all8source hashes. Saved contract
verification leaves release/live settings/cardraw/final/semantics/training UNVERIFIED.
Local1466Python/327Node pass; new19Node cases are subsets. No new dialogue/model/
paper/DB credit. Legacy QA behavior, capacity and production limits remain.

Earlier handoff: [December16 15:30 corpus measurement](docs/LOCAL_OPERATIONS_20261216_1530.md)
and [measurements](reports/local-operations-20261216T1530.json).
New read-only exact-turn census validates explicit saved baseline/target pairs,
source copies and recorded provenance before stdout metadata. Selected old2vs2
sources partition8979codepoints into3033reference matches/137batchduplicates/
5809exactunmatched; semantic novelty remainsUNVERIFIED; verifiedtraining is0.
Old145direct/52editorialnull targetturns stay unchanged. Local1466Python/308Node
pass, new29Node cases are subsets. No new dialogue/model/paper/DB credit.

Earlier handoff: [December16 09:30 article verification](docs/LOCAL_OPERATIONS_20261216_0930.md)
and [measurements](reports/local-operations-20261216T0930.json).
Saved Markdown handoff now verifies both19-person ledgers, meeting/final chains,
and exact saved final-comparison JSON semantics before output. New stdout mode
creates no file. Four retained v2 sources/76 comparison rows match69725UTF8bytes;
no new dialogue/training/paper/view credit. Local1466Python/279Node pass, new33
Node cases are subsets.143d JSON guard unchanged; directMarkdownwx admission,
capacity, Notion, full recovery and formalPRODUCTION remain open.

Earlier handoff: [December16 09:10 continuation](docs/LOCAL_OPERATIONS_20261216_0910.md)
and [measurements](reports/local-operations-20261216T0910.json).
Direct Node legacy `--out` now uses the shared exact-byte immutable JSON guard;
stdout remains Node-only, ordinary exit1 and success summary stay compatible.
Frozen local1466Python/246Node pass; new18/23 are subsets. Actual saved803449B
CLI output deferred before temp creation. Fresh47ordinaryNAR targets are40M
capacity-deferred, with47scoped pre-day paper misses; JRA0links/error0 is not a
meeting/card conclusion. Existing9250paths/bytes, DB/context78R1482 and5papers35
pages remain; no new forecasts/papers/views/training. Notion/PRODUCTION stay open.

Earlier handoff: [December13 21:30 newspaper work](docs/LOCAL_OPERATIONS_20261213_2130.md)
and [measurements](reports/local-operations-20261213T2130.json).
Actual UTF8 JSON admission now precedes temp writes; publisher input export uses
RAM stdout and logs bytes/SHA only. Real saved803449B export was storage-deferred
before file open. Pending signoff remains unsigned if state save is denied.
Local1448Python/223Node pass; existing5papers35pages/context78R1482 unchanged.
Model40M/reserve20M and source/deadline/PRODUCTION gates remain.

Earlier15:30 handoff: [December13 15:30 newspaper work](docs/LOCAL_OPERATIONS_20261213_1530.md)
and [measurements](reports/local-operations-20261213T1530.json).
[Paper admission](docs/PAPER_STORAGE_ADMISSION.md) now separates startup work
from actual RAM artifact sizing, with exclusive writes/partial retention.
Real2entry probes deferred beforedirs/render; stored5papers35pages/40artifacts
remain verified, with no new view/sign/publication. Local1431Python216Node pass.
Model40M/reserve20M, context78R1482 and prior deadline/source gates remain.

Earlier09:10 handoff: [December13 continuation](docs/LOCAL_OPERATIONS_20261213_0910.md)
and [measurements](reports/local-operations-20261213T0910.json).
[Calibration/restore admission](docs/CALIBRATION_AND_RESTORE_STORAGE.md) now
precedes writable setup. Real19candidate checks and a verified167payload
forward-bundle size plan deferred; that format still lacks a full restore API.
Context78R/1482 and five published papers35pages remain; no new model/DB/paper
credit. Final local1409Python/216Node pass. Model40M/reserve20M unchanged.

Earlier03:10 handoff: [December13 continuation](docs/LOCAL_OPERATIONS_20261213.md)
and [measured state](reports/local-operations-20261213.json).
Preserved-object Git compaction and regenerable font-cache recovery admitted
Saga11v2 feedback:19reviews appended, prior DB rows preserved, context now78R/
1482reviews each78. Four editions remain pending. Fresh targets are36JRA+
32ordinaryNAR+12separateBANEI;68ordinary forecasts are storage-deferred and their
pre-day paper misses are scoped. Python/Node ordinary BANEI generation is blocked.
Final local regression1358Python/216Node passes; adoption0/performance unvalidated.

Earlier21:40 handoff: [December12 DB resume guard](docs/LOCAL_OPERATIONS_20261212_2140.md)
and [measured state](reports/local-operations-20261212T2140.json).
New feedback admission precedes writable SQLite/schema work; exact existing
feedback reuses read-only data. Typed capacity/FULL deferral preserves artifacts
and runtime INCOMPLETE. Five actual saved inputs pass normal validation and
defer with zero writer attempts. No new ingestion or next-input reviews;
95 originals and77R/1463 input reviews remain. Python1341 /Node208 pass.

Earlier21:10 handoff: [December12 post-off processing](docs/LOCAL_OPERATIONS_20261212_2110.md)
and [measured state](reports/local-operations-20261212T2110.json).
Four official results produced five saved FINAL/UPDATE settlements and95 review
originals. Latest-per-race virtual3400→11450yen stays separate from all-five
comparison4200→11670yen. DB ingestion is capacity-deferred;76 dedup candidates
are pending, and actual next input stays77races/1463reviews. No new forecasts,
papers, views or rule adoption. Existing171IDs and five papers35pages remain.

Earlier15:40 handoff: [December12 audit and completion](docs/LOCAL_OPERATIONS_20261212_1540.md)
and [measured state](reports/local-operations-20261212T1540.json).
A stricter enforced result HTTP cap completes the three previously deferred
result observations: three verified Pending at15:53 JST, with no settlement.
The earlier14 observations retain their own time window. Reserve20M and model40M
admission remain unchanged. Four races /171 IDs /five papers35 pages and the DB
are unchanged. Python1298 /Node208 pass. Notion and full recovery remain open.

Earlier15JST handoff: [December12 15:10 cycle](docs/LOCAL_OPERATIONS_20261212_1510.md)
and [measured state](reports/local-operations-20261212T1510.json).
The bounded public observer compares exact latest saved inputs, not the initial
card or unexecuted stages. Four fresh material changes are retained but model
admission remains deferred;14results were recheckedPending and3were not fetched
for budget. Existing171IDs and5papers35pages stay unchanged. Explicit pinned
Node raw/capture verification now guards optional panel calls before models or
writes. Python1281 /Node208 pass. Automatic/fullDB recovery remains open.

Earlier09JST handoff: [December12 09:10 cycle](docs/LOCAL_OPERATIONS_20261212_0910.md)
and [measured state](reports/local-operations-20261212T0910.json).
JRA access recovered to72official links; one18-horse card is parsed, no new JRA
forecast. Kochi11 adds one same-day UPDATE /19IDs and a signed7-page supplement;
four PRE_DAY papers stay unchanged. Kochi12 is capacity-deferred with fresh input
retained. Python1266 /Node175 pass. Explicit pinned Python restored-source
verification is implemented; automatic/fullDB restoration remains open.

Earlier03JST handoff: [December12 early-morning audit](docs/LOCAL_OPERATIONS_20261212.md)
and [measured state](reports/local-operations-20261212.json).
Four retained PRE_DAY races /152 IDs /28 pages remain successful. Twenty other
ordinary NAR races missed their pre-day deadline in this configured ledger;
later work cannot relabel them PRE_DAY. New writes have configurable storage
admission and structured deferral; existing reads and result observation remain
available. Local regression passed1230 Python /175 Node, no failures/skips.
Notion reauthentication, JRA403,17Pending results and PRODUCTION remain open.

Retained operational evidence: [December11 evening handoff](docs/LOCAL_OPERATIONS_20261211_2110.md)
and [measured results](reports/local-operations-20261211T2110.json).
Kochi12/Saga12 add 76 new IDs and two PRE_DAY papers / 14 viewed pages.
Together with the retained morning mains, December12 now has four races /
152 IDs / 28 pages; 20 ordinary NAR races remain unexecuted here.
Editorial source references now have a forward-only schema; 52 old connective
turns retain their original nulls with separate post-final input-set annotations.
Local regression passed 1211 Python / 175 Node cases, no failures or skips.
December6 retains six settled races / seven editions / 133 reflections and
17 Pending results. Performance is UNVALIDATED; PRODUCTION remains open.

The retained December5–6 weekend snapshot follows.
Nineteen distinct local specialist programs run without API keys. JRA December
5–6 has 72 numbered initial/final forecasts and 72 issued newspapers / 501 pages;
2 separate provisional papers add 15 pages. Every page has actual visual and text
review evidence. Sunday pre-day publication is **35/36**: Nakayama12 was issued
at 03:13 JST as RACE_DAY_PRE, with its missed deadline retained.

December 2 NAR settlement covers 36 races / 60 editions / 1140 reflections.
Saturday JRA covers 36 races / 81 editions / 1539 reflections. Per-race and
all-edition virtual portfolios are separated; validated rule adoption is zero.
New source-bound immutable inputs, exact archived models, lossless feedback
storage and the [shared runtime entry](docs/OPERATIONS_RUNTIME.md) preserve originals.
Retained December6 CI regression: **1136 Python / 160 Node**, no failures or skips.

Five roles run at staggered 03/09/15/21 JST times. Fresh JRA day data currently
returns HTTP403 via GET, form POST and normal Chromium navigation: day updates
are zero, not successful unchanged forecasts. Notion requires reauthentication.
Sunday official settlement, the missed pre-day paper, validated learning,
historical coverage and actual 7/30-day operation remain open. No formal
production acceptance is claimed. Dated sections below retain earlier evidence.

2026-11-15 operational implementation: [runbook](docs/OPERATIONS_RUNBOOK.md).
The preceding-day API workflow, immutable day revisions, official settlement and
vertical PDF/PNG path have software/layout acceptance evidence. Real independent
API calls, a complete live JRA/NAR cycle and production deployment remain open;
existing local-rule forecasts are preserved separately, not promoted.

PRISM is the integrated successor to the RIO research/prediction/newspaper system.

Current implementation and measured gates: [2026-10-19 A–E integration](docs/roadmap/PHASE_ABCDE_PARALLEL_20261019.md).

## 2026-10-05 restructuring

The previous roadmap had too many top-level milestones and submilestones that had grown into major workstreams. PRISM is now managed as **6 true development phases**.

VAL is not a top-level product milestone. It is the validation track inside Phase D and may audit work from other phases.

### PHASE A — Foundation & Governance
Scope:
- PRISM canon / source-of-truth policy
- AI Registry
- Source Registry / Rights Ledger
- Canonical race / runner / horse / jockey / trainer schemas
- RAW -> NORMALIZED -> FEATURE
- Entity Resolver
- provenance / timestamp / schedule mutation ledger
- GitHub / Notion governance

Exit gate:
Inputs can be frozen as auditable manifests with traceable IDs, provenance and timestamps.

### PHASE B — Core Prediction Engine
Scope:
- Base Ability
- Course / Surface / Class normalization
- State / Recency / Rotation
- Pace
- TBI / SSI / Track Bias
- Workout / Condition
- Jockey
- Specialist Intelligence / N-Value
- Monte Carlo / Probability
- Calibration
- Market / Value / Bet Optimizer

B0-B11 are model ablation levels, not milestones.

Exit gate:
One race can be processed reproducibly from canonical input to True Probability, Value and bet candidates.

### PHASE C — Deliberation & Learning
Scope:
- Specialist Output Schema
- Evidence Ledger
- Position Ledger
- PRE / POST M-DISC
- counterargument / minority opinion / pre-mortem / hindsight gate
- Learning Ledger
- Candidate -> Shadow -> Adopt / Reject
- delayed-learning control
- drift monitoring

Exit gate:
Expert reasoning and post-race learning are traceable and reproducible without hindsight leakage.

### PHASE D — Validation & Research
Validation Track:
- VAL-0 Foundation
- VAL-1 Universe
- VAL-2 Temporal Firewall
- VAL-3 Replay & Learning
- VAL-4 Model Completion
- VAL-5 Historical Control
- VAL-6 Genuine Forward

Research:
- January 2026 research replay
- February+ historical controls
- B0-B11 ablation
- coverage-matched comparisons
- calibration / ROI / MaxDD / block bootstrap / drift
- genuine forward Golden Snapshots

Exit gate:
Historical reconstruction and genuine forward evaluation are both reproducible and clearly separated.

### PHASE E — M-PAPER / Publishing
Scope:
- M-PAPER v1.4 Canonical Spec
- front page
- full racecard
- Prediction & Expert Commentary
- Visual / Data Analysis
- Roundtable
- Result Review
- Morning / Final / Result-Review publication bundle
- PDF / PNG / Web-ready output
- Golden Screenshot / Layout QA

Paper-specific milestone IDs remain a Paper Track, not top-level PRISM milestones.

Exit gate:
Publication bundles are generated automatically from real PRISM outputs and pass critical QA.

### PHASE F — Product, Automation & Release
Scope:
- PRISM Reader / Dashboard
- PC / mobile / web
- race search / comparison / archive
- AI performance table
- Morning Lock / Final Lock
- result ingest
- scheduler / monitoring / retry / reproducibility
- Forward Golden Ledger
- PRISM v1.0 release gate

Exit gate:
Daily operations run end-to-end with critical leakage=0, reproducibility and traceability.

## Old -> New mapping

- old M0-M1 -> Phase A
- old M2-M6 -> Phase B
- old M7 + old M9 + specialist deliberation -> Phase C
- old M8 + old M14 -> Phase D
- old M10-M11 -> Phase E
- old M12-M13-M15 -> Phase F

This compresses 16 top-level milestones into 6 true development phases.

## Current status

| Phase | Verified scope | Remaining acceptance |
|---|---:|---|
| A Foundation & Governance | Foundation gate and hash-bound PRE/POST handoff | External source/PIT certification and canonical identity debt |
| B Core Prediction Engine | Experimental 11-module engine, ablation diagnostics, recovered-feature census | Real-data adapters, learned specialist/condition/workout/jockey models and full empirical acceptance |
| C Deliberation & Learning | Evidence-linked all-specialist/all-horse structural bridge and POST review | Independent execution, natural dialogue/semantic review and shadow adoption |
| D Validation & Research | Matched January 1,354-race comparison and chronological calibration research | Full B0–B11 feature comparison, February control and genuine forward |
| E M-PAPER / Publishing | Prediction-bound four-page vertical HTML renderer | Real editorial content, variable-length visual/print QA and publication acceptance |
| F Product / Automation / Release | Design only in this work | Daily operation, monitoring and release gates |

No new overall completion percentage is measured. Earlier percentages were design
estimates, not verified product-completion measurements.

Publishing/design artifacts are ahead of the prediction engine, so artifact volume is higher than actual product completion.

## Recorded evidence

- January research universe: JRA 276 + NAR 1,078 = 1,354 races.
- Recovered January research has been recomputed and compared on 1,354/1,354 races.
- Strict historical point-in-time certification remains open.
- NAR 11,394 runner rows and JRA 3,982 rows are recovered; raw versus normalized
  feature coverage is measured separately. Recovery does not certify PRE availability.
- Legacy RIO master records tested prediction-registry / market-separation / 100-yen settlement components.
- N-Value production specification exists.
- M-PAPER v1.4 canonical spec and golden fixtures exist.
- Exact Full PRISM B0-B11 reproduction on all 1,354 races remains open.

## Critical path

Phase A
-> Phase B
-> Phase D
-> Phase C
-> Phase E
-> Phase F

Phase C and Phase E can continue in parallel, but production approval depends on B and D.

## Immediate execution order

1. Close the gap between experimental formulas and usable specialist/N-Value,
   workout/condition/jockey models. Recover dropped raw features without promoting
   unknown timestamps or current-race result fields to PRE.
2. Compare ability-only and added elements on the same January cohort. Report
   probability error, missingness, net returns and drawdown; absent features are
   unavailable, not fabricated zero-value ablations.
3. Audit PR #4 and integrate validated dialogue: Shinomiya Ritsu facilitates,
   Rio questions, receives answers, and concludes; preserve every horse,
   counterarguments and minority views. Structural PASS is not naturalness approval.
4. Freeze January-selected rules before February control, then bind accepted
   outputs into the vertical newspaper. Automation follows upstream acceptance.

See [the parallel handoff and acceptance record](docs/roadmap/PHASE_ABCDE_PARALLEL_20261018.md).

Horse/jockey source profiles and linked discussion opinions are implemented in
`prism_records`. See [database contents, lookup and evaluation rules](docs/roadmap/ENTITY_DATABASE_20261018.md).
The populated database is private; only code, synthetic tests and aggregate import
evidence belong in this public repository.

## Status semantics

Every artifact is tracked as:
- DESIGN
- IMPLEMENTED
- EXECUTED
- VERIFIED
- PRODUCTION

A spec is not implementation.
Code is not execution.
A successful run is not production.

## Source-of-truth policy

- GitHub: code, schemas, manifests, tests, reproducible run logs and audit artifacts.
- Notion: roadmap, phase status, decisions, risks and cross-chat progress.
- ChatGPT Library: legacy artifact migration source, not long-term source of truth.

## Cross-chat consolidation rule

Work performed in other PRISM/RIO chats must be mapped into one of the six phases above.

Before adding a new submilestone, check whether it can instead be represented as:
1. an existing phase checklist item,
2. an acceptance criterion,
3. or a module-level task.

Do not create a new milestone unless it is truly an independent development phase.

## Shared-System Operating Model

PRISM is operated as one shared system across chats.

### Single Source of Truth
- GitHub = code, schemas, manifests, tests, run logs, reproducible artifacts.
- Notion = 6-phase roadmap, progress, decisions, risks, cross-chat synchronization.
- ChatGPT Library = legacy migration source only.

### Shared Data Contract
- Reuse identical data keyed by race_id + source + available_at + content hash.
- Generate RAW -> NORMALIZED -> FEATURE once and share it with Prediction, M-DISC, VAL and M-PAPER.
- Use dependency-aware incremental reruns; do not rerun unaffected downstream components.
- Prediction, Market and Result snapshots are immutable/versioned.

### Shared Milestone Contract
- Every PRISM/RIO task from every chat maps to Phase A-F.
- B0-B11, VAL-0-6 and Paper Track remain subordinate tracks.
- Do not create duplicate milestones under new names for equivalent work.

### Cross-Chat Sync Contract
Before significant work, read the Notion roadmap and GitHub PRISM master when available.
After significant work, synchronize:
1. GitHub artifact/code,
2. Notion progress,
3. rationale/blockers.
Only then promote status in the master roadmap.

### State Contract
DESIGN -> IMPLEMENTED -> EXECUTED -> VERIFIED -> PRODUCTION.
A completion statement from another chat is promoted only after evidence is checked.


## Phase A worklog — 2026-10-07

Implemented governance artifacts:
- `docs/canon/PRISM_CANON.md`
- `docs/canon/SOURCE_PROVENANCE_REGISTRY.md`
- `docs/canon/A_PIPELINE.md`
- `schemas/artifact-manifest.schema.json`
- `schemas/execution-ledger.schema.json`
- `schemas/schedule-mutation.schema.json`
- `docs/roadmap/PHASE_A_ASSET_RECOVERY.md`
- `docs/decisions/PHASE_A_AI_PANEL_20261007.md`

Planning change: **A-Pipeline — Shared Data & Incremental Execution** was added as a Phase-A subtrack, not a new major milestone.

Remaining Phase-A blockers:
1. recover/rebuild January raw race/runner assets;
2. canonicalize AI Registry;
3. implement executable Collector/Cache/Dependency Runner;
4. run deterministic representative-race acceptance test;
5. complete Feature Coverage Census and temporal evidence ledger.

Phase A is not COMPLETE. The new contracts are IMPLEMENTED; the incremental runner has not yet been EXECUTED/VERIFIED.


## Phase A handoff — 2026-10-07

The foundation gate is closed. Added executable pipeline, deterministic cache test, AI registry, feature coverage census, and completion record.

Historical January raw-package recovery and strict point-in-time certification remain open work in Phase B/D. No missing raw asset is treated as recovered.

Next active work: Phase B B0 dataset reconstruction and reproducible baseline.


## Organization and M-DISC integration — 2026-10-08

- [Integration status and open work](docs/STATUS.md)
- [Directory responsibilities](docs/ORGANIZATION.md)
- [Reviewed artifact hashes](manifests/assets.json)
- Structural M-DISC source: `src/prism_mdisc/`
- Run synthetic verification: `cd prism && python3 scripts/verify.py`

The Phase A foundation handoff above is preserved. Historical asset debt belongs
to Phase B/D. Earlier percentages are estimates, not measured completion rates.
This integration adds a Phase C structural-audit module; real-race discussion,
semantic acceptance, learning integration and production release remain open.



## Phase B research evidence — 2026-10-08

See [recovery and B0 execution evidence](docs/roadmap/PHASE_B_EVIDENCE_20261008.md).
January raw archives have now been recovered from v0.9.12; canonical dataset
hashes match the recorded 1,354-race replay. An explicit B0-only ordinal ability
research baseline has run deterministically. These findings supersede earlier
NOT_RECOVERED statements only for the listed assets. Strict PIT, full model
ablation/calibration/market integration and Phase B completion remain open.



## Phase B experimental integration gate — 2026-10-18

The one-race engineering path now runs from structured observations through
normalization, five pace scenarios, probability calibration and lock, post-lock
Value, eight ticket types, fixed-100-yen portfolio selection and settlement.
83 synthetic tests pass; independent bundle replays are byte-identical.

See [acceptance scope and the eleven-domain mapping](docs/roadmap/PHASE_B_ENGINE_ACCEPTANCE_20261018.md)
and [the runbook](docs/ENGINE_RUNBOOK.md). This is **experimental engineering
acceptance only**, not completed trained specialist models, genuine historical
PIT certification, Full PRISM performance validation or production approval.
N-Value is an independent deterministic reference challenger, not a completed
trained persona model. Full model evaluation remains open in Phase D/C.

