"""Audit saved roundtables against Notion character snapshots and racecard evidence.

Legacy mode is a release gate, not a generator or proof of independent model execution.
Usage: python prism/scripts/qa_roundtable.py --racecard card.json --roundtable roundtable.json --characters characters.json
Characters must be a current Notion export with entries {url,name,role,setting_status}.
Saved operations mode: --history DIRECTORY --race RACE_ID [--declarations].
This read-only mode validates the saved initial/meeting contracts with Node;
it does not verify a release, live Notion, fresh official input, or training.
"""
import argparse
from datetime import datetime
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

REQUIRED_TOPICS = ("全頭診断", "コース馬場", "調教・状態・取材", "本命比較・反論", "買い目")
def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def audit(card, discussion, characters):
    failures = []
    cid = card.get("race_id")
    if not cid or discussion.get("race_id") != cid:
        failures.append("RACE_ID_MISMATCH")
    runners = [r for r in card.get("runners", []) if r.get("status") not in ("SCRATCHED", "EXCLUDED")]
    names = [r.get("horse_name") for r in runners]
    if not names or any(not n for n in names):
        failures.append("INVALID_OFFICIAL_RUNNERS")
    topics = discussion.get("topics", [])
    if not isinstance(topics, list) or len(topics) < 5:
        failures.append("FEWER_THAN_FIVE_TOPICS")
        topics = []
    for topic in REQUIRED_TOPICS:
        if not any(topic in str(t.get("title", "")) for t in topics if isinstance(t, dict)):
            failures.append("MISSING_TOPIC:" + topic)
    speeches = [s for t in topics if isinstance(t, dict) for s in t.get("speeches", [])]
    character_by_url = {c["url"]: c for c in characters if c.get("url") and c.get("name")}
    if not character_by_url:
        failures.append("CHARACTER_DB_NOT_VERIFIED")
    for index, speech in enumerate(speeches):
        who = character_by_url.get(speech.get("character_url"))
        if not who or who["name"] != speech.get("name"):
            failures.append(f"UNKNOWN_CHARACTER:{index}")
            continue
        if not speech.get("character_version") or not speech.get("verified_at"):
            failures.append(f"CHARACTER_PROVENANCE_MISSING:{index}")
        if not speech.get("text", "").strip():
            failures.append(f"EMPTY_SPEECH:{index}")
        if speech.get("execution_mode") == "independent" and not speech.get("execution_id"):
            failures.append(f"INDEPENDENT_EXECUTION_UNVERIFIED:{index}")
    text = "\n".join(str(s.get("text", "")) for s in speeches)
    missing = [name for name in names if name not in text]
    if missing:
        failures.append("RUNNERS_NOT_DISCUSSSED:" + ",".join(missing))
    if not any(s.get("name", "").replace(" ", "") == "篠宮律" for s in speeches):
        failures.append("EDITOR_MISSING")
    if not any(s.get("name") == "りお" for s in speeches):
        failures.append("RIO_MISSING")
    if speeches and speeches[-1].get("name") != "りお":
        failures.append("RIO_FINAL_VIEW_MISSING")
    completed = discussion.get("completed_at")
    off = card.get("off_at")
    try:
        end = datetime.fromisoformat(completed.replace("Z", "+00:00"))
        start = datetime.fromisoformat(off.replace("Z", "+00:00"))
        if not end.tzinfo or not start.tzinfo or end >= start:
            failures.append("NOT_VERIFIED_PRE_RACE")
    except (ValueError, TypeError, AttributeError):
        failures.append("INVALID_TIMESTAMPS")
    return {"schema": "prism.roundtable_qa/v1", "race_id": cid,
            "status": "PASS" if not failures else "FAIL",
            "runner_count": len(runners), "topics": len(topics),
            "speeches": len(speeches), "characters_verified": len(character_by_url),
            "characters_in_speeches": len(set(s.get("character_url") for s in speeches)),
            "text_chars": len(text), "missing_horses": missing,
            "failures": failures,
            "independent_execution_claims": sum(s.get("execution_mode") == "independent" for s in speeches)}


