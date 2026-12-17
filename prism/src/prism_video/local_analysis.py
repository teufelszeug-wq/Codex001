"""Traceable local frame extraction, without inventing equine observations.

Only a caller-supplied local asset is opened. This module never downloads video
or treats sparse frames, image statistics, or camera motion as race analysis.
"""
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo


REFERENCE_STATUSES = {"PAGE_ONLY", "UNPLAYABLE", "NOT_RELEASED"}
KINDS = {"RACE", "WORKOUT", "PADDOCK", "PARADE", "OTHER"}


def digest_file(path):
    value = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone-aware timestamp required")
    return result


def checked_metadata(metadata, checked_at=None, *, allow_future_source=False):
    if not isinstance(metadata, dict):
        raise ValueError("metadata must be an object")
    required = ("race_id", "horse_name", "source_url", "reviewer")
    if any(not isinstance(metadata.get(key), str) or not metadata[key].strip() for key in required):
        raise ValueError("race_id, horse_name, source_url and reviewer required")
    if not re.fullmatch(r"\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}", metadata["race_id"]):
        raise ValueError("invalid race_id")
    horse_no = metadata.get("horse_no")
    if horse_no is not None and (type(horse_no) is not int or horse_no < 1):
        raise ValueError("horse_no must be a positive integer")
    source = urlsplit(metadata["source_url"])
    if source.scheme != "https" or not source.hostname or source.username or source.password:
        raise ValueError("HTTPS source URL without credentials required")
    source_day = date.fromisoformat(metadata["source_date"]) if metadata.get("source_date") else None
    kind = metadata.get("video_kind", "OTHER")
    if kind not in KINDS:
        raise ValueError("invalid video_kind")
    checked_at = checked_at or datetime.now(timezone.utc).isoformat()
    checked = timestamp(checked_at)
    if source_day and not allow_future_source and source_day > checked.astimezone(ZoneInfo("Asia/Tokyo")).date():
        raise ValueError("source footage date is in the future")
    published = metadata.get("source_published_at")
    if published and timestamp(published) > checked:
        raise ValueError("source publication is after evidence capture")
    publication_day = metadata.get("source_publication_date")
    if publication_day and date.fromisoformat(publication_day) > checked.astimezone(ZoneInfo("Asia/Tokyo")).date():
        raise ValueError("source publication date is after evidence capture")
    cutoff = metadata.get("forecast_cutoff")
    eligible = bool(cutoff and checked <= timestamp(cutoff))
    return {
        "schema": "prism.local_video_evidence/v1",
        "evidence_id": "VIDEO-" + str(uuid4()),
        "race_id": metadata["race_id"], "horse_name": metadata["horse_name"],
        **({"horse_no": horse_no} if horse_no is not None else {}),
        "source_url": metadata["source_url"], "source_date": source_day.isoformat() if source_day else None,
        "source_date_status": "PROVIDED" if source_day else "UNKNOWN",
        "source_publisher": metadata.get("source_publisher"),
        "source_published_at": published, "source_publication_date": publication_day,
        "video_kind": kind,
        "checked_at": checked_at, "reviewer": metadata["reviewer"],
        "forecast_cutoff": cutoff, "captured_by_cutoff": eligible,
        "pre_race_eligible": eligible and source_day is not None,
        "pre_race_note": "CAPTURED_BY_CUTOFF" if eligible else "CUTOFF_MISSING_OR_CAPTURED_LATER",
        "material_kind": "SYNTHETIC" if metadata.get("synthetic") is True else "REAL",
        "prediction_change": metadata.get("prediction_change"),
        "api_requests": 0,
    }


