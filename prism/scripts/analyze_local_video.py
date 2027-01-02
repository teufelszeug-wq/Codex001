"""Record video references or extract local review frames without an AI API."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prism_video.local_analysis import extract_local_segment, record_reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--start", type=float)
    parser.add_argument("--end", type=float)
    parser.add_argument("--every", type=float, default=2)
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--reference-status", choices=("PAGE_ONLY", "UNPLAYABLE", "NOT_RELEASED"))
    parser.add_argument("--reason")
    args = parser.parse_args()
    metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
    if args.reference_status:
        if args.video or args.observations:
            parser.error("reference-only records cannot claim video observations")
        record = record_reference(metadata, args.out, status=args.reference_status, reason=args.reason)
    else:
        if args.video is None or args.start is None or args.end is None:
            parser.error("frame extraction needs --video, --start and --end")
        notes = json.loads(args.observations.read_text(encoding="utf-8")) if args.observations else []
        record = extract_local_segment(metadata, args.video, args.out, start_seconds=args.start,
            end_seconds=args.end, every_seconds=args.every, observations=notes)
    print(json.dumps({"evidence_id": record["evidence_id"], "status": record["status"],
        "race_id": record["race_id"], "horse_name": record["horse_name"],
        "frame_count": len(record["frames"]), "api_requests": record["api_requests"],
        "material_kind": record["material_kind"], "pre_race_eligible": record["pre_race_eligible"]},
        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
