"""Append-only feedback from saved forecasts and official 100-yen settlement.

This store can coexist with prism_records tables. It never resolves horse or
jockey identities using names, authenticates a remote source, invents missing
probabilities, or rewrites a saved forecast. Supplied source URLs and links are
validated; the existing official collector/settler remains the source boundary.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import errno
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from urllib.parse import urlsplit


SCHEMA = """
CREATE TABLE IF NOT EXISTS lf_feedback (
 id TEXT PRIMARY KEY, race_id TEXT NOT NULL, forecast_hash TEXT NOT NULL,
 result_hash TEXT NOT NULL, input_hash TEXT NOT NULL,
 forecast_saved_at TEXT NOT NULL, off_at TEXT NOT NULL, result_published_at TEXT,
 recorded_at TEXT NOT NULL, eligible_at TEXT,
 condition_json TEXT NOT NULL, payload_json TEXT NOT NULL,
 UNIQUE(race_id, forecast_hash, result_hash));
CREATE TABLE IF NOT EXISTS lf_agent_reviews (
 feedback_id TEXT NOT NULL REFERENCES lf_feedback(id), agent_id TEXT NOT NULL,
 payload_json TEXT NOT NULL, PRIMARY KEY(feedback_id,agent_id));
CREATE TABLE IF NOT EXISTS lf_input_originals (
 feedback_id TEXT PRIMARY KEY REFERENCES lf_feedback(id), originals_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lf_entity_reviews (
 feedback_id TEXT NOT NULL REFERENCES lf_feedback(id), agent_id TEXT NOT NULL,
 subject_type TEXT NOT NULL, source_identity TEXT NOT NULL,
 payload_json TEXT NOT NULL,
 PRIMARY KEY(feedback_id,agent_id,subject_type,source_identity));
CREATE TABLE IF NOT EXISTS lf_calibration_candidates (
 id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, created_at TEXT NOT NULL,
 adopted INTEGER NOT NULL CHECK(adopted IN (0,1)), payload_json TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lf_feedback_time ON lf_feedback(eligible_at,race_id);
CREATE INDEX IF NOT EXISTS lf_agent_history ON lf_agent_reviews(agent_id,feedback_id);
CREATE INDEX IF NOT EXISTS lf_entity_history ON lf_entity_reviews(subject_type,source_identity);
CREATE TRIGGER IF NOT EXISTS lf_feedback_no_update BEFORE UPDATE ON lf_feedback
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_feedback_no_delete BEFORE DELETE ON lf_feedback
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_agent_no_update BEFORE UPDATE ON lf_agent_reviews
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_agent_no_delete BEFORE DELETE ON lf_agent_reviews
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_originals_no_update BEFORE UPDATE ON lf_input_originals
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_originals_no_delete BEFORE DELETE ON lf_input_originals
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_entity_no_update BEFORE UPDATE ON lf_entity_reviews
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_entity_no_delete BEFORE DELETE ON lf_entity_reviews
BEGIN SELECT RAISE(ABORT,'feedback originals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_candidate_no_update BEFORE UPDATE ON lf_calibration_candidates
BEGIN SELECT RAISE(ABORT,'learning candidates are immutable'); END;
CREATE TRIGGER IF NOT EXISTS lf_candidate_no_delete BEFORE DELETE ON lf_calibration_candidates
BEGIN SELECT RAISE(ABORT,'learning candidates are immutable'); END;
"""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def _time(value, field):
    if not isinstance(value, str):
        raise ValueError(field + " requires an offset-aware timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(field + " requires an offset-aware timestamp") from error
    if result.tzinfo is None:
        raise ValueError(field + " requires an offset-aware timestamp")
    return result


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(field + " is required")
    return value


def _hash(value, field):
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(field + " requires a SHA256")
    return value


@contextmanager
def _connect(path, read_only=False):
    if read_only:
        target = Path(path).resolve().as_uri() + "?mode=ro"
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        target = str(path)
    connection = sqlite3.connect(target, uri=read_only)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        if not read_only:
            connection.executescript(SCHEMA)
        with connection:
            yield connection
    finally:
        connection.close()


class FeedbackStorageAdmissionError(ValueError):
    """A new feedback write was deferred; existing originals remain usable."""

    def __init__(self, decision):
        self.decision = decision
        if decision.get("failure_basis") in {"unexpected_sqlite_full", "unexpected_filesystem_full"}:
            failure = "SQLite" if decision["failure_basis"] == "unexpected_sqlite_full" else "filesystem"
            message = (f"feedback database write deferred: unexpected {failure} full after estimated admission; "
                       "partial database may exist")
        else:
            message = ("feedback database write deferred: "
                       f"{decision['free_bytes']} free bytes < {decision['required_free_bytes']} "
                       "estimated payload, journal allowance, and reserve bytes")
        super().__init__(message)


def _storage_integer(value, field):
    if type(value) is not int or value < 0:
        raise ValueError(field + " must be a nonnegative integer decimal byte count")
    return value


def assess_feedback_storage(db_path, payload_bytes, *, reserve_bytes=20_000_000):
    """Estimate a new insert's space, without opening or creating a database.

    Count actual UTF-8 SQL string payloads, double them for an estimated page/
    index cost, round to4096 bytes, and allow another1M for working/journal
    overhead. This is not a reservation or a guarantee of a later SQLite write.
    The caller supplies the common configured reserve; the standalone default
    is20M. Forecast admission and read-only feedback access are separate.
    """
    payload_bytes = _storage_integer(payload_bytes, "payload_bytes")
    reserve_bytes = _storage_integer(reserve_bytes, "reserve_bytes")
    # SQLite follows a database-file symlink, so measure its actual target's
    # volume rather than the directory containing the link.
    probe = Path(db_path).expanduser().resolve(strict=False).parent
    while not probe.is_dir():
        if probe.parent == probe:
            raise ValueError("no existing directory for feedback storage probe")
        probe = probe.parent
    estimate = ((2 * payload_bytes + 4095) // 4096) * 4096
    required = reserve_bytes + estimate + 1_000_000
    free = shutil.disk_usage(probe).free
    return {"schema": "prism.feedback_storage_admission/v1",
            "stage": "feedback_database_write",
            "status": "ADMITTED" if free >= required else "DEFERRED_INSUFFICIENT_STORAGE",
            "admitted": free >= required, "observed_at": datetime.now(timezone.utc).isoformat(),
            "probe_directory": str(probe), "free_bytes": free,
            "required_free_bytes": required, "reserve_bytes": reserve_bytes,
            "payload_bytes": payload_bytes, "estimated_payload_page_bytes": estimate,
            "estimated_page_bytes": 4096, "overhead_allowance_bytes": 1_000_000,
            "bytes_unit": "decimal_bytes", "estimate_only": True,
            "space_reserved": False, "success_guaranteed": False}


def _existing_feedback(db_path, feedback_id, input_hash):
    if not Path(db_path).is_file():
        return None
    try:
        with _connect(db_path, read_only=True) as connection:
            old = connection.execute("SELECT input_hash,payload_json FROM lf_feedback WHERE id=?",
                                     (feedback_id,)).fetchone()
    except sqlite3.OperationalError as error:
        # A valid database can contain other PRISM tables but no feedback yet.
        # Corruption, locking and all other SQLite errors stay ordinary errors.
        if str(error) != "no such table: lf_feedback":
            raise
        return None
    if old:
        if old["input_hash"] != input_hash:
            raise ValueError("same original identity has changed content; preserve originals and use a correction version")
        return {**json.loads(old["payload_json"]), "created": False}
    return None


def _source(url):
    parts = urlsplit(_text(url, "official_source"))
    allowed = ((parts.hostname in {"jra.go.jp", "www.jra.go.jp"} and parts.path == "/JRADB/accessS.html") or
               (parts.hostname == "www.keiba.go.jp" and parts.path == "/KeibaWeb/TodayRaceInfo/RaceMarkTable"))
    if parts.scheme != "https" or parts.username or parts.password or parts.port or not allowed:
        raise ValueError("official JRA/NAR result URL required")


def _ticket_key(kind, numbers):
    kind = "FRAME" if kind == "FRAME_QUINELLA" else kind
    lengths = {"WIN": 1, "PLACE": 1, "QUINELLA": 2, "WIDE": 2, "EXACTA": 2, "TRIO": 3, "TRIFECTA": 3, "FRAME": 2}
    if (kind not in lengths or not isinstance(numbers, list) or len(numbers) != lengths[kind] or
            any(type(n) is not int or n <= 0 or kind == "FRAME" and n > 8 for n in numbers) or
            kind != "FRAME" and len(set(numbers)) != len(numbers)):
        raise ValueError("invalid horse-number or frame ticket")
    return kind, tuple(sorted(numbers) if kind in {"FRAME", "QUINELLA", "WIDE", "TRIO"} else numbers)


def _row_ticket_key(row):
    frame = row.get("type") in {"FRAME", "FRAME_QUINELLA"}
    if ("horse_nos" if frame else "frame_nos") in row:
        raise ValueError("frame and horse numbers must be distinct")
    return _ticket_key(row.get("type"), row.get("frame_nos" if frame else "horse_nos"))


def _probabilities(record, numbers, field_changed):
    supplied = record.get("applied_win_probabilities", record.get("win_probabilities"))
    if supplied is None:
        return None, "WIN_PROBABILITIES_NOT_RECORDED"
    if field_changed:
        return None, "FIELD_CHANGED_AFTER_FORECAST"
    if (not isinstance(supplied, dict) or set(supplied) != {str(n) for n in numbers} or
            any(type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1 for p in supplied.values()) or
            abs(sum(supplied.values()) - 1) > 1e-8):
        raise ValueError("win_probabilities must cover the saved field and sum to one")
    return supplied, None


def _verify_probability_provenance(forecast, card):
    """Re-use prospective verifiers before admitting baseline learning evidence.

    This checks saved application evidence; it never learns from this result or
    retrofits an application onto an existing forecast.
    """
    records = [r for r in forecast.get("records", []) if "probability_model" in r or
               "applied_win_probabilities" in r or "local_calibration" in r]
    if not records:
        return {}
    operations = Path(__file__).resolve().parents[1] / "operations"
    module = (operations / "local_calibrated_probabilities.mjs").as_uri()
    baseline_module = (operations / "local_win_probabilities.mjs").as_uri()
    program = ("import {readFileSync} from 'node:fs'; import {verifyAppliedLocalCalibration} from " +
               json.dumps(module) + "; import {verifyLocalWinProbabilities} from " + json.dumps(baseline_module) +
               "; const x=JSON.parse(readFileSync(0,'utf8'));const context={raceId:x.forecast.race_id,"
               "offAt:x.forecast.off_at,runners:x.forecast.runners,savedAt:x.forecast.saved_at,"
               "card:x.card??undefined};"
               "if(!x.records.every(r=>verifyAppliedLocalCalibration(r,context)))process.exit(2);"
               "process.stdout.write(JSON.stringify(Object.fromEntries(x.records.map(r=>"
               "[r.forecaster_id,verifyLocalWinProbabilities(r,context)]))));")
    try:
        check = subprocess.run(["node", "--input-type=module", "-e", program],
            # Program hashes seal the original JSON order. Canonical DB/event
            # hashes remain sorted, but the replay transport must preserve it.
            input=json.dumps({"records": records, "forecast": forecast, "card": card}, ensure_ascii=False),
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("local probability provenance verifier unavailable") from error
    if check.returncode:
        raise ValueError("saved applied calibration failed provenance verification")
    return json.loads(check.stdout)


def _scores(probabilities, winners):
    mass = 1 / len(winners)
    labels = {n: mass if int(n) in winners else 0.0 for n in probabilities}
    return {"brier_score": sum((p - labels[n]) ** 2 for n, p in probabilities.items()),
            "log_loss": -sum(labels[n] * math.log(max(p, 1e-15)) for n, p in probabilities.items()),
            "log_loss_probability_floor": 1e-15}


def ingest_feedback(db_path, forecast, result, settlement, *, recorded_at, card=None,
                    reserve_bytes=20_000_000):
    """Append a verified-input review; exact replays do not create another event.

    An observed collection time is a conservative result-availability boundary,
    not proof of the official publication time. Unknown availability is kept
    descriptive only. `recorded_at` is a further learning-availability boundary.
    """
    reserve_bytes = _storage_integer(reserve_bytes, "reserve_bytes")
    recorded = _time(recorded_at, "recorded_at")
    race_id = _text(forecast.get("race_id"), "race_id")
    forecast_hash = _hash(forecast.get("content_sha256"), "forecast hash")
    result_hash = _hash(result.get("source_sha256"), "result source hash")
    normalization = result.get("normalization_version", 1)
    if type(normalization) is not int or normalization not in (1, 2):
        raise ValueError("unsupported official result normalization version")
    # Keep legacy IDs/rows intact. New normalized derivatives have distinct DB
    # identities while payload.result_source_sha256 remains the actual raw SHA.
    result_identity = result_hash if normalization == 1 else digest([result_hash, "normalization", normalization])
    saved = _time(forecast.get("saved_at"), "forecast saved_at")
    off = _time(forecast.get("off_at"), "off_at")
    if forecast.get("schema") != "prism.forecast_history/v1" or saved >= off or recorded < off:
        raise ValueError("saved pre-off forecast and post-off feedback required")
    if result.get("schema") != "prism.official_result/v1" or result.get("race_id") != race_id:
        raise ValueError("official result race identity mismatch")
    _source(result.get("official_source"))
    published_at = result.get("published_at")
    published = _time(published_at, "result published_at") if published_at is not None else None
    if published is not None and (published < off or published > recorded):
        raise ValueError("result availability must follow off and not exceed feedback time")
    settled = _time(settlement.get("settled_at"), "settled_at")
    if (settlement.get("schema") != "prism.official_settlement/v1" or settlement.get("race_id") != race_id or
            settlement.get("forecast_sha256") != forecast_hash or
            settlement.get("official_result_source_sha256") != result_hash or
            settlement.get("official_source") != result["official_source"] or
            settlement.get("result_published_at") != published_at or
            settlement.get("result_normalization_version", 1) != normalization or
            settled < off or settled > recorded or (published is not None and settled < published)):
        raise ValueError("settlement must bind these forecast/result originals and timestamps")
    runners = forecast.get("runners", [])
    if not runners or any(type(r.get("horse_no")) is not int or not r.get("horse_name") for r in runners):
        raise ValueError("saved runner identities required")
    by_number = {r["horse_no"]: r for r in runners}
    finishers = result.get("finishers", [])
    by_finish = {r["horse_no"]: r for r in finishers}
    refunded = set(result.get("refunded_horse_nos", []))
    if (len(by_number) != len(runners) or len(by_finish) != len(finishers) or
            any(by_finish.get(n, {}).get("horse_name") != r["horse_name"] for n, r in by_number.items()) or
            set(by_finish) - set(by_number) - refunded):
        raise ValueError("official result runner identities do not match saved forecast")
    winners = {n for n, r in by_finish.items() if r.get("finish") == 1}
    if not winners or not winners <= set(by_number) or winners & refunded:
        raise ValueError("valid official first-place finishers required")
    if card and card.get("race_id") != race_id:
        raise ValueError("racecard identity mismatch")
    card_runners = {r["horse_no"]: r for r in (card or {}).get("active_runners", (card or {}).get("runners", []))}
    frames, active_frames = {}, {}
    frame_by_number = {}
    for n, horse in by_number.items():
        saved_frame = horse.get("frame_no", card_runners.get(n, {}).get("frame_no"))
        official_frame = by_finish.get(n, {}).get("frame_no")
        if saved_frame is not None and official_frame is not None and saved_frame != official_frame:
            raise ValueError("official frame identity differs from saved racecard")
        frame = saved_frame if saved_frame is not None else official_frame
        if frame is not None:
            if type(frame) is not int or not 1 <= frame <= 8:
                raise ValueError("invalid official frame identity")
            frame_by_number[n] = frame
            frames[frame] = frames.get(frame, 0) + 1
            if n not in refunded:
                active_frames[frame] = active_frames.get(frame, 0) + 1

    def check_frame(numbers, *, active=False):
        counts = active_frames if active else frames
        return (len(frame_by_number) == len(by_number) and all(n in counts for n in numbers) and
                (numbers[0] != numbers[1] or counts.get(numbers[0], 0) >= 2))

    payouts = {}
    for payout in result.get("payouts", []):
        key = _row_ticket_key(payout)
        kind, numbers = key
        if kind == "FRAME" and not check_frame(numbers, active=True):
            raise ValueError("official frame payout refers to unavailable starting frame")
        if kind != "FRAME" and not set(numbers) <= set(by_finish) - refunded:
            raise ValueError("official payout refers to unknown or refunded runner")
        amount = payout.get("payout_per_100_yen")
        if key in payouts or type(amount) is not int or amount <= 0:
            raise ValueError("invalid or duplicate official payout")
        payouts[key] = amount
    if {numbers[0] for kind, numbers in payouts if kind == "WIN"} != winners:
        raise ValueError("official win payouts must match all first-place finishers")
    refund_rows = result.get("refunds", [])
    refunds = {_row_ticket_key(t) for t in refund_rows}
    if len(refunds) != len(refund_rows) or refunds & set(payouts):
        raise ValueError("duplicate refund or conflicting payout/refund")
    complete = {"FRAME" if kind == "FRAME_QUINELLA" else kind for kind in result.get("complete_payout_types", [])}
    summaries = {s["forecaster_id"]: s for s in settlement.get("summary", [])}
    records = forecast.get("records", [])
    if (not records or len(summaries) != len(settlement.get("summary", [])) or
            len({r.get("forecaster_id") for r in records}) != len(records) or
            set(summaries) != {r.get("forecaster_id") for r in records}):
        raise ValueError("settlement forecaster coverage mismatch")
    if card and card.get("race_id") != race_id:
        raise ValueError("racecard identity mismatch")
    conditions = {"venue": (card or {}).get("venue"), "surface": (card or {}).get("course", {}).get("surface"),
                  "distance_m": (card or {}).get("course", {}).get("distance_m"),
                  "authority": (card or {}).get("authority")}
    card_runners = {r["horse_no"]: r for r in (card or {}).get("active_runners", (card or {}).get("runners", []))}
    provenance = _verify_probability_provenance(forecast, card)
    reviews, entity_reviews = [], []
    for record in records:
        agent = _text(record.get("forecaster_id"), "forecaster_id")
        summary = summaries[agent]
        stake, paid, returned, hits = 0, 0, 0, 0
        ticket_reviews = []
        for ticket in record.get("tickets", []):
            key = _row_ticket_key(ticket)
            kind, numbers = key
            if (ticket.get("stake_yen") != 100 or type(ticket.get("stake_yen")) is not int or
                    kind == "FRAME" and not check_frame(numbers) or kind != "FRAME" and not set(numbers) <= set(by_number)):
                raise ValueError("feedback requires fixed 100-yen saved tickets and official frame identities")
            unavailable = not check_frame(numbers, active=True) if kind == "FRAME" else bool(set(numbers) & refunded)
            is_refund = unavailable or key in refunds
            if is_refund and key in payouts:
                raise ValueError("conflicting official payout and scratch refund")
            if not is_refund and key not in payouts and result.get("complete_payouts") is not True and kind not in complete:
                raise ValueError("official payout coverage incomplete")
            payment = 100 if is_refund else payouts.get(key, 0)
            stake += 100; paid += payment; returned += 100 if is_refund else 0
            hits += int(not is_refund and payment > 0)
            ticket_reviews.append({**ticket, "refunded": is_refund, "payout_yen": payment})
        if (summary.get("stake_yen"), summary.get("payout_yen"), summary.get("profit_yen")) != (stake, paid, paid - stake):
            raise ValueError("settlement disagrees with fixed 100-yen official recalculation")
        probabilities, missing = _probabilities(record, by_number, bool(refunded & set(by_number)))
        metrics = _scores(probabilities, winners) if probabilities else {"brier_score": None, "log_loss": None}
        picks = record.get("picks", [])
        if not isinstance(picks, list) or any(p.get("horse_no") not in by_number for p in picks):
            raise ValueError("picks must refer to saved runners")
        top = picks[0]["horse_no"] if picks else None
        review = {"agent_id": agent, "execution_id": record.get("execution_id"),
                  "execution": record.get("execution", {}), "mode": record.get("mode"),
                  "stake_yen": stake, "payout_yen": paid, "profit_yen": paid - stake,
                  "refund_yen": returned, "effective_stake_yen": stake - returned,
                  "roi_percent": 100 * paid / stake if stake else None,
                  "hit_tickets": hits, "effective_tickets": (stake - returned) // 100,
                  "top_pick": top, "top_pick_won": top in winners if top is not None else None,
                  "tickets": ticket_reviews, "win_probabilities": probabilities,
                  "probability_model": record.get("probability_model"),
                  "probability_provenance_verified": provenance.get(agent, False),
                  "baseline_win_probabilities": record.get("win_probabilities"),
                  "local_calibration": record.get("local_calibration"),
                  "probability_scoring_source": "APPLIED_VALIDATED_CALIBRATION" if "applied_win_probabilities" in record else "RECORDED_BASELINE",
                  "result_time_basis": result.get("published_at_basis", "LEGACY_RECORDED_TIMESTAMP"),
                  "actual_result_publication_time": result.get("actual_publication_time"),
                  "result_observed_at": result.get("observed_at"), "result_available_at": published_at,
                  "runner_identities": [{"horse_no": n, "horse_id": card_runners.get(n, h).get("horse_id"), "horse_name": h["horse_name"]} for n, h in by_number.items()],
                  "metrics": metrics, "metrics_unavailable_reason": missing,
                  "winner_horse_nos": sorted(winners), "conditions": conditions,
                  "reflection": "根拠と実着順を比較し、改善候補を蓄積。単一レースで重みを変更しない。",
                  "learning_status": "REVIEW_RECORDED_NOT_AUTOMATICALLY_ADOPTED"}
        reviews.append(review)
        for number, horse in by_number.items():
            source = card_runners.get(number, horse)
            authority = (card or {}).get("authority") or race_id.split("-")[1]
            horse_identity = (f"official:{authority}:" + str(source["horse_id"])) if source.get("horse_id") else f"race-entry:{race_id}:{number}"
            opinion = next((d for d in record.get("diagnoses", []) if d.get("horse_no") == number), {})
            entry = {"race_id": race_id, "horse_no": number, "horse_name": horse["horse_name"],
                     "finish": by_finish[number].get("finish"), "status": by_finish[number].get("status"),
                     "score": opinion.get("score"), "reason": opinion.get("reason"),
                     "mark": next((p.get("mark") for p in picks if p.get("horse_no") == number), None)}
            entity_reviews.append((agent, "HORSE", horse_identity, entry))
            if source.get("jockey_id"):
                entity_reviews.append((agent, "JOCKEY", f"official:{authority}:" + str(source["jockey_id"]),
                                       {**entry, "jockey_name": source.get("jockey_name"),
                                        "claim_scope": "RELATED_HORSE_RESULT_NOT_ISOLATED_RIDER_SKILL"}))
    input_hash = digest({"forecast": forecast, "result": result, "settlement": settlement, "card": card})
    feedback_id = "feedback_" + digest([race_id, forecast_hash, result_identity])
    payload = {"schema": "prism.local_feedback/v1", "id": feedback_id, "race_id": race_id,
               "forecast_sha256": forecast_hash, "result_source_sha256": result_hash,
               "result_normalization_version": normalization, "result_identity_sha256": result_identity,
               "official_source": result["official_source"], "result_published_at": published_at,
               "result_time_basis": result.get("published_at_basis", "LEGACY_RECORDED_TIMESTAMP"),
               "actual_result_publication_time": result.get("actual_publication_time"),
               "result_observed_at": result.get("observed_at"), "result_available_at": published_at,
               "recorded_at": recorded_at, "forecaster_count": len(reviews), "entity_review_count": len(entity_reviews),
               "available_for_learning": published is not None, "source_authenticity_verified": False,
               "unavailable_reason": None if published is not None else "RESULT_PUBLICATION_TIME_UNKNOWN"}
    old = _existing_feedback(db_path, feedback_id, input_hash)
    if old is not None:
        return old
    feedback_values = (feedback_id, race_id, forecast_hash, result_identity, input_hash, forecast["saved_at"],
                       forecast["off_at"], published_at, recorded_at, recorded_at if published else None,
                       encode(conditions), encode(payload))
    original_values = (feedback_id, json.dumps({"forecast": forecast, "result": result,
                       "settlement": settlement, "card": card}, ensure_ascii=False))
    agent_values = [(feedback_id, r["agent_id"], encode(r)) for r in reviews]
    entity_values = [(feedback_id, a, k, i, encode(r)) for a, k, i, r in entity_reviews]
    payload_bytes = sum(len(value.encode("utf-8"))
                        for row in (feedback_values, original_values, *agent_values, *entity_values)
                        for value in row if isinstance(value, str))
    decision = assess_feedback_storage(db_path, payload_bytes, reserve_bytes=reserve_bytes)
    if not decision["admitted"]:
        raise FeedbackStorageAdmissionError(decision)
    try:
        with _connect(db_path) as connection:
            old = connection.execute("SELECT input_hash,payload_json FROM lf_feedback WHERE id=?", (feedback_id,)).fetchone()
            if old:
                if old["input_hash"] != input_hash:
                    raise ValueError("same original identity has changed content; preserve originals and use a correction version")
                return {**json.loads(old["payload_json"]), "created": False}
            connection.execute("INSERT INTO lf_feedback VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", feedback_values)
            connection.execute("INSERT INTO lf_input_originals VALUES(?,?)", original_values)
            connection.executemany("INSERT INTO lf_agent_reviews VALUES(?,?,?)", agent_values)
            connection.executemany("INSERT INTO lf_entity_reviews VALUES(?,?,?,?,?)", entity_values)
    except sqlite3.OperationalError as error:
        if getattr(error, "sqlite_errorcode", None) != sqlite3.SQLITE_FULL:
            raise
        # The connection context has rolled back/closed. Keep a new schema or
        # other partial files: an estimate never promised a successful write.
        raise FeedbackStorageAdmissionError({**decision,
            "status": "DEFERRED_INSUFFICIENT_STORAGE", "admitted": False,
            "initial_admission_status": decision["status"],
            "failure_basis": "unexpected_sqlite_full",
            "partial_database_may_exist": True,
            "sqlite_errorcode": sqlite3.SQLITE_FULL}) from error
    return {**payload, "created": True}


def _eligible_rows(connection, as_of, current_race_id=None, agent_id=None):
    cutoff = _time(as_of, "as_of")
    rows = connection.execute("SELECT f.*,f.rowid AS ingestion_order,a.agent_id,a.payload_json AS review_json FROM lf_feedback f "
                              "JOIN lf_agent_reviews a ON a.feedback_id=f.id ORDER BY f.off_at,f.recorded_at,f.id").fetchall()
    latest = {}
    for row in rows:
        if (row["race_id"] == current_race_id or row["eligible_at"] is None or
                _time(row["eligible_at"], "eligible_at") > cutoff or
                (agent_id is not None and row["agent_id"] != agent_id)):
            continue
        key = row["race_id"], row["agent_id"]
        old = latest.get(key)
        def order(value):
            return (_time(value["forecast_saved_at"], "saved_at"), _time(value["result_published_at"], "published_at"),
                    _time(value["recorded_at"], "recorded_at"), value["ingestion_order"])
        if old is None or order(row) > order(old):
            latest[key] = row
    return sorted(latest.values(), key=lambda r: (_time(r["off_at"], "off_at"), r["race_id"], r["agent_id"]))


def read_feedback_context(db_path, *, as_of, current_race_id=None, forecaster_id=None):
    """Read only previously available latest corrections; no same-race feedback."""
    cutoff = _time(as_of, "as_of")
    with _connect(db_path, read_only=True) as connection:
        rows = _eligible_rows(connection, as_of, current_race_id, forecaster_id)
        groups, reviews = {}, []
        for row in rows:
            review = json.loads(row["review_json"])
            reviews.append({"feedback_id": row["id"], "race_id": row["race_id"], "available_at": row["eligible_at"],
                "forecast_saved_at": row["forecast_saved_at"], "off_at": row["off_at"],
                "forecast_sha256": row["forecast_hash"], "result_source_sha256": json.loads(row["payload_json"]).get("result_source_sha256", row["result_hash"]), **review})
            key = row["agent_id"] + ":" + row["condition_json"]
            group = groups.setdefault(key, {"agent_id": row["agent_id"], "conditions": json.loads(row["condition_json"]),
                                            "races": 0, "stake_yen": 0, "payout_yen": 0, "profit_yen": 0,
                                            "hit_tickets": 0, "effective_tickets": 0, "probability_races": 0,
                                            "brier_sum": 0.0, "log_loss_sum": 0.0, "calibration_bins": {}})
            group["races"] += 1
            for key2 in ("stake_yen", "payout_yen", "profit_yen", "hit_tickets", "effective_tickets"):
                group[key2] += review[key2]
            if review["metrics"]["brier_score"] is not None:
                group["probability_races"] += 1
                group["brier_sum"] += review["metrics"]["brier_score"]
                group["log_loss_sum"] += review["metrics"]["log_loss"]
                winner_mass = 1 / len(review["winner_horse_nos"])
                for number, probability in review["win_probabilities"].items():
                    bucket = min(9, int(probability * 10))
                    item = group["calibration_bins"].setdefault(bucket, {"bin": bucket, "observations": 0,
                        "probability_sum": 0.0, "outcome_sum": 0.0})
                    item["observations"] += 1
                    item["probability_sum"] += probability
                    item["outcome_sum"] += winner_mass if int(number) in review["winner_horse_nos"] else 0
        for group in groups.values():
            n = group["probability_races"]
            group["brier_score"] = group.pop("brier_sum") / n if n else None
            group["log_loss"] = group.pop("log_loss_sum") / n if n else None
            group["roi_percent"] = group["payout_yen"] / group["stake_yen"] * 100 if group["stake_yen"] else None
            group["hit_rate"] = group["hit_tickets"] / group["effective_tickets"] if group["effective_tickets"] else None
            bins = sorted(group["calibration_bins"].values(), key=lambda b: b["bin"])
            group["calibration_bins"] = [{"bin": b["bin"], "observations": b["observations"],
                "mean_predicted_probability": b["probability_sum"] / b["observations"],
                "observed_frequency": b["outcome_sum"] / b["observations"]} for b in bins]
        candidates = {}
        for row in connection.execute("SELECT payload_json FROM lf_calibration_candidates WHERE adopted=1 ORDER BY created_at,id"):
            candidate = json.loads(row["payload_json"])
            if (_time(candidate["created_at"], "candidate created_at") <= cutoff and
                    current_race_id not in candidate["race_ids"] and
                    (forecaster_id is None or candidate["agent_id"] == forecaster_id)):
                # Keep one latest candidate per exact cohort, so training for
                # another surface/model cannot hide the applicable one.
                key = (candidate["agent_id"], digest(candidate.get("target_scope")))
                old = candidates.get(key)
                if old is None or _time(candidate["created_at"], "created_at") > _time(old["created_at"], "created_at"):
                    candidates[key] = candidate
    return {"schema": "prism.local_feedback_context/v1", "as_of": as_of, "current_race_id": current_race_id,
            "reviews": reviews, "condition_performance": list(groups.values()),
            "validated_calibration_candidates": list(candidates.values()),
            "policy": "Only available prior-race records; descriptive review is not automatic adoption."}


def _temperature(probabilities, temperature):
    weights = {n: math.exp(math.log(max(p, 1e-15)) / temperature) for n, p in probabilities.items()}
    total = sum(weights.values())
    return {n: p / total for n, p in weights.items()}


def read_entity_feedback(db_path, *, subject_type, source_identity, as_of, current_race_id=None, forecaster_id=None):
    """Read an exact source identity's prior opinions, without name matching."""
    if subject_type not in {"HORSE", "JOCKEY"}:
        raise ValueError("HORSE or JOCKEY subject required")
    _text(source_identity, "source_identity")
    with _connect(db_path, read_only=True) as connection:
        eligible = {(r["id"], r["agent_id"]): r for r in _eligible_rows(connection, as_of, current_race_id, forecaster_id)}
        rows = []
        for row in connection.execute("SELECT * FROM lf_entity_reviews WHERE subject_type=? AND source_identity=?",
                                      (subject_type, source_identity)):
            event = eligible.get((row["feedback_id"], row["agent_id"]))
            if event is not None:
                rows.append({"feedback_id": row["feedback_id"], "agent_id": row["agent_id"],
                    "available_at": event["eligible_at"], **json.loads(row["payload_json"])})
    return {"schema": "prism.local_entity_feedback/v1", "subject_type": subject_type,
            "source_identity": source_identity, "as_of": as_of, "current_race_id": current_race_id,
            "reviews": sorted(rows, key=lambda row: (_time(row["available_at"], "available_at"), row["feedback_id"], row["agent_id"]))}


def calibration_scope(review):
    model = review.get("probability_model") or {}
    execution = review.get("execution") or {}
    return {"conditions": review.get("conditions"),
            "probability_model": {k: model.get(k) for k in ("schema", "model_id", "model_version", "implementation_sha256", "parameters")},
            "source_program": {k: execution.get(k) for k in ("provider", "method", "program_id", "program_version", "implementation_sha256")}}


def _application_scope(scope, history):
    conditions = scope["conditions"] or {}
    model, program = scope["probability_model"], scope["source_program"]
    return (set(conditions) == {"authority", "venue", "surface", "distance_m"} and
            all(conditions.get(k) is not None for k in conditions) and
            all(model.get(k) for k in ("schema", "model_id", "model_version", "implementation_sha256", "parameters")) and
            all(program.get(k) for k in program) and program["provider"] == "local_program" and
            all(row["probability_provenance_verified"] is True and row["runner_identities"] and
                all(r.get("horse_id") for r in row["runner_identities"]) for row in history))


def _history_row(row, review):
    return {"feedback_id": row["id"], "race_id": row["race_id"], "available_at": row["eligible_at"],
            "forecast_saved_at": row["forecast_saved_at"], "off_at": row["off_at"],
            "forecast_sha256": row["forecast_hash"], "result_source_sha256": json.loads(row["payload_json"]).get("result_source_sha256", row["result_hash"]),
            "probabilities": review.get("baseline_win_probabilities", review["win_probabilities"]),
            "probability_provenance_verified": review.get("probability_provenance_verified", False),
            "winner_horse_nos": review["winner_horse_nos"], "runner_identities": review.get("runner_identities", []),
            "target_scope": calibration_scope(review)}


def _read_calibration_candidate(connection, candidate_id, *, allow_missing_table=False):
    try:
        row = connection.execute("SELECT payload_json FROM lf_calibration_candidates WHERE id=?",
                                 (candidate_id,)).fetchone()
    except sqlite3.OperationalError as error:
        if not allow_missing_table or str(error) != "no such table: lf_calibration_candidates":
            raise
        return None
    return json.loads(row["payload_json"]) if row else None


def _calibration_source_state(path):
    """Reject candidate reads that SQLite could turn into sidecar writes.

    Candidate generation supports quiescent rollback-journal sources.  WAL or
    journal sidecars are ordinary unsupported-source errors, not empty history
    or capacity failures.  Never use immutable=1 to hide active WAL commits.
    """
    resolved = Path(path).expanduser().resolve(strict=False)
    with resolved.open("rb") as source:
        header = source.read(100)
        info = os.fstat(source.fileno())
    if header.startswith(b"SQLite format 3\x00") and any(value == 2 for value in header[18:20]):
        raise ValueError("calibration candidate no-sidecar reads do not support WAL databases")
    if any(Path(str(resolved) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("calibration candidate requires a quiescent source without WAL/journal sidecars")
    current = resolved.stat()
    identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    if identity != (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
        raise ValueError("calibration source changed while checking its identity")
    return {"path": str(resolved), "identity": identity}


@contextmanager
def _calibration_writer(path, source_state):
    """Open only the admitted source, without create-on-open for existing DBs.

    The caller's race-day operation lock still owns concurrent operation safety.
    Identity checks detect normal disappearance/replacement, not arbitrary
    external writers racing the last check; they are not a file snapshot.
    """
    existed = source_state is not None
    resolved = Path(path).expanduser().resolve(strict=False)
    if existed:
        if _calibration_source_state(path) != source_state:
            raise ValueError("calibration source changed during admission; retry its saved history")
    else:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        # A competing new file or symlink is never silently initialized as our
        # earlier absent source. Any zero-byte file created here is retained if
        # a later write fails, rather than deleting an unverified partial.
        with resolved.open("xb"):
            pass
        source_state = _calibration_source_state(resolved)
    connection = sqlite3.connect(resolved.as_uri() + "?mode=rw", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        if _calibration_source_state(path) != source_state:
            raise ValueError("calibration source changed while opening the admitted database")
        if existed:
            # Reject an unrelated replacement before any schema initialization.
            connection.execute("SELECT f.id,a.agent_id FROM lf_feedback f "
                               "JOIN lf_agent_reviews a ON a.feedback_id=f.id LIMIT 0")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(SCHEMA)
        with connection:
            yield connection
    finally:
        connection.close()


def build_calibration_candidate(db_path, *, forecaster_id, as_of, created_at, min_train=20, min_validation=10,
                                reserve_bytes=20_000_000):
    """Fit one exact model/condition cohort; 20 older + 10 later races minimum.

    Existing legacy probability records can still be assessed descriptively, but
    cannot automatically alter a future version without a complete model scope.
    Exact candidate reuse is read-only and needs no free-space probe.  A new
    payload is admitted before any writable open, mkdir or schema creation.
    No-sidecar reads require a quiescent rollback-journal source; WAL is rejected
    without connecting. Callers retain the normal race-day operation lock.
    """
    if type(min_train) is not int or type(min_validation) is not int or min_train < 20 or min_validation < 10:
        raise ValueError("at least 20 train and 10 validation races required; minimum 30 races")
    if _time(as_of, "as_of") > _time(created_at, "created_at"):
        raise ValueError("candidate cannot be created before its data cutoff")
    def inputs(eligible):
        rows = [(r, json.loads(r["review_json"])) for r in eligible
                if json.loads(r["review_json"]).get("baseline_win_probabilities", json.loads(r["review_json"])["win_probabilities"]) is not None]
        scope = calibration_scope(rows[-1][1]) if rows else {"conditions": None, "probability_model": {}, "source_program": {}}
        rows = [(r, review) for r, review in rows if calibration_scope(review) == scope]
        history = [_history_row(row, review) for row, review in rows]
        input_signature = digest({"agent_id": forecaster_id, "feedback_ids": [r["id"] for r, _ in rows],
            "min_train": min_train, "min_validation": min_validation, "temperatures": [0.75, 1, 1.25, 1.5, 2],
            "algorithm": "chronological-temperature/v2", "target_scope": scope})
        candidate_id = "calibration_" + input_signature
        return rows, scope, history, candidate_id

    path = Path(db_path)
    existed = path.exists() or path.is_symlink()
    source_state = None
    if existed:
        # Only a genuinely absent database has an empty-history compatibility
        # path. Corruption, an unrelated schema, locking and missing feedback
        # tables must not be replaced by an empty calibration source.
        source_state = _calibration_source_state(path)
        with _connect(db_path, read_only=True) as connection:
            rows, scope, history, candidate_id = inputs(_eligible_rows(connection, as_of, agent_id=forecaster_id))
            existing = _read_calibration_candidate(connection, candidate_id, allow_missing_table=True)
            if _calibration_source_state(path) != source_state:
                raise ValueError("calibration source changed during its read-only lookup")
            if existing is not None:
                return existing
    else:
        rows, scope, history, candidate_id = inputs([])
    candidate = {"schema": "prism.local_temperature_candidate/v2", "agent_id": forecaster_id,
                     "as_of": as_of, "created_at": created_at, "race_ids": [r["race_id"] for r, _ in rows],
                     "feedback_ids": [r["id"] for r, _ in rows], "minimum_train_races": min_train,
                     "minimum_validation_races": min_validation, "adopted": False, "application_eligible": False,
                     "target_scope": scope, "validation_history": history, "history_canonical_json": encode(history), "history_sha256": digest(history),
                     "status": "INSUFFICIENT_PROBABILITY_HISTORY", "temperature": None,
                     "training_feedback_ids": [], "validation_feedback_ids": [],
                     "train_races": 0, "validation_races": 0, "validation": None}
    if len(rows) >= min_train + min_validation:
        split = max(min_train, len(rows) - max(min_validation, len(rows) // 3))
        train, holdout = rows[:split], rows[split:]
        first_holdout_saved = min(_time(r["forecast_saved_at"], "saved_at") for r, _ in holdout)
        temporal = all(_time(r["eligible_at"], "available_at") < first_holdout_saved for r, _ in train)
        candidate.update(train_races=len(train), validation_races=len(holdout),
            training_feedback_ids=[r["id"] for r, _ in train], validation_feedback_ids=[r["id"] for r, _ in holdout])
        if not temporal:
            candidate["status"] = "HISTORICAL_AVAILABILITY_UNVERIFIED"
        else:
            def metrics(part, temperature):
                scores = [_scores(_temperature(v.get("baseline_win_probabilities", v["win_probabilities"]), temperature),
                                  set(v["winner_horse_nos"])) for _, v in part]
                return {key: sum(s[key] for s in scores) / len(scores) for key in ("log_loss", "brier_score")}
            temperature = min((0.75, 1.0, 1.25, 1.5, 2.0), key=lambda t: (metrics(train, t)["log_loss"], abs(t - 1)))
            before, after = metrics(holdout, 1.0), metrics(holdout, temperature)
            adopted = after["log_loss"] < before["log_loss"] - 1e-8 and after["brier_score"] <= before["brier_score"] + 1e-8
            candidate.update(temperature=temperature, validation={"baseline": before, "candidate": after}, adopted=adopted,
                             application_eligible=bool(adopted and _application_scope(scope, history)),
                             status="VALIDATED_LOCAL_CALIBRATION" if adopted else "HOLDOUT_DID_NOT_IMPROVE")
    candidate["id"] = candidate_id
    candidate["canonical_json"] = encode(candidate)
    candidate["content_sha256"] = sha256(candidate["canonical_json"].encode("utf-8")).hexdigest()
    serialized = encode(candidate)
    values = (candidate["id"], forecaster_id, created_at, int(candidate["adopted"]), serialized)
    payload_bytes = sum(len(value.encode("utf-8")) for value in values if isinstance(value, str))
    decision = {**assess_feedback_storage(db_path, payload_bytes, reserve_bytes=reserve_bytes),
                "stage": "calibration_candidate_write"}
    if not decision["admitted"]:
        raise FeedbackStorageAdmissionError(decision)
    # A source that appeared while admitting an absent database must be
    # inspected, not silently treated as the earlier empty-history snapshot.
    if not existed and (path.exists() or path.is_symlink()):
        _calibration_source_state(path)
        with _connect(db_path, read_only=True) as connection:
            _eligible_rows(connection, as_of, agent_id=forecaster_id)
            existing = _read_calibration_candidate(connection, candidate_id, allow_missing_table=True)
            if existing is not None:
                return existing
        raise ValueError("calibration source database appeared during admission; retry its saved history")
    try:
        with _calibration_writer(db_path, source_state) as connection:
            existing = _read_calibration_candidate(connection, candidate_id)
            if existing is not None:
                return existing
            connection.execute("INSERT INTO lf_calibration_candidates VALUES(?,?,?,?,?)", values)
    except sqlite3.OperationalError as error:
        if getattr(error, "sqlite_errorcode", None) != sqlite3.SQLITE_FULL:
            raise
        raise FeedbackStorageAdmissionError({**decision,
            "status": "DEFERRED_INSUFFICIENT_STORAGE", "admitted": False,
            "initial_admission_status": decision["status"],
            "failure_basis": "unexpected_sqlite_full", "partial_database_may_exist": True,
            "sqlite_errorcode": sqlite3.SQLITE_FULL}) from error
    except OSError as error:
        if error.errno != errno.ENOSPC:
            raise
        raise FeedbackStorageAdmissionError({**decision,
            "status": "DEFERRED_INSUFFICIENT_STORAGE", "admitted": False,
            "initial_admission_status": decision["status"],
            "failure_basis": "unexpected_filesystem_full", "partial_database_may_exist": True,
            "errno": errno.ENOSPC}) from error
    return candidate


def apply_calibration(probabilities, candidate, *, as_of, target_race_id):
    """Pure legacy-compatible calculation; prospective JS additionally binds scope."""
    if (candidate.get("status") != "VALIDATED_LOCAL_CALIBRATION" or candidate.get("adopted") is not True or
            candidate.get("train_races", 0) < 20 or candidate.get("validation_races", 0) < 10 or
            not 0 < (candidate.get("temperature") or 0) <= 2 or
            _time(candidate["created_at"], "created_at") > _time(as_of, "as_of") or target_race_id in candidate["race_ids"] or
            not verify_candidate_integrity(candidate)):
        raise ValueError("validated earlier calibration candidate required for an unseen race")
    if (not isinstance(probabilities, dict) or not probabilities or
            any(type(p) not in (int, float) or not math.isfinite(p) or p < 0 or p > 1 for p in probabilities.values()) or
            abs(sum(probabilities.values()) - 1) > 1e-8):
        raise ValueError("probabilities must sum to one")
    return _temperature(probabilities, candidate["temperature"])


def verify_candidate_integrity(candidate):
    if candidate.get("schema") == "prism.local_temperature_candidate/v2":
        sealed = candidate.get("canonical_json")
        return (isinstance(sealed, str) and sha256(sealed.encode("utf-8")).hexdigest() == candidate.get("content_sha256") and
                json.loads(sealed) == {k: v for k, v in candidate.items() if k not in {"canonical_json", "content_sha256"}})
    return candidate.get("content_sha256") == digest({k: v for k, v in candidate.items() if k != "content_sha256"})
