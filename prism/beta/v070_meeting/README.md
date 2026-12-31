# v0.7 meeting integration candidate (not v0.7 release)
An API-free evidence and execution-receipt boundary. It does not launch
the remote agent itself. An existing interactive/Work runner claims jobs,
dispatches actual independent agents, receives their unmodified JSON and
completes jobs; no template conversation may count as an executed meeting.

1. Read a **frozen** v0.6.8 event with material_pack.py, bind card and optional
   specialist receipts. Create a pack outside the original event:
   `python material_pack.py --event-dir EVENT --roster ROSTER.json --out PACK.json`.
   Select a flexible subset of verified characters via --participants.
2. Create a separate queue: `python meeting_queue.py init QUEUE.sqlite --card EVENT/frozen/card.json --pack PACK.json --actor NAME --actor OTHER_NAME`.
3. `python meeting_queue.py claim QUEUE.sqlite --actor NAME`. Pass the
   assigned role/briefing, evidence references and run ID to the actual agent.
   Require exact answer JSON with text, disposition and claims (evidence_id,
   quote; exact string or canonical compact JSON). Observer supplies the actual
   agent session and origin. `python meeting_queue.py complete QUEUE.sqlite RUN_ID --answer ANSWER.json --session-id OBSERVED_SESSION --origin CHATGPT_AGENT`.
   Preserve answer bytes/SHA. Never pre-create a fake reply or postdate a claim.
4. `python meeting_queue.py enqueue QUEUE.sqlite --actor OTHER_NAME --reply-to TURN_ID`.
   Claim then deliver the real parent turn to another actor. No fixed argument
   count or disagreement requirement. Optional failure does not block the paper;
   stale leases allow retry. Record missing roles, do not invent evidence.
5. `python meeting_queue.py handoff QUEUE.sqlite --output NEW.json --select TURN_ID`.
   Read-only nonblocking output for editor. Editorial selection is separate from
   execution. Machine-checkable exact pointer facts are not semantic validation
   of prose; independent editor reviews meaning, missing facts, rights and layout.
6. `python meeting_queue.py export QUEUE.sqlite --meeting NEW_MEETING.json --receipts NEW_RECEIPTS.json --select TURN_ID`.
   `python actual_exchange_gate.py NEW_MEETING.json NEW_RECEIPTS.json EVENT/frozen/card.json`.
   Existing archive/forecast/ledger remain immutable. No real wagers, odds claims,
   autonomous weight changes, or automatic publication.
7. For observed historic manual agent exchanges, import_observed_exchange.py can
   supply a separate archive-only integrity receipt. It must not be described as
   having executed through the queue or as cryptographic proof of remote execution.

Actual dispatch and editorial publication remain host-coordinated, and the
daily pre-publication integration, full independent model/rating engines, video,
training and result review still need testing. A successful gate does not claim
that arbitrary natural-language prose is true. Unit tests:
`python -m unittest -v test_actual_exchange_gate test_meeting_queue`
Real-card material tests are kept with the private checkpoint (not a public fixture).
