"""Synthetic RAM-only checks of the Python saved-handoff receipt boundary.

The fake child is deliberate: these cases verify rejection of malformed child
metadata, not the Node ledger validators or any real forecast/training credit.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_paper_handoff as handoff


class SavedPaperHandoffReceipt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="prism-handoff-receipt-SYNTHETIC-", dir="/dev/shm")
        self.addCleanup(self.tmp.cleanup)
        self.history = Path(self.tmp.name)
        self.race = "20301115-JRA-KYOTO-11"
        self.folder = self.history / self.race
        self.folder.mkdir()
        self.initial = {"content_sha256": "a" * 64, "version": 1,
                        "saved_at": "2030-11-14T09:00:00Z", "off_at": "2030-11-15T06:40:00Z",
                        "metadata": {"phase": "PRELIMINARY", "input_sha256": "d" * 64},
                        "records": [{"execution_id": f"SYNTHETIC-initial-{i}"} for i in range(19)]}
        self.meeting = {"opened_at": "2030-11-14T09:01:00Z", "recorded_at": "2030-11-14T09:02:00Z",
                        "topics": [{"id": key, "turns": [None] * 3}
                                   for key in ("DIAGNOSIS", "COURSE", "INFORMATION", "CASE", "BETS")]}
        self.final = {"content_sha256": "c" * 64, "version": 2, "saved_at": "2030-11-14T09:03:00Z",
                      "previous_sha256": self.initial["content_sha256"],
                      "metadata": {"phase": "FINAL", "roundtable_sha256": "b" * 64,
                                   "input_sha256": "d" * 64},
                      "records": [{"execution_id": f"SYNTHETIC-final-{i}"} for i in range(19)]}
        self.report = self.receipt()

    def source(self, name, value):
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        path = self.folder / name
        path.write_bytes(data)
        return {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def receipt(self, declarations=False):
        initial = deepcopy(self.initial)
        if declarations:
            initial.pop("version")
            initial.pop("metadata")
        source = {"initial_source": self.source("declarations-v1.json" if declarations else "v1.json", initial),
                  "roundtable_source": self.source("declarations-roundtable-v1.json" if declarations else "roundtable-v1.json", self.meeting),
                  "final_source": None if declarations else self.source("v2.json", self.final),
                  "initial_content_sha256": "a" * 64, "final_content_sha256": None if declarations else "c" * 64,
                  "roundtable_sha256": "b" * 64,
                  "initial_saved_at": initial["saved_at"], "initial_off_at": initial["off_at"],
                  "roundtable_opened_at": self.meeting["opened_at"],
                  "roundtable_recorded_at": self.meeting["recorded_at"],
                  "final_saved_at": None if declarations else self.final["saved_at"],
                  "initial_version": 1, "initial_phase": "DECLARATIONS" if declarations else "PRELIMINARY",
                  "final_version": None if declarations else 2, "final_phase": None if declarations else "FINAL",
                  "initial_validation": "verifyDeclarations + current roster" if declarations else
                      "verifyForecastRecord + verifyForecastLedger + current roster",
                  "roundtable_validation": "validateRoundtable",
                  "final_validation": None if declarations else
                      "verifyForecastRecord + verifyForecastLedger + current roster + FINAL phase + initial/meeting binding",
                  "comparison_validation": None if declarations else "compareFinalForecasts JSON semantics equality"}
        return {"schema": "prism.saved_paper_handoff/v1", "status": "VERIFIED_SAVED_HANDOFF_CONTRACT",
                "release_status": "UNVERIFIED", "scope": "SAVED_DECLARATIONS_PREVIEW_ONLY" if declarations else "SAVED_INITIAL_MEETING_FINAL_ONLY",
                "layout_status": "DECLARATIONS_PREVIEW_ONLY" if declarations else "VERIFIED_SAVED_FINAL",
                "race_id": self.race, "declarations": declarations, "inspected_at": "2030-11-14T10:00:00Z",
                "source": source, "forecaster_count": 19,
                "topics": [{"id": row["id"], "turn_count": len(row["turns"])} for row in self.meeting["topics"]],
                "turns": 15, "comparison_rows": 0 if declarations else 19,
                "live_character_verification": "UNVERIFIED", "official_card_raw_verification": "UNVERIFIED",
                "semantic_content_verification": "UNVERIFIED", "independent_dialogue_verified": False,
                "training_verified": False, "new_dialogue_turns": 0, "verified_training_codepoints": 0,
                "model_updates": 0, "papers_generated": 0}

    def child(self, report=None, *, stdout=None, stderr=b"", returncode=0):
        if stdout is None:
            stdout = json.dumps(self.report if report is None else report).encode("utf-8")
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    def rejected(self, report=None, **response):
        with patch.object(handoff.subprocess, "run", return_value=self.child(report, **response)):
            with self.assertRaisesRegex(ValueError, "^saved paper handoff failed: invalid child response or saved source contract$"):
                handoff.inspect_saved(self.history, self.race)

    def main(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["build_paper_handoff.py", "--history", str(self.history),
                                      "--race-id", self.race, *arguments]), redirect_stdout(out), redirect_stderr(err):
            try:
                code = handoff.main()
            except SystemExit as error:
                code = error.code
        return code, out.getvalue(), err.getvalue()

    def test_valid_metadata_binds_actual_bytes_and_uses_readonly_child(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with patch.dict(os.environ, {"NODE": "SYNTHETIC-node", "PRISM_OPERATIONS_CONFIG": "/SYNTHETIC/missing"}), \
                patch.object(handoff.subprocess, "run", return_value=self.child()) as run:
            self.assertEqual(handoff.inspect_saved(self.history, self.race), self.report)
        args, options = run.call_args
        self.assertEqual(args[0][0], "SYNTHETIC-node")
        self.assertEqual(args[0][-4:], ["--history", str(self.history), "--race", self.race])
        self.assertEqual(options["env"]["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(options["timeout"], 30)
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.iterdir()}, before)

    def test_declaration_preview_does_not_require_or_certify_final(self):
        report = self.receipt(declarations=True)
        (self.folder / "v2.json").unlink()
        with patch.object(handoff.subprocess, "run", return_value=self.child(report)) as run:
            self.assertEqual(handoff.inspect_saved(self.history, self.race, True), report)
        self.assertEqual(run.call_args.args[0][-1], "--declarations")
        self.assertEqual(report["comparison_rows"], 0)

    def test_extra_prose_field_rejected(self):
        report = deepcopy(self.report); report["article"] = "SYNTHETIC private prose"
        self.rejected(report)

    def test_boolean_count_is_not_an_integer(self):
        report = deepcopy(self.report); report["turns"] = True
        self.rejected(report)

    def test_duplicate_top_level_key_rejected(self):
        data = json.dumps(self.report)
        self.rejected(stdout=("{\"race_id\":\"SYNTHETIC-other\"," + data[1:]).encode())

    def test_duplicate_nested_key_rejected(self):
        data = json.dumps(self.report).replace('"roundtable_validation": "validateRoundtable"',
                                              '"roundtable_validation": "validateRoundtable", "roundtable_validation": "validateRoundtable"')
        self.rejected(stdout=data.encode())

    def test_non_json_numeric_constant_rejected(self):
        self.rejected(stdout=json.dumps(self.report).replace('"turns": 15', '"turns": NaN').encode())

    def test_overdeep_json_child_receipt_is_a_generic_failure(self):
        # Within the 100 kB response limit, yet beyond supported parser depth.
        self.rejected(stdout=b"[" * 20000 + b"0" + b"]" * 20000)

    def test_release_verification_claim_rejected(self):
        report = deepcopy(self.report); report["release_status"] = "VERIFIED"
        self.rejected(report)

    def test_training_credit_rejected(self):
        report = deepcopy(self.report); report["verified_training_codepoints"] = 1
        self.rejected(report)

    def test_wrong_fixed_source_filename_rejected(self):
        report = deepcopy(self.report); report["source"]["final_source"]["path"] = str(self.folder / "v3.json")
        self.rejected(report)

    def test_source_digest_mismatch_rejected(self):
        report = deepcopy(self.report); report["source"]["final_source"]["sha256"] = "f" * 64
        self.rejected(report)

    def test_source_changed_after_child_validation_rejected(self):
        def changed(*args, **kwargs):
            (self.folder / "v2.json").write_bytes(b'{"SYNTHETIC":"changed"}')
            return self.child()
        with patch.object(handoff.subprocess, "run", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "saved paper handoff failed"):
                handoff.inspect_saved(self.history, self.race)

    def test_child_stderr_is_rejected_without_private_echo(self):
        self.rejected(stderr=b"SYNTHETIC private malformed source text")

    def test_child_timeout_is_a_generic_failure(self):
        with patch.object(handoff.subprocess, "run", side_effect=subprocess.TimeoutExpired("SYNTHETIC", 30)):
            with self.assertRaisesRegex(ValueError, "saved paper handoff failed"):
                handoff.inspect_saved(self.history, self.race)

    def test_naive_inspection_timestamp_rejected(self):
        report = deepcopy(self.report); report["inspected_at"] = "2030-11-14T10:00:00"
        self.rejected(report)

    def test_arbitrary_validator_receipt_rejected(self):
        report = deepcopy(self.report); report["source"]["comparison_validation"] = "SYNTHETIC unsupported validator"
        self.rejected(report)

    def test_preview_cannot_return_a_final_descriptor(self):
        report = self.receipt(declarations=True)
        report["source"]["final_source"] = self.report["source"]["final_source"]
        with patch.object(handoff.subprocess, "run", return_value=self.child(report)):
            with self.assertRaisesRegex(ValueError, "saved paper handoff failed"):
                handoff.inspect_saved(self.history, self.race, True)

    def test_current_cli_refuses_out_before_child_or_writes(self):
        target = self.history / "SYNTHETIC-new-directory" / "handoff.json"
        with patch.object(handoff.subprocess, "run") as run:
            code, stdout, stderr = self.main("--saved-contract", "--out", str(target))
        self.assertEqual((code, stdout), (2, "")); self.assertIn("stdout-only", stderr)
        run.assert_not_called(); self.assertFalse(target.parent.exists())

    def test_declarations_flag_requires_current_mode(self):
        with patch.object(handoff.subprocess, "run") as run, patch.object(handoff, "inspect") as legacy:
            code, stdout, stderr = self.main("--declarations")
        self.assertEqual((code, stdout), (2, "")); self.assertIn("requires --saved-contract", stderr)
        run.assert_not_called(); legacy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