def audit_saved(history, race, declarations=False):
    """Delegate the current format to its existing validators, never map prose."""
    script = Path(__file__).with_name("qa_saved_roundtable.mjs")
    command = [os.environ.get("NODE") or "node", str(script), "--history", history, "--race", race]
    if declarations:
        command.append("--declarations")
    try:
        child = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=30, check=False,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if child.returncode != 0 or child.stderr or not child.stdout or len(child.stdout) > 1_000_000:
            raise ValueError("invalid child response")
        def invalid_constant(_):
            raise ValueError("non-JSON numeric value")
        result = json.loads(child.stdout.decode("utf-8"), parse_constant=invalid_constant)
        keys = {"schema", "status", "release_status", "scope", "race_id", "declarations", "inspected_at",
                "source", "forecaster_count", "topics", "turns", "text_codepoints", "text_utf8_bytes",
                "provenance", "recorded_character_provenance_turns", "recorded_source_id_set_turns",
                "character_provenance_status", "character_registry_participants", "character_source_access",
                "live_character_verification", "official_card_raw_verification", "final_forecast_verification",
                "semantic_content_verification", "independent_dialogue_verified", "training_verified",
                "new_dialogue_turns", "verified_training_codepoints", "model_updates"}
        if not isinstance(result, dict) or set(result) != keys:
            raise ValueError("invalid child schema")
        if (result["schema"] != "prism.saved_roundtable_qa/v1" or
                result["status"] != "VERIFIED_SAVED_CONTRACT" or result["release_status"] != "UNVERIFIED" or
                result["scope"] != "SAVED_INITIAL_AND_ROUNDTABLE_ONLY" or result["race_id"] != race or
                type(result["declarations"]) is not bool or result["declarations"] != declarations or
                result["forecaster_count"] != 19):
            raise ValueError("invalid child identity")
        for name in ("live_character_verification", "official_card_raw_verification",
                     "final_forecast_verification", "semantic_content_verification"):
            if result[name] != "UNVERIFIED":
                raise ValueError("unsupported verification claim")
        for name in ("independent_dialogue_verified", "training_verified"):
            if result[name] is not False:
                raise ValueError("unsupported execution claim")
        for name in ("new_dialogue_turns", "verified_training_codepoints", "model_updates"):
            if type(result[name]) is not int or result[name] != 0:
                raise ValueError("unsupported new credit")
        for name in ("turns", "text_codepoints", "text_utf8_bytes", "recorded_character_provenance_turns",
                     "recorded_source_id_set_turns"):
            if type(result[name]) is not int or result[name] < 0:
                raise ValueError("invalid count")
        provenance = result["provenance"]
        if (not isinstance(provenance, dict) or set(provenance) != {
                "DIRECT_INITIAL_EXECUTION_ID", "RECORDED_INITIAL_PANEL_CONTEXT", "LEGACY_EDITORIAL_NULL", "LEGACY_UNBOUND"} or
                any(type(value) is not int or value < 0 for value in provenance.values()) or
                sum(provenance.values()) != result["turns"]):
            raise ValueError("invalid provenance counts")
        topics = result["topics"]
        if (not isinstance(topics, list) or len(topics) < 5 or
                any(not isinstance(row, dict) or set(row) != {"id", "turn_count"} or
                    row["id"] not in {"DIAGNOSIS", "COURSE", "INFORMATION", "CASE", "BETS", "PEDIGREE", "RIDER", "RISK"} or
                    type(row["turn_count"]) is not int or row["turn_count"] < 3 for row in topics) or
                len({row["id"] for row in topics}) != len(topics) or
                [row["id"] for row in topics if row["id"] in {"DIAGNOSIS", "COURSE", "INFORMATION", "CASE", "BETS"}] !=
                ["DIAGNOSIS", "COURSE", "INFORMATION", "CASE", "BETS"] or
                sum(row["turn_count"] for row in topics) != result["turns"]):
            raise ValueError("invalid topic counts")
        source = result["source"]
        source_keys = {"source_identity_sha256", "race_id", "declarations", "initial_content_sha256",
                       "initial_saved_at", "initial_off_at", "roundtable_opened_at", "roundtable_recorded_at",
                       "roundtable_canonical_sha256", "initial_source", "roundtable_source", "initial_validation",
                       "roundtable_validation", "generation", "character_registry_schema", "character_settings_version"}
        if (not isinstance(source, dict) or set(source) != source_keys or source.get("race_id") != race or
                source.get("declarations") is not declarations):
            raise ValueError("invalid source identity")
        for name in ("source_identity_sha256", "initial_content_sha256", "roundtable_canonical_sha256"):
            if not isinstance(source[name], str) or not re.fullmatch(r"[a-f0-9]{64}", source[name]):
                raise ValueError("invalid source digest")
        def offset_time(value):
            if not isinstance(value, str) or not re.search(r"(?:Z|[+-]\d{2}:\d{2})$", value):
                raise ValueError("invalid source timestamp")
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("invalid source timestamp")
            return parsed
        offset_time(result["inspected_at"])
        times = [offset_time(source[name]) for name in
                 ("initial_saved_at", "roundtable_opened_at", "roundtable_recorded_at", "initial_off_at")]
        if not times[0] <= times[1] <= times[2] < times[3]:
            raise ValueError("invalid saved chronology")
        expected_validator = ("verifyDeclarations + declaration shape + current roster" if declarations else
                              "verifyForecastRecord + verifyForecastLedger + current roster")
        if source["initial_validation"] != expected_validator or source["roundtable_validation"] != "validateRoundtable":
            raise ValueError("invalid validator receipt")
        expected = Path(os.path.abspath(history)) / race
        for field, filename in (("initial_source", "declarations-v1.json" if declarations else "v1.json"),
                                ("roundtable_source", "declarations-roundtable-v1.json" if declarations else "roundtable-v1.json")):
            item = source.get(field)
            if (not isinstance(item, dict) or set(item) != {"path", "bytes", "sha256"} or
                    item["path"] != str(expected / filename) or type(item["bytes"]) is not int or item["bytes"] <= 0 or
                    not isinstance(item["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])):
                raise ValueError("invalid source descriptor")
            original = (expected / filename).read_bytes()
            if len(original) != item["bytes"] or hashlib.sha256(original).hexdigest() != item["sha256"]:
                raise ValueError("source changed after child verification")
        count = result["recorded_character_provenance_turns"]
        if count > result["turns"] or result["recorded_source_id_set_turns"] > result["turns"]:
            raise ValueError("invalid recorded provenance count")
        expected_status = "VERIFIED_CACHED_CONTRACT" if count == result["turns"] else "UNVERIFIED"
        if result["character_provenance_status"] != expected_status:
            raise ValueError("invalid provenance status")
        generation = source["generation"]
        if generation is not None:
            if (not isinstance(generation, dict) or set(generation) != {"method", "independent_model_utterances",
                    "character_provenance_schema", "evidence_provenance_schema"} or
                    generation["method"] != "EVIDENCE_PROGRAM_ASSEMBLY" or generation["independent_model_utterances"] is not False or
                    generation["character_provenance_schema"] not in (None, "prism.roundtable_character_provenance/v1") or
                    generation["evidence_provenance_schema"] not in (None, "prism.roundtable_evidence_provenance/v2")):
                raise ValueError("invalid generation receipt")
        cached = expected_status == "VERIFIED_CACHED_CONTRACT"
        if cached:
            if (source["character_registry_schema"] != "prism.roundtable_character_registry/v1" or
                    not isinstance(source["character_settings_version"], str) or
                    not re.fullmatch(r"[a-f0-9]{64}", source["character_settings_version"]) or
                    generation is None or generation["character_provenance_schema"] != "prism.roundtable_character_provenance/v1" or
                    type(result["character_registry_participants"]) is not int or result["character_registry_participants"] != 20):
                raise ValueError("invalid cached registry receipt")
            access = result["character_source_access"]
            if (not isinstance(access, dict) or set(access) != {"mode", "live_status", "observed_at", "error_code", "evidence_ref"} or
                    access["mode"] != "CACHE_REUSED" or access["live_status"] not in ("NOT_RECHECKED", "REAUTH_REQUIRED")):
                raise ValueError("invalid cached access receipt")
            if access["live_status"] == "NOT_RECHECKED":
                if any(access[name] is not None for name in ("observed_at", "error_code", "evidence_ref")):
                    raise ValueError("invalid cached access receipt")
            elif (access["error_code"] != "UNAUTHORIZED" or not isinstance(access["evidence_ref"], str) or
                  not access["evidence_ref"].strip()):
                raise ValueError("invalid cached access receipt")
            elif access["observed_at"] is not None:
                offset_time(access["observed_at"])
        elif (source["character_registry_schema"] is not None or source["character_settings_version"] is not None or
              result["character_registry_participants"] is not None or result["character_source_access"] is not None):
            raise ValueError("unsupported historical registry receipt")
        has_sets = generation is not None and generation["evidence_provenance_schema"] == "prism.roundtable_evidence_provenance/v2"
        if result["recorded_source_id_set_turns"] != (result["turns"] if has_sets else 0):
            raise ValueError("invalid recorded source set receipt")
        return result
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError, TypeError, KeyError):
        # Child errors can quote malformed private values. Return no child prose.
        raise ValueError("saved roundtable QA failed: invalid arguments, child response, or saved source contract") from None


def legacy_output_path(path):
    """Reject retained targets and bad parents before inputs, policy, or probes."""
    if isinstance(path, str) and not path:
        raise ValueError("legacy QA output path must be nonempty")
    path = Path(path).absolute()
    # exists() alone misses a dangling link. Do not resolve away its identity.
    if os.path.lexists(path):
        raise FileExistsError(errno.EEXIST, "immutable QA output already exists", str(path))
    if not path.parent.is_dir():
        raise ValueError("legacy QA output parent must already be a directory")
    return path


def save_legacy_report(path, data, audit_status, explicit_config=None):
    """Guard exact serialized report bytes without certifying an unsaved PASS."""
    path = legacy_output_path(path)
    if not isinstance(data, bytes) or audit_status not in ("PASS", "FAIL"):
        raise ValueError("serialized legacy QA bytes and verdict required")
    # Standalone callers need no installed package or PYTHONPATH. Loading local
    # helpers must not consume disk with bytecode before write admission.
    sys.dont_write_bytecode = True
    root = Path(__file__).resolve().parents[1]
    for directory in (root / "src", root / "scripts"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    from prism_paper.storage import PaperStorageAdmissionError, write_paper_json_bytes
    from storage_policy import load_storage_policy
    policy = load_storage_policy(explicit_config)
    identity = {"schema": "prism.roundtable_qa_write/v1", "audit_status": audit_status,
                "output_path": str(path), "payload_bytes": len(data),
                "payload_sha256": hashlib.sha256(data).hexdigest(),
                "config_path": policy["config_path"], "policy_source": policy["policy_source"]}
    try:
        decision = write_paper_json_bytes(path, data, reserve_bytes=policy["reserve_bytes"], replace=False)
    except PaperStorageAdmissionError as error:
        # The shared decision retains ENOSPC partials, including a target which
        # was linked before a later failure. Do not relabel it as verified saved.
        return {**identity, "status": "INCOMPLETE", "report_saved": False,
                "dependent_work_started": False, "qa_deferred": [error.decision]}, 1 if audit_status == "PASS" else 2
    if (not isinstance(decision, dict) or decision.get("json_saved") is not True or
            decision.get("mutable_target_replace") is not False or path.read_bytes() != data):
        raise ValueError("legacy QA output save was not verified")
    return {**identity, "status": "SAVED", "report_saved": True,
            "qa_storage_admission": decision}, 0 if audit_status == "PASS" else 2


def main():
    parser = argparse.ArgumentParser()
    for name in ("racecard", "roundtable", "characters"):
        parser.add_argument("--" + name)
    parser.add_argument("--out")
    parser.add_argument("--history")
    parser.add_argument("--race")
    parser.add_argument("--declarations", action="store_true")
    parser.add_argument("--config", type=Path, help="shared storage configuration for legacy --out only")
    args = parser.parse_args()
    saved_mode = args.history is not None or args.race is not None or args.declarations
    if saved_mode:
        if (not args.history or not args.race or args.out is not None or args.config is not None or
                any(value is not None for value in (args.racecard, args.roundtable, args.characters))):
            parser.error("saved mode requires --history and --race; legacy inputs, --out and --config cannot be mixed")
        try:
            result = audit_saved(args.history, args.race, args.declarations)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if any(value is None for value in (args.racecard, args.roundtable, args.characters)):
        parser.error("legacy mode requires --racecard, --roundtable and --characters")
    if args.config is not None and args.out is None:
        parser.error("--config requires legacy --out")
    output_path = None
    if args.out is not None:
        try:
            output_path = legacy_output_path(args.out)
        except (OSError, ValueError, TypeError) as error:
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 2
    result = audit(read(args.racecard), read(args.roundtable), read(args.characters))
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if output_path is not None:
        try:
            receipt, code = save_legacy_report(output_path, output.encode("utf-8"), result["status"], args.config)
        except (OSError, ValueError, TypeError) as error:
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 2
        if receipt["status"] == "INCOMPLETE":
            print(json.dumps(receipt, ensure_ascii=False, indent=2))
            return code
    print(output, end="")
    return 0 if result["status"] == "PASS" else 2

if __name__ == "__main__":
    sys.exit(main())
