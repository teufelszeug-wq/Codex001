"""PRISM pre-day publication gate. No fabricated expert executions."""
from datetime import datetime
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import subprocess

JST = ZoneInfo("Asia/Tokyo")

def _check_compat_publication(race, preliminary, discussions, final, published_at):
    """Return actionable errors; never infer an AI run from simulated dialogue."""
    errors = []
    start = datetime.fromisoformat(race["start_at"])
    published = datetime.fromisoformat(published_at)
    if start.tzinfo is None or published.tzinfo is None:
        raise ValueError("timezone-aware timestamps required")
    local_start, local_published = start.astimezone(JST), published.astimezone(JST)
    if local_published.date() >= local_start.date():
        errors.append("LATE_PUBLICATION: publish complete newspaper on preceding day")
    if published >= start:
        errors.append("POST_START: cannot claim pre-race prediction")
    if not race.get("runners") or any(not r.get("name") for r in race["runners"]):
        errors.append("RUNNERS_MISSING")
    if not preliminary:
        errors.append("PRELIMINARY_MISSING")
    if len(discussions) < 5:
        errors.append("DISCUSSION_TOPICS_LT_5")
    if not final:
        errors.append("FINAL_PREDICTION_MISSING")
    local = [(author, record) for author, record in final.items()
             if record.get("mode") == "independent_specialist_program"]
    if local:
        verifier = Path(__file__).resolve().parents[1] / "scripts/verify_local_specialist_records.mjs"
        try:
            checked = subprocess.run(["node", str(verifier)],
                input=json.dumps({"records": [record for _, record in local],
                    "rawRacecard": race.get("forecast_card"), "evidence": race.get("supplemental_evidence", [])}),
                text=True, capture_output=True, check=True, timeout=15)
            flags = json.loads(checked.stdout)
            if not isinstance(flags, list) or len(flags) != len(local):
                raise ValueError("invalid local validation result")
        except (OSError, ValueError, subprocess.SubprocessError):
            flags = [False] * len(local)
        errors.extend(f"LOCAL_PROGRAM_UNPROVEN:{author}" for (author, _), verified in zip(local, flags) if verified is not True)
    for author, record in final.items():
        if record.get("mode") not in ("independent_execution", "independent_specialist_program", "single_model_simulation", "editorial"):
            errors.append(f"UNVERIFIED_MODE:{author}")
        if not record.get("saved_at"):
            errors.append(f"UNSAVED_FINAL:{author}")
        else:
            saved = datetime.fromisoformat(record["saved_at"])
            if saved.tzinfo is None or saved >= start:
                errors.append(f"INVALID_FINAL_TIMESTAMP:{author}")
            elif saved.astimezone(JST).date() >= local_start.date():
                errors.append(f"LATE_FINAL_SAVE:{author}")
            elif saved > published:
                errors.append(f"FINAL_AFTER_PUBLICATION:{author}")
        if record.get("mode") in ("independent_execution", "independent_specialist_program") and not record.get("execution_id"):
            errors.append(f"INDEPENDENT_EXECUTION_UNPROVEN:{author}")
        if not record.get("picks") and not record.get("skip_reason"):
            errors.append(f"NO_PICKS_OR_SKIP:{author}")
    return {"ready": not errors, "errors": errors, "race_id": race["race_id"]}

def _append_compat_revision(history, revision):
    """Append-only update: keep preceding-day version for outcome comparisons."""
    if not history:
        raise ValueError("previous-day version required")
    if any(x["version"] == revision["version"] for x in history):
        raise ValueError("duplicate version")
    if datetime.fromisoformat(revision["saved_at"]) <= datetime.fromisoformat(history[-1]["saved_at"]):
        raise ValueError("revision timestamp must increase")
    return [*history, revision]


# The legacy prism_ops workflow has a distinct, complete receipt/bundle schema.
# Preserve it without requiring API receipts from the current local-program path.
from prism_legacy_publication_gate import DAY_DELTA_FIELDS, content_hash, _paper

def check_publication(race, preliminary, discussions, final, published_at, **bound_options):
    if bound_options:
        from prism_legacy_publication_gate import check_publication as check_bound_publication
        return check_bound_publication(race, preliminary, discussions, final, published_at, **bound_options)
    return _check_compat_publication(race, preliminary, discussions, final, published_at)

def append_revision(history, revision, *, legacy=None):
    if legacy is not None or any(key in revision for key in ('base_sha256', 'previous_sha256', 'changes')):
        from prism_legacy_publication_gate import append_revision as append_bound_revision
        return append_bound_revision(history, revision, legacy=legacy is True)
    return _append_compat_revision(history, revision)
