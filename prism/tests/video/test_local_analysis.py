"""All videos and horse names in these tests are explicitly synthetic."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from prism_video.local_analysis import digest_file, extract_local_segment, record_reference

NOW = "2026-11-28T12:00:00+00:00"


def metadata():
    return {"race_id": "20261129-JRA-TOKYO-12", "horse_name": "架空検証馬",
        "source_url": "https://example.com/synthetic-only", "source_date": "2026-11-20",
        "video_kind": "RACE", "reviewer": "synthetic-test", "synthetic": True,
        "forecast_cutoff": "2026-11-28T22:00:00+09:00", "prediction_change": None}


@pytest.fixture
def video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    path = tmp_path / "synthetic.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    assert writer.isOpened()
    for n in range(20):
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        frame[:, :, n % 3] = n * 10
        writer.write(frame)
    writer.release()
    return path


def test_reference_remains_reference_only_and_original_is_never_overwritten(tmp_path):
    out = tmp_path / "reference.json"
    record = record_reference(metadata(), out, status="PAGE_ONLY", reason="合成配信ページだけ確認", checked_at=NOW)
    assert record["observations"] == []
    assert record["verified_playback_seconds"] == 0
    assert record["whole_video_review_verified"] is False
    assert record["pre_race_eligible"] is False
    assert record["captured_by_cutoff"] is True
    assert record["material_kind"] == "SYNTHETIC"
    original = out.read_bytes()
    with pytest.raises(FileExistsError):
        record_reference(metadata(), out, status="UNPLAYABLE", reason="合成再生エラー", checked_at=NOW)
    assert out.read_bytes() == original


def test_extracts_real_files_with_boundaries_hashes_and_no_invented_analysis(tmp_path, video):
    result = extract_local_segment(metadata(), video, tmp_path / "frames", start_seconds=.15,
        end_seconds=.95, every_seconds=.2, checked_at=NOW)
    assert result["status"] == "FRAMES_EXTRACTED"
    assert len(result["frames"]) == 4
    assert result["api_requests"] == 0
    assert result["video_sha256"] == digest_file(video)
    assert result["observations"] == []
    assert result["semantic_horse_analysis_verified"] is False
    assert result["verified_playback_seconds"] == 0
    assert result["pre_race_eligible"] is False
    for frame in result["frames"]:
        assert .15 <= frame["approx_seconds"] < .95
        assert Path(frame["path"]).stat().st_size > 0
        assert frame["sha256"] == digest_file(frame["path"])
        assert frame["image_statistics"]["subject_to_camera_motion"] is True


def test_rejects_full_review_claim_even_for_entire_video_range(tmp_path, video):
    with pytest.raises(ValueError, match="cannot prove FULL_REVIEW"):
        extract_local_segment(metadata(), video, tmp_path / "false-full", start_seconds=0,
            end_seconds=2, every_seconds=1, requested_status="FULL_REVIEW", checked_at=NOW)
    assert not (tmp_path / "false-full").exists()


def test_notes_have_explicit_intervals_and_fact_interpretation_separation(tmp_path, video):
    note = {"start_seconds": .2, "end_seconds": .4, "fact": "合成画面の色が変化",
        "interpretation": "実馬の加速や不利とは解釈しない", "prediction_impact": "NO_CHANGE"}
    result = extract_local_segment(metadata(), video, tmp_path / "notes", start_seconds=0,
        end_seconds=1, observations=[note], checked_at=NOW)
    assert result["status"] == "PARTIAL_REVIEW"
    assert result["observations"][0] == note
    assert result["confirmed_intervals"][0]["confirmation_kind"] == "REVIEWER_DECLARED"
    with pytest.raises(ValueError, match="outside extracted"):
        extract_local_segment(metadata(), video, tmp_path / "invalid-notes", start_seconds=0,
            end_seconds=1, observations=[{**note, "end_seconds": 1.1}], checked_at=NOW)


def test_preserves_validated_official_horse_number_for_forecast_input(tmp_path, video):
    result = extract_local_segment({**metadata(), "horse_no": 8}, video,
        tmp_path / "horse-number", start_seconds=0, end_seconds=1, checked_at=NOW)
    assert result["horse_no"] == 8
    for value in (0, -1, True, "8"):
        with pytest.raises(ValueError, match="horse_no"):
            record_reference({**metadata(), "horse_no": value}, tmp_path / "bad-horse.json",
                status="PAGE_ONLY", reason="合成境界試験", checked_at=NOW)


@pytest.mark.parametrize("start,end,every", [(1, 0, 1), (0, 3, 1), (0, 1, 0), (float("nan"), 1, 1)])
def test_invalid_or_past_end_intervals_are_rejected(tmp_path, video, start, end, every):
    with pytest.raises(ValueError):
        extract_local_segment(metadata(), video, tmp_path / "invalid", start_seconds=start,
            end_seconds=end, every_seconds=every, checked_at=NOW)
    assert not (tmp_path / "invalid").exists()


def test_future_and_late_evidence_are_not_mixed_into_prior_forecasts(tmp_path):
    value = metadata()
    value["forecast_cutoff"] = "2026-11-27T22:00:00+09:00"
    result = record_reference(value, tmp_path / "late.json", status="UNPLAYABLE", reason="事後確認", checked_at=NOW)
    assert result["pre_race_eligible"] is False
    with pytest.raises(ValueError, match="publication is after"):
        record_reference({**metadata(), "source_published_at": "2026-11-30T00:00:00Z"},
            tmp_path / "future.json", status="PAGE_ONLY", reason="未来公開", checked_at=NOW)


def test_unknown_dates_and_not_yet_released_references_are_preserved_without_invention(tmp_path):
    unknown = record_reference({**metadata(), "source_date": None}, tmp_path / "unknown.json",
        status="PAGE_ONLY", reason="配信ページのみ、対象映像の日付は未確認", checked_at=NOW)
    assert unknown["source_date"] is None
    assert unknown["source_date_status"] == "UNKNOWN"
    assert unknown["pre_race_eligible"] is False
    future = record_reference({**metadata(), "source_date": "2026-11-29"}, tmp_path / "unreleased.json",
        status="NOT_RELEASED", reason="翌日のパドック映像は未公開", checked_at=NOW)
    assert future["status"] == "NOT_RELEASED"
    assert future["pre_race_eligible"] is False


def test_cli_runs_without_api_key_and_never_downloads_a_remote_video(tmp_path, video):
    root = Path(__file__).resolve().parents[2]
    meta = tmp_path / "metadata.json"
    meta.write_text(json.dumps(metadata(), ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, OPENAI_API_KEY="", PRISM_OPENAI_MODEL="")
    command = [sys.executable, str(root / "scripts/analyze_local_video.py"), "--metadata", str(meta),
        "--video", str(video), "--out", str(tmp_path / "cli"), "--start", "0", "--end", "1"]
    completed = subprocess.run(command, env=env, text=True, capture_output=True, check=False)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["api_requests"] == 0
    with pytest.raises(FileNotFoundError, match="local video"):
        extract_local_segment(metadata(), "https://example.com/not-downloaded.mp4", tmp_path / "remote",
            start_seconds=0, end_seconds=1, checked_at=NOW)
