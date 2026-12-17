"""Build an evidence-based M-PAPER handoff manifest from a saved PRISM race.

This does not claim that a newspaper or independent AI session was produced.
Legacy: python prism/scripts/build_paper_handoff.py --history forecasts --race-id ID
Current saved contract: add --saved-contract [--declarations] (stdout only).
Current success validates the saved handoff, not official raw, release or training.
"""
import argparse
import hashlib
import os
import subprocess
from datetime import datetime
import json
from pathlib import Path
import re
import sys

RACE_ID = re.compile(r"\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inspect(history, race_id):
    if not RACE_ID.fullmatch(race_id):
        raise ValueError("invalid race_id")
    folder = history / race_id
    if not folder.is_dir():
        raise FileNotFoundError(f"race history missing: {folder}")
    cards = [folder / name for name in ("racecard.json", "declarations-racecard.json") if (folder / name).exists()]
    if not cards:
        raise FileNotFoundError("official racecard missing")
    card = load(cards[0])
    if card.get("race_id") != race_id:
        raise ValueError("racecard race_id mismatch")
    runners = [r for r in card.get("runners", []) if r.get("status") not in ("SCRATCHED", "EXCLUDED")]
    if not runners or any(not r.get("horse_name") for r in runners):
        raise ValueError("runner names missing")
    versions = sorted((int(p.stem[1:]), p) for p in folder.glob("v*.json") if re.fullmatch(r"v\d+", p.stem))
    final = load(versions[-1][1]) if versions else None
    errors = []
    if not final:
        errors.append("NO_FINAL_FORECAST")
    elif final.get("race_id") != race_id:
        errors.append("FINAL_RACE_ID_MISMATCH")
    else:
        saved = datetime.fromisoformat(final["saved_at"].replace("Z", "+00:00"))
        off = datetime.fromisoformat(card["off_at"].replace("Z", "+00:00"))
        if saved.tzinfo is None or off.tzinfo is None or saved >= off:
            errors.append("NO_VERIFIED_PRE_RACE_SAVE")
    # A roundtable is evidence only when the actual saved discussion is present.
    discussion = folder / "roundtable-v1.json"
    discussion_data = load(discussion) if discussion.exists() else None
    if not discussion_data:
        errors.append("NO_SAVED_ROUNDTABLE")
    # Local/editorial predictions can be typeset, but are not independent AI runs.
    execution_mode = "EDITORIAL_LOCAL" if final and final.get("metadata", {}).get("model_backend") == "local_rules" else "UNVERIFIED"
    if discussion_data:
        topics = discussion_data.get("topics", discussion_data.get("agenda", []))
        if not isinstance(topics, list) or len(topics) < 5:
            errors.append("ROUNDTABLE_FEWER_THAN_FIVE_TOPICS")
        if discussion_data.get("race_id") != race_id:
            errors.append("ROUNDTABLE_RACE_ID_MISMATCH")
        if final:
            discussion_at = discussion_data.get("completed_at") or discussion_data.get("saved_at")
            if not discussion_at:
                errors.append("ROUNDTABLE_COMPLETION_TIME_MISSING")
            else:
                end = datetime.fromisoformat(discussion_at.replace("Z", "+00:00"))
                final_saved = datetime.fromisoformat(final["saved_at"].replace("Z", "+00:00"))
                if end.tzinfo is None or final_saved.tzinfo is None or end >= final_saved:
                    errors.append("ROUNDTABLE_NOT_BEFORE_FINAL")
    return {
        "schema": "prism.paper_handoff/v1",
        "race_id": race_id,
        "official_racecard": str(cards[0]),
        "runner_count": len(runners),
        "runners": [{"horse_no": r.get("horse_no"), "horse_name": r["horse_name"]} for r in runners],
        "forecast_path": str(versions[-1][1]) if versions else None,
        "roundtable_path": str(discussion) if discussion_data else None,
        "status": "READY_FOR_LAYOUT" if not errors else "BLOCKED",
        "blocking_reasons": errors,
        "execution_mode": execution_mode,
        "independent_ai_verified": False,
        "paper_pdf_path": None,
        "paper_generated": False,
    }



def inspect_saved(history, race_id, declarations=False):
    """Validate the current saved contract through its shared Node validator.

    This receipt is metadata only, not a release, fresh input or training proof.
    The legacy inspector and its output API below remain separate.
    """
    if not isinstance(race_id, str) or not RACE_ID.fullmatch(race_id):
        raise ValueError("invalid saved handoff arguments")
    command = [os.environ.get("NODE") or "node", str(Path(__file__).with_name("qa_paper_handoff.mjs")),
               "--history", str(history), "--race", race_id]
    if declarations:
        command.append("--declarations")
    try:
        child = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=30, check=False,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if child.returncode != 0 or child.stderr or not child.stdout or len(child.stdout) > 100_000:
            raise ValueError("invalid child response")
        def pairs(rows):
            result = {}
            for key, value in rows:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = value
            return result
        def invalid_number(_):
            raise ValueError("non-JSON number")
        result = json.loads(child.stdout.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid_number)
        keys = {"schema", "status", "release_status", "scope", "layout_status", "race_id", "declarations",
                "inspected_at", "source", "forecaster_count", "topics", "turns", "comparison_rows",
                "live_character_verification", "official_card_raw_verification", "semantic_content_verification",
                "independent_dialogue_verified", "training_verified", "new_dialogue_turns",
                "verified_training_codepoints", "model_updates", "papers_generated"}
        if not isinstance(result, dict) or set(result) != keys:
            raise ValueError("invalid child schema")
        if (result["schema"] != "prism.saved_paper_handoff/v1" or
                result["status"] != "VERIFIED_SAVED_HANDOFF_CONTRACT" or
                result["release_status"] != "UNVERIFIED" or result["race_id"] != race_id or
                result["declarations"] is not declarations or type(result["forecaster_count"]) is not int or
                result["forecaster_count"] != 19 or result["scope"] !=
                ("SAVED_DECLARATIONS_PREVIEW_ONLY" if declarations else "SAVED_INITIAL_MEETING_FINAL_ONLY") or
                result["layout_status"] != ("DECLARATIONS_PREVIEW_ONLY" if declarations else "VERIFIED_SAVED_FINAL")):
            raise ValueError("invalid child identity")
        for key in ("live_character_verification", "official_card_raw_verification", "semantic_content_verification"):
            if result[key] != "UNVERIFIED":
                raise ValueError("unsupported verification claim")
        for key in ("independent_dialogue_verified", "training_verified"):
            if result[key] is not False:
                raise ValueError("unsupported execution claim")
        for key in ("new_dialogue_turns", "verified_training_codepoints", "model_updates", "papers_generated"):
            if type(result[key]) is not int or result[key] != 0:
                raise ValueError("unsupported new credit")
        def timestamp(value):
            if not isinstance(value, str) or not re.search(r"(?:Z|[+-]\d{2}:\d{2})$", value):
                raise ValueError("aware timestamp required")
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("aware timestamp required")
            return parsed
        timestamp(result["inspected_at"])
        source = result["source"]
        source_keys = {"initial_source", "roundtable_source", "final_source", "initial_content_sha256",
                       "final_content_sha256", "roundtable_sha256", "initial_saved_at", "initial_off_at",
                       "roundtable_opened_at", "roundtable_recorded_at", "final_saved_at", "initial_version",
                       "initial_phase", "final_version", "final_phase", "initial_validation", "roundtable_validation",
                       "final_validation", "comparison_validation"}
        if not isinstance(source, dict) or set(source) != source_keys:
            raise ValueError("invalid source schema")
        for key in ("initial_content_sha256", "roundtable_sha256"):
            if not isinstance(source[key], str) or not re.fullmatch(r"[a-f0-9]{64}", source[key]):
                raise ValueError("invalid source hash")
        expected_initial = ("verifyDeclarations + current roster" if declarations else
                            "verifyForecastRecord + verifyForecastLedger + current roster")
        if (source["initial_validation"] != expected_initial or
                source["roundtable_validation"] != "validateRoundtable" or
                type(source["initial_version"]) is not int or source["initial_version"] != 1 or
                source["initial_phase"] != ("DECLARATIONS" if declarations else "PRELIMINARY")):
            raise ValueError("invalid validator receipt")
        if not declarations and (source["final_validation"] !=
                "verifyForecastRecord + verifyForecastLedger + current roster + FINAL phase + initial/meeting binding" or
                source["comparison_validation"] != "compareFinalForecasts JSON semantics equality" or
                not isinstance(source["final_content_sha256"], str) or
                not re.fullmatch(r"[a-f0-9]{64}", source["final_content_sha256"])):
            raise ValueError("invalid final validator receipt")
        root = Path(os.path.abspath(history)) / race_id
        originals = {}
        files = [("initial_source", "declarations-v1.json" if declarations else "v1.json"),
                 ("roundtable_source", "declarations-roundtable-v1.json" if declarations else "roundtable-v1.json")]
        if not declarations:
            files.append(("final_source", "v2.json"))
        for field, name in files:
            row = source[field]
            if (not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"} or
                    row["path"] != str(root / name) or type(row["bytes"]) is not int or row["bytes"] <= 0 or
                    not isinstance(row["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
                raise ValueError("invalid source descriptor")
            raw = (root / name).read_bytes()
            if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError("saved source changed")
            originals[field] = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid_number)
        initial = originals["initial_source"]
        meeting = originals["roundtable_source"]
        if (source["initial_content_sha256"] != initial["content_sha256"] or
                source["initial_saved_at"] != initial["saved_at"] or source["initial_off_at"] != initial["off_at"] or
                source["roundtable_opened_at"] != meeting["opened_at"] or
                source["roundtable_recorded_at"] != meeting["recorded_at"] or
                len(initial["records"]) != 19 or len({row["execution_id"] for row in initial["records"]}) != 19 or
                source["roundtable_validation"] != "validateRoundtable"):
            raise ValueError("invalid source receipt")
        a, b, c, off = [timestamp(source[key]) for key in
                        ("initial_saved_at", "roundtable_opened_at", "roundtable_recorded_at", "initial_off_at")]
        if not a <= b <= c < off:
            raise ValueError("invalid source chronology")
        topics = result["topics"]
        expected_topics = [{"id": row["id"], "turn_count": len(row["turns"])} for row in meeting["topics"]]
        if (not isinstance(topics, list) or len(topics) < 5 or topics != expected_topics or
                any(set(row) != {"id", "turn_count"} or type(row["turn_count"]) is not int for row in topics) or
                type(result["turns"]) is not int or result["turns"] != sum(row["turn_count"] for row in topics) or
                type(result["comparison_rows"]) is not int):
            raise ValueError("invalid counts")
        if declarations:
            if (any(source[key] is not None for key in ("final_source", "final_content_sha256", "final_saved_at",
                    "final_version", "final_phase", "final_validation", "comparison_validation")) or
                    result["comparison_rows"] != 0):
                raise ValueError("preview cannot certify a final")
        else:
            final = originals["final_source"]
            if (source["initial_version"] != 1 or type(source["initial_version"]) is not int or
                    source["final_version"] != 2 or type(source["final_version"]) is not int or
                    source["initial_phase"] != "PRELIMINARY" or source["final_phase"] != "FINAL" or
                    source["initial_version"] != initial["version"] or source["final_version"] != final["version"] or
                    source["initial_phase"] != initial["metadata"]["phase"] or
                    source["final_phase"] != final["metadata"]["phase"] or
                    source["final_content_sha256"] != final["content_sha256"] or
                    source["final_saved_at"] != final["saved_at"] or
                    source["roundtable_sha256"] != final["metadata"]["roundtable_sha256"] or
                    final["previous_sha256"] != initial["content_sha256"] or len(final["records"]) != 19 or
                    len({row["execution_id"] for row in final["records"]}) != 19 or
                    result["comparison_rows"] != 19 or not a < timestamp(source["final_saved_at"]) < off or
                    not c <= timestamp(source["final_saved_at"])):
                raise ValueError("invalid final receipt")
        return result
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        # Never echo private child diagnostics or malformed original contents.
        raise ValueError("saved paper handoff failed: invalid child response or saved source contract") from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--race-id", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--saved-contract", action="store_true",
                        help="read-only metadata validation of saved initial/meeting/v2 FINAL")
    parser.add_argument("--declarations", action="store_true")
    args = parser.parse_args()
    if args.saved_contract:
        if args.out is not None:
            parser.error("--saved-contract is stdout-only and does not accept --out")
        try:
            result = inspect_saved(args.history, args.race_id, args.declarations)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.declarations:
        parser.error("--declarations requires --saved-contract")
    result = inspect(args.history, args.race_id)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if result["status"] == "READY_FOR_LAYOUT" else 2


if __name__ == "__main__":
    sys.exit(main())
