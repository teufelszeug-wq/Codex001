"""API-free append-only feedback and next-race context CLI."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prism_learning.local_feedback import (ingest_feedback, read_feedback_context,
    read_entity_feedback, build_calibration_candidate, FeedbackStorageAdmissionError)
from storage_policy import load_storage_policy


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--config", help="Common operations config; explicit selection overrides environment/standard")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest")
    for name in ("forecast", "result", "settlement"):
        ingest.add_argument("--" + name, type=Path, required=True)
    ingest.add_argument("--card", type=Path)
    ingest.add_argument("--recorded-at", required=True)
    context = commands.add_parser("context")
    context.add_argument("--as-of", required=True)
    context.add_argument("--race")
    context.add_argument("--forecaster")
    candidate = commands.add_parser("calibrate")
    candidate.add_argument("--forecaster", required=True)
    candidate.add_argument("--as-of", required=True)
    candidate.add_argument("--created-at", required=True)
    entity = commands.add_parser("entity")
    entity.add_argument("--kind", choices=("HORSE", "JOCKEY"), required=True)
    entity.add_argument("--id", required=True)
    entity.add_argument("--as-of", required=True)
    entity.add_argument("--race")
    entity.add_argument("--forecaster")
    args = parser.parse_args()
    if args.command == "ingest":
        try:
            value = ingest_feedback(args.db, read(args.forecast), read(args.result), read(args.settlement),
                                    recorded_at=args.recorded_at, card=read(args.card) if args.card else None,
                                    reserve_bytes=load_storage_policy(args.config)['reserve_bytes'])
        except FeedbackStorageAdmissionError as error:
            print(json.dumps({**error.decision, "pipeline_status": "INCOMPLETE",
                              "feedback_created": False, "learning_available": False}, ensure_ascii=False))
            return 1
    elif args.command == "context":
        value = read_feedback_context(args.db, as_of=args.as_of, current_race_id=args.race, forecaster_id=args.forecaster)
    elif args.command == "entity":
        value = read_entity_feedback(args.db, subject_type=args.kind, source_identity=args.id, as_of=args.as_of,
                                     current_race_id=args.race, forecaster_id=args.forecaster)
    else:
        try:
            value = build_calibration_candidate(args.db, forecaster_id=args.forecaster, as_of=args.as_of,
                                                created_at=args.created_at,
                                                reserve_bytes=load_storage_policy(args.config)['reserve_bytes'])
        except FeedbackStorageAdmissionError as error:
            print(json.dumps({**error.decision, "pipeline_status": "INCOMPLETE",
                              "candidate_created": False, "calibration_adopted": False}, ensure_ascii=False))
            return 1
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