def save_record(path, record):
    """Exclusive publication: a previous evidence original is never overwritten."""
    payload = dict(record)
    payload["content_sha256"] = sha256(json.dumps(record, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return payload


def record_reference(metadata, output, *, status, reason, checked_at=None):
    if status not in REFERENCE_STATUSES or not isinstance(reason, str) or not reason.strip():
        raise ValueError("reference status and specific reason required")
    record = checked_metadata(metadata, checked_at, allow_future_source=status == "NOT_RELEASED")
    record.update({"status": status, "method": "REFERENCE_ONLY", "reason": reason,
        "confirmed_intervals": [], "frames": [], "observations": [],
        "verified_playback_seconds": 0, "whole_video_review_verified": False,
        "pre_race_eligible": False, "pre_race_note": "REFERENCE_ONLY_NOT_ANALYSIS"})
    return save_record(output, record)


def validate_notes(notes, start, end):
    if not isinstance(notes, list):
        raise ValueError("observations must be an array")
    for row in notes:
        if not isinstance(row, dict) or not isinstance(row.get("fact"), str) or not row["fact"].strip():
            raise ValueError("each observation needs a concrete fact")
        a, b = row.get("start_seconds"), row.get("end_seconds")
        if not all(type(x) in (int, float) and math.isfinite(x) for x in (a, b)) or not start <= a <= b <= end:
            raise ValueError("observation interval is outside extracted segment")
        if "interpretation" in row and not isinstance(row["interpretation"], str):
            raise ValueError("interpretation must be separate text")
    return notes


def extract_local_segment(metadata, video_path, output_directory, *, start_seconds,
                          end_seconds, every_seconds=2.0, observations=None,
                          requested_status=None, max_frames=240, checked_at=None):
    """Decode samples and save visual-review inputs; not an automatic horse model.

    FULL_REVIEW is deliberately rejected: extracting frames cannot demonstrate
    continuous playback or a reviewer actually seeing every part of the video.
    """
    record = checked_metadata(metadata, checked_at)
    if requested_status not in (None, "FRAMES_EXTRACTED", "PARTIAL_REVIEW"):
        raise ValueError("frame extraction cannot prove FULL_REVIEW or continuous playback")
    values = (start_seconds, end_seconds, every_seconds)
    if not all(type(x) in (int, float) and math.isfinite(x) for x in values) or not (
        0 <= start_seconds < end_seconds and every_seconds > 0):
        raise ValueError("finite ordered segment and positive sampling interval required")
    if type(max_frames) is not int or not 1 <= max_frames <= 1000:
        raise ValueError("max_frames must be 1..1000")
    notes = validate_notes([] if observations is None else observations, start_seconds, end_seconds)
    if requested_status == "PARTIAL_REVIEW" and not notes:
        raise ValueError("PARTIAL_REVIEW requires explicit reviewer observations")
    path = Path(video_path)
    if not path.is_file():
        raise FileNotFoundError("provide a local video file; URLs are not downloaded")
    try:
        import cv2
    except ImportError as error:
        raise RuntimeError("OpenCV unavailable; install optional opencv-python-headless or record a reference only") from error
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise ValueError("local video could not be decoded")
        fps = capture.get(cv2.CAP_PROP_FPS)
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(fps) or fps <= 0 or count <= 0:
            raise ValueError("usable video duration and frame rate required")
        duration = count / fps
        if end_seconds > duration + 1e-6:
            raise ValueError("requested segment exceeds video duration")
        frames = sorted(set(math.ceil((start_seconds + i * every_seconds) * fps - 1e-9)
            for i in range(math.ceil((end_seconds - start_seconds) / every_seconds))
            if start_seconds + i * every_seconds < end_seconds))
        frames = [n for n in frames if 0 <= n < count and n / fps < end_seconds]
        if not frames or len(frames) > max_frames:
            raise ValueError("sample count is empty or exceeds max_frames")
        output = Path(output_directory)
        output.mkdir(parents=True, exist_ok=False)
        extracted, prior = [], None
        for number in frames:
            capture.set(cv2.CAP_PROP_POS_FRAMES, number)
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError(f"frame {number} could not be decoded")
            png = output / f"frame-{number:09d}.png"
            if not cv2.imwrite(str(png), frame) or cv2.imread(str(png)) is None:
                raise ValueError("frame image could not be written and reopened")
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            delta = None if prior is None else float(cv2.absdiff(gray, prior).mean())
            extracted.append({"path": str(png), "frame_index": number,
                "approx_seconds": number / fps, "sha256": digest_file(png),
                "width": int(frame.shape[1]), "height": int(frame.shape[0]),
                "image_statistics": {"mean_brightness": float(gray.mean()),
                    "change_from_prior_sample": delta,
                    "subject_to_camera_motion": True}})
            prior = gray
        record.update({"status": "PARTIAL_REVIEW" if notes else "FRAMES_EXTRACTED",
            "method": "LOCAL_OPENCV_FRAME_SAMPLING", "opencv_version": cv2.__version__,
            "local_video": str(path.resolve()), "video_sha256": digest_file(path),
            "video_duration_seconds": duration, "fps": fps,
            "requested_interval": {"start_seconds": start_seconds, "end_seconds": end_seconds},
            "confirmed_intervals": [{"start_seconds": n["start_seconds"], "end_seconds": n["end_seconds"],
                "confirmation_kind": "REVIEWER_DECLARED"} for n in notes],
            "frames": extracted, "observations": notes, "semantic_horse_analysis_verified": False,
            "verified_playback_seconds": 0, "whole_video_review_verified": False,
            "limitations": ["Sparse frames do not prove continuous playback or whole-video review.",
                "Pixel changes can be camera movement; gait, interference and horse identity are not inferred.",
                "Frame times are index/fps approximations; variable-frame-rate timing is not certified.",
                "Observations are explicit reviewer notes, not automatically verified findings."]})
        if not notes:
            record.update({"pre_race_eligible": False, "pre_race_note": "FRAME_SAMPLES_NOT_REVIEWED"})
        return save_record(output / "evidence.json", record)
    finally:
        capture.release()
