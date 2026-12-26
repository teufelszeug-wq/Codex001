"""Regression tests against the actual publication entry point, without network."""
import ast
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import tempfile
import unittest
from zoneinfo import ZoneInfo

# This dedicated CI suite runs with no PYTHONPATH or third-party packages.
# Import only the stdlib storage/config helpers needed by the extracted AST.
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
from prism_paper.storage import write_paper_json_bytes, PaperStorageAdmissionError
from storage_policy import load_storage_policy

SOURCE = ROOT / "scripts" / "publish_newspaper.py"

class PublicationRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        names = {"read", "sha", "save", "review", "publish"}
        module = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 11, 29, 0, 0, tzinfo=dt.timezone.utc)
        self.ns = dict(Path=Path, json=json, hashlib=hashlib, os=os, datetime=Clock,
                       timezone=dt.timezone, JST=ZoneInfo("Asia/Tokyo"), re=__import__("re"), STAGES=["QA"],
                       write_paper_json_bytes=write_paper_json_bytes, load_storage_policy=load_storage_policy,
                       PaperStorageAdmissionError=PaperStorageAdmissionError)
        exec(compile(module, str(SOURCE), "exec"), self.ns)
        self.args = SimpleNamespace(resume=self.root, race_id="20261129-JRA-TOKYO-12",
            history=self.root, reviewed_pages="1", visual_review="fixture review", reviewer="test")
        self.state = self.root / "publication-state.json"

    def test_published_resume_and_review_rejected_without_mutation(self):
        for status in ("PUBLISHED", "PROVISIONAL_PUBLISHED"):
            self.state.write_text(json.dumps(dict(status=status, race_id=self.args.race_id, history=str(self.root))))
            before = self.state.read_bytes()
            for method in ("publish", "review"):
                with self.assertRaisesRegex(ValueError, "immutable"):
                    self.ns[method](self.args)
                self.assertEqual(before, self.state.read_bytes())

    def test_forecast_and_issue_windows_are_independent(self):
        artifact = self.root / "page.png"
        artifact.write_bytes(b"fixture")
        artifacts = [dict(path=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())]
        payload = self.root / "inputs.json"
        for saved, expected in (("2026-11-28T21:00:00+09:00", "PRE_DAY"),
                                ("2026-11-29T15:40:00+09:00", "POST_RACE"),
                                ("2026-11-29T09:00:00+09:00", "RACE_DAY_PRE")):
            payload.write_text(json.dumps(dict(card=dict(off_at="2026-11-29T15:40:00+09:00"), forecast=dict(saved_at=saved))))
            self.state.write_text(json.dumps(dict(race_id=self.args.race_id, status="PENDING_VISUAL_REVIEW",
                checklist={"QA": True}, pages=1, artifacts=artifacts, scope="RECORDED_LOCAL_SPECIALISTS", paper_inputs=str(payload))))
            result = self.ns["review"](self.args)
            self.assertEqual(result["forecast_window"], expected)
            self.assertEqual(result["newspaper_window"], "RACE_DAY_PRE")
            self.assertFalse(result["pre_day_complete"])


    def test_invalid_artifacts_rejected_without_mutation(self):
        artifact = self.root / "page.png"
        artifact.write_bytes(b"fixture")
        good = dict(path=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
        for pages, artifacts, message in (
            (1, [], "rendered artifacts"),
            (1, [dict(good, sha256="0"*64)], "changed after QA"),
            (1, [dict(good, path=str(self.root / "missing.png"))], "changed after QA"),
        ):
            with self.subTest(pages=pages, artifacts=artifacts):
                self.state.write_text(json.dumps(dict(race_id=self.args.race_id,
                    status="PENDING_VISUAL_REVIEW", checklist={"QA": True},
                    pages=pages, artifacts=artifacts)))
                before = self.state.read_bytes()
                with self.assertRaisesRegex(ValueError, message):
                    self.ns["review"](self.args)
                self.assertEqual(before, self.state.read_bytes())

    def test_provisional_pre_day_is_not_complete(self):
        class EarlierClock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 11, 28, 12, 0, tzinfo=dt.timezone.utc)
        self.ns["datetime"] = EarlierClock
        artifact = self.root / "page.png"
        artifact.write_bytes(b"fixture")
        payload = self.root / "inputs.json"
        payload.write_text(json.dumps(dict(card=dict(off_at="2026-11-29T15:40:00+09:00"),
            forecast=dict(saved_at="2026-11-28T20:00:00+09:00"))))
        for scope, expected in (("UNVERIFIED", False), ("RECORDED_LOCAL_SPECIALISTS", True)):
            self.state.write_text(json.dumps(dict(race_id=self.args.race_id,
                status="PENDING_VISUAL_REVIEW", checklist={"QA": True}, pages=1,
                artifacts=[dict(path=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())],
                scope=scope, paper_inputs=str(payload))))
            result = self.ns["review"](self.args)
            self.assertEqual(result["forecast_window"], "PRE_DAY")
            self.assertEqual(result["newspaper_window"], "PRE_DAY")
            self.assertEqual(result["pre_day_complete"], expected)


if __name__ == "__main__":
    unittest.main()
