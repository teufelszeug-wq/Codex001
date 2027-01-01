# Meeting checkpoint (v0.7 candidate)
Create a new immutable ZIP after an observed presentation or a short batch of
replies, before starting the next batch. The SQLite backup captures a committed
state (including exact answer bytes, claims, leases, run IDs and transitions).
The manifest binds the card, pack, identity and semantic queue state. Archive
storage and its independent SHA-256 must be recorded externally.

    python meeting_checkpoint_v070.py create path/to/queue.sqlite NEW.zip
    python meeting_checkpoint_v070.py restore NEW.zip VERIFIED_SHA NEW.sqlite

Use a new restoration path and verify the outer SHA against the previously
recorded external checkpoint. Reopen the restored queue; claim/inspect handle
expired leases, and completed jobs must not be dispatched again. If an actual
agent response was not committed before disconnect, the queue cannot assert
that it finished. Do not invent a receipt. The existing editorial fallback
still applies. This does not dispatch agents or authorize publication.
