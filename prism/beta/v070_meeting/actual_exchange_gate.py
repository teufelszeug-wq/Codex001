"""Fail-closed integrity gate for actual specialist exchange records.

Trust boundary: receipts must be supplied separately by the caller that actually
observed the agent invocation/response, never copied from the agent's own output.
Neither a receipt nor SHA256 proves that a remote agent executed. This gate checks
consistency, chronology, and explicitly quoted evidence; it cannot fact-check
unstructured prose. Publish facts via the validated claims, not the text field.
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone

class GateError(ValueError):
    pass

def fail(message):
    raise GateError(message)

def canonical_bytes(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        fail("non-canonical JSON: " + str(exc))

def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()

def timestamp(value):
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if d.tzinfo is None or "T" not in value:
            raise ValueError()
        return d.astimezone(timezone.utc)
    except (ValueError, AttributeError, TypeError):
        fail("timezone-qualified timestamp required")

def string(value, name):
    if not isinstance(value, str) or not value.strip():
        fail(f"{name}: nonempty string required")
    return value

def array(value, name):
    if not isinstance(value, list):
        fail(f"{name}: list required")
    return value

def unique_items(items, label):
    result = {}
    for item in array(items, label):
        if not isinstance(item, dict):
            fail(f"{label}: object required")
        i = string(item.get("id"), f"{label} id")
        if i in result:
            fail(f"{label}: duplicated id {i}")
        result[i] = item
    return result

def pointer_nodes(card, path):
    if not isinstance(path, str) or not path.startswith("/") or path == "/":
        fail("evidence: non-root JSON pointer required")
    nodes = [card]
    x = card
    for p in path[1:].split("/"):
        if re.search(r"~(?![01])", p):
            fail("invalid JSON pointer escape")
        p = p.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(x, list):
                if not re.fullmatch(r"0|[1-9][0-9]*", p):
                    fail("invalid array index")
                x = x[int(p)]
            elif isinstance(x, dict):
                x = x[p]
            else:
                fail("JSON pointer enters scalar")
        except (KeyError, IndexError):
            fail("evidence pointer missing from frozen card")
        nodes.append(x)
    return nodes

# Timestamp fields that refer to observations, not scheduled race times.
OBS_FIELDS = {"observed_at", "collected_at", "captured_at", "as_of", "available_at",
              "source_observed_at", "published_at", "data_cutoff"}
FORBIDDEN_FIELDS = {"target_results", "target_result", "target_post_race_fields",
                    "payouts", "target_payouts", "refunds", "target_odds", "odds",
                    "official_result", "result_available_at", "final_odds"}
HIST_FIELDS = {"past_runs", "historical_non_start_events", "historical_runs",
               "trial_facts", "historical_trials"}

def check_temporal(node, cutoff, path=()):
    if isinstance(node, list):
        for value in node:
            check_temporal(value, cutoff, path)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key in OBS_FIELDS and value is not None:
                if timestamp(value) > cutoff:
                    fail(f"post-cutoff source: {key}")
            if key in FORBIDDEN_FIELDS and value not in (None, [], {}):
                fail(f"forbidden target field: {key}")
            if key == "date" and any(x in HIST_FIELDS for x in path):
                if not isinstance(value, str):
                    fail("history date missing")
                try:
                    day = datetime.fromisoformat(value).date()
                except ValueError:
                    fail("invalid history date")
                # NAR/JRA local dates are JST, UTC midnight is not racing midnight.
                from datetime import timedelta
                if day >= (cutoff + timedelta(hours=9)).date():
                    # A date without time is not sufficient for a same-day fact.
                    fail("historical date not strictly before cutoff day")
            check_temporal(value, cutoff, path + (key,))

ALLOWED_ORIGINS = {"CHATGPT_AGENT", "WORK_AGENT"}
DISPOSITIONS = {"hold", "agree", "supplement", "question", "disagree", "revise", "present"}
PROSE_URL = re.compile(r"https?://[^\s<>\"'、。]+", re.I)

def validate_exchange(meeting, receipts, frozen_card_bytes):
    if not isinstance(meeting, dict) or meeting.get("schema") != "prism.actual_exchange.v1":
        fail("unsupported exchange schema")
    if not isinstance(receipts, dict):
        fail("separate observed receipts required")
    try:
        card = json.loads(frozen_card_bytes)
    except (TypeError, ValueError):
        fail("invalid frozen card JSON")
    if not isinstance(card, dict):
        fail("frozen card must be object")
    sha = hashlib.sha256(frozen_card_bytes).hexdigest()
    if meeting.get("card_sha256") != sha:
        fail("frozen card digest mismatch")
    cutoff = timestamp(meeting.get("cutoff"))
    post_time = timestamp(card.get("post_time"))
    if cutoff >= post_time:
        fail("source cutoff must precede scheduled race")
    check_temporal(card, cutoff)
    roster = array(meeting.get("roster"), "roster")
    if any(not isinstance(a, str) or not a.strip() for a in roster) or len(set(roster)) != len(roster):
        fail("invalid/flexible roster identities")
    roster = set(roster)
    evidence = unique_items(meeting.get("evidence"), "evidence")
    receipt_map = unique_items(receipts.get("receipts"), "receipt")
    turns = unique_items(meeting.get("turns"), "turn")
    if not turns:
        fail("no actual exchange turns")
    for i, e in evidence.items():
        if e.get("card_sha256") != sha or timestamp(e.get("observed_at")) > cutoff:
            fail(f"{i}: evidence source cutoff or card mismatch")
        nodes = pointer_nodes(card, e.get("pointer"))
        value = nodes[-1]
        if "payload" not in e or canonical_bytes(e["payload"]) != canonical_bytes(value):
            fail(f"{i}: payload differs from frozen card")
        if e.get("sha256") != digest(value):
            fail(f"{i}: evidence digest mismatch")
    seen_actor_runs, used_receipts, seen_turns = {}, set(), {}
    verified_claims = 0
    fact_rows = []
    allowed_urls = {s.get("url") for s in card.get("sources", []) if isinstance(s, dict)}
    for turn_id, t in turns.items():
        actor = string(t.get("actor"), "actor")
        run = string(t.get("run_id"), "run id")
        session = string(t.get("session_id"), "session id")
        if actor not in roster:
            fail("actor outside flexible roster")
        if run in seen_actor_runs and seen_actor_runs[run] != actor:
            fail("same-run role collision")
        seen_actor_runs[run] = actor
        receipt_id = string(t.get("receipt_id"), "receipt id")
        r = receipt_map.get(receipt_id)
        if r is None or receipt_id in used_receipts:
            fail("missing or reused observed agent receipt")
        used_receipts.add(receipt_id)
        if r.get("origin") not in ALLOWED_ORIGINS:
            fail("actual agent origin required (template-only forbidden)")
        if (r.get("actor"), r.get("run_id"), r.get("session_id"), r.get("card_sha256")) != (actor, run, session, sha):
            fail("receipt identity/card mismatch")
        if r.get("turn_sha256") != digest(t):
            fail("turn differs from observed receipt")
        received_at = timestamp(r.get("observed_at"))
        if received_at < cutoff:
            fail("receipt predates source cutoff")
        if received_at >= post_time:
            fail("receipt not pre-off")
        kind = t.get("kind")
        if kind == "presentation":
            if t.get("reply_to") is not None:
                fail("presentation cannot reply to prior turn")
        elif kind == "reply":
            parent = t.get("reply_to")
            if parent not in seen_turns or seen_turns[parent][0] == actor:
                fail("reply must reference an earlier different actor")
            if received_at < seen_turns[parent][1]:
                fail("reply predates parent turn")
        else:
            fail("unknown turn kind")
        if t.get("disposition") not in DISPOSITIONS:
            fail("unknown disposition")
        body = string(t.get("text"), "turn text")
        if t.get("outside_source_claims") or t.get("template_only"):
            fail("unsupported external claims or template-only output")
        for url in PROSE_URL.findall(body):
            if url.rstrip(".,;)") not in allowed_urls:
                fail("unregistered outside URL in turn text")
        claims = array(t.get("claims"), "claims")
        if not claims and t["disposition"] not in {"hold", "question", "agree"}:
            fail("substantive turn has no registered fact")
        for c in claims:
            if not isinstance(c, dict) or set(c) != {"evidence_id", "quote"}:
                fail("claim must contain only evidence_id and exact quote")
            e = evidence.get(c["evidence_id"])
            if e is None:
                fail("unregistered evidence id")
            payload = e["payload"]
            quote = payload if isinstance(payload, str) else canonical_bytes(payload).decode("utf-8")
            if c["quote"] != quote:
                fail("claim quote not supported by registered evidence")
            verified_claims += 1
            fact_rows.append({"turn_id": turn_id, "evidence_id": c["evidence_id"], "quote": quote})
        seen_turns[turn_id] = actor, received_at
    elected = array(meeting.get("editorial_selection"), "editorial selection")
    if any(not isinstance(i, str) or i not in turns for i in elected) or len(set(elected)) != len(elected):
        fail("editorial selection references absent/duplicate turn")
    return {"status": "PASS_RECEIPT_AND_EVIDENCE_CONSISTENCY",
            "card_sha256": sha, "turn_count": len(turns), "actor_count": len(set(a for a, _ in seen_turns.values())),
            "validated_claim_count": verified_claims,
            "selected_facts": [row for row in fact_rows if row["turn_id"] in elected],
            "missing_specialists": sorted(roster - set(a for a, _ in seen_turns.values())),
            "editorial_selection": elected, "unstructured_text_semantics_verified": False,
            "remote_agent_execution_cryptographically_verified": False,
            "publication_note": "Only selected_facts are machine-validated facts. Text needs independent editorial review."}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("meeting")
    p.add_argument("receipts")
    p.add_argument("frozen_card")
    a = p.parse_args()
    try:
        with open(a.meeting, encoding="utf-8") as f:
            m = json.load(f)
        with open(a.receipts, encoding="utf-8") as f:
            r = json.load(f)
        with open(a.frozen_card, "rb") as f:
            c = f.read()
        print(json.dumps(validate_exchange(m, r, c), ensure_ascii=False, indent=2))
    except (GateError, OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "REJECTED", "reason": str(exc)}, ensure_ascii=False))
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
