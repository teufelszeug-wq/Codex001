"""Synthetic RAM-only acceptance of archive navigation and asset boundaries."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from prism_beta.archive import list_races, race_detail, resolve_asset


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="prism-beta-SYNTHETIC-", dir="/dev/shm")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.history = self.root / "history"
        self.papers = self.root / "papers"
        self.history.mkdir()
        self.papers.mkdir()
        self.race = "20301115-JRA-KYOTO-11"
        self.folder = self.history / self.race
        self.folder.mkdir()
        self.card = {"schema": "prism.official_racecard/v1", "race_id": self.race, "race_name": "合成レース<script>",
                     "venue": "京都", "off_at": "2030-11-15T15:40:00+09:00", "source_verified": True,
                     "source_sha256": "a" * 64, "captured_at": "2030-11-14T08:00:00Z",
                     "raw_source_path": "/SYNTHETIC/private/source.html",
                     "runners": [{"horse_no": 1, "horse_name": "合成馬", "frame_no": 1, "jockey_name": "合成騎手"}]}
        self.write(self.folder / "racecard.json", self.card)
        for number, phase in [(1, "PRELIMINARY"), (2, "FINAL"), (3, "UPDATE")]:
            forecast = {"schema": "prism.forecast_history/v1", "race_id": self.race, "race_name": self.card["race_name"],
                        "version": number, "off_at": self.card["off_at"], "saved_at": f"2030-11-14T09:0{number}:00Z",
                        "status": "PRE_UNATTESTED", "metadata": {"phase": phase, "source_sha256": self.card["source_sha256"],
                         "captured_at": self.card["captured_at"], "input_sha256": "b" * 64}, "runners": self.card["runners"],
                        "records": [{"forecaster_id": f"specialist-{i}", "display_name": f"担当{i}",
                                     "diagnoses": [{"horse_no": 1, "horse_name": "合成馬", "reason": "全頭診断の原文", "mark": "◎"}],
                                     "picks": [{"horse_no": 1, "mark": "◎"}],
                                     "tickets": [{"type": "WIN", "horse_nos": [1], "stake_yen": 100}],
                                     "review_reason": "結論の原文", "win_probabilities": {"1": 1.0},
                                     "execution": {"private_path": "/SYNTHETIC/private/execution"}} for i in range(19)]}
            self.write(self.folder / f"v{number}.json", forecast)
        self.write(self.folder / "roundtable-v1.json", {"race_id": self.race, "mode": "saved_synthetic",
                   "topics": [{"id": "DIAGNOSIS", "title": "全頭診断", "turns": [
                       {"turn_id": "one", "speaker_id": "specialist-0", "name": "担当0", "text": "座談会の原文<script>"}]}]})
        self.write(self.folder / "settlement-v2-test.json", {"race_id": self.race, "forecast_version": 2,
                   "summary": [{"forecaster_id": "specialist-0", "stake_yen": 100, "payout_yen": 250, "profit_yen": 150}]})
        self.write(self.folder / "post-race-review-v2-test.json", {"race_id": self.race, "forecast_version": 2,
                   "forecasters": [{"forecaster_id": "specialist-0", "name": "担当0", "profit_yen": 150}]})
        self.edition = self.papers / self.race / "20301114T100000Z"
        self.asset = self.edition / "attempt-01" / "paper" / "PRISM_M_PAPER.pdf"
        self.asset.parent.mkdir(parents=True)
        self.asset.write_bytes(b"%PDF-1.7\nSYNTHETIC-BETA-ARCHIVE\n")
        self.state = {"race_id": self.race, "status": "PUBLISHED", "published_at": "2030-11-14T10:00:00Z", "pages": 1,
                      "forecast_saved_at": "2030-11-14T09:02:00Z", "visual_review": {"reviewer": "synthetic", "pages": [1],
                       "note": "SYNTHETIC full-page review", "reviewed_at": "2030-11-14T10:00:00Z",
                       "artifact_sha256s": [hashlib.sha256(self.asset.read_bytes()).hexdigest()]},
                      "artifacts": [{"path": str(self.asset), "bytes": self.asset.stat().st_size,
                                     "sha256": hashlib.sha256(self.asset.read_bytes()).hexdigest()}]}
        self.write(self.edition / "publication-state.json", self.state)

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def snapshot(self):
        return {str(path.relative_to(self.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.root.rglob("*") if path.is_file() and not path.is_symlink()}

    def test_complete_archive_flow_preserves_all_saved_products_and_bytes(self):
        before = self.snapshot()
        index = list_races(self.history, query="京都", date="2030-11-15", limit=1)
        self.assertEqual(index["total"], 1)
        row = index["races"][0]
        self.assertEqual((row["latest_version"], row["forecaster_count"], row["phase"]), (3, 19, "UPDATE"))
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(detail["errors"], [])
        self.assertEqual(detail["selected_version"], 3)
        self.assertEqual(detail["forecast"]["phase"], "UPDATE")
        self.assertEqual(detail["final_forecast"]["version"], 2)
        self.assertEqual(len(detail["forecast"]["records"]), 19)
        self.assertEqual(detail["forecast"]["records"][18]["diagnoses"][0]["reason"], "全頭診断の原文")
        self.assertEqual(detail["roundtable"]["topics"][0]["turns"][0]["text"], "座談会の原文<script>")
        self.assertEqual(detail["settlements"][0]["summary"][0]["profit_yen"], 150)
        self.assertEqual(detail["reviews"][0]["forecasters"][0]["name"], "担当0")
        artifact = detail["papers"][0]["artifacts"][0]
        self.assertEqual(resolve_asset(self.papers, artifact["token"]), self.asset)
        self.assertEqual(self.snapshot(), before)

    def test_explicit_final_does_not_select_later_update_or_candidate(self):
        self.write(self.folder / "final-candidate.json", {"race_name": "MUST NOT SELECT"})
        detail = race_detail(self.history, self.papers, self.race, version=2)
        self.assertEqual(detail["forecast"]["phase"], "FINAL")
        self.assertEqual(detail["latest_forecast"]["phase"], "UPDATE")
        self.assertEqual([row["version"] for row in detail["versions"]], [1, 2, 3])
        with self.assertRaises(ValueError):
            race_detail(self.history, self.papers, self.race, version=4)

    def test_reviews_preserve_each_saved_version_provenance_without_adoption_or_backfill(self):
        expected = {}
        for version, source, normalization in ((2, "c" * 64, 1), (3, "d" * 64, 2)):
            review = {"schema": "prism.post_race_review/v1", "race_id": self.race,
                      "forecast_version": version, "forecast_sha256": str(version) * 64,
                      "result_source_sha256": source, "result_normalization_version": normalization,
                      "forecasters": [{"forecaster_id": f"specialist-{i}", "name": f"担当{i}",
                          "execution_id": f"SYNTHETIC-v{version}-{i}",
                          "top_pick_result": None if i % 2 else {"horse_no": 1, "horse_name": "合成馬", "finish": version},
                          "winners": [{"horse_no": 2, "horse_name": "合成勝馬", "mark": "△", "score": 70 + version}],
                          "skip_reason": f"v{version}予想時の見送り理由" if i % 2 else None,
                          "stake_yen": 0 if i % 2 else 100, "payout_yen": 0, "profit_yen": 0 if i % 2 else -100}
                         for i in range(19)]}
            if version == 2:
                review["reviewed_at"] = "2030-11-15T16:00:00+09:00"
            expected[version] = review
            self.write(self.folder / f"post-race-review-v{version}-test.json", review)
        self.write(self.folder / "learning-feedback-v3-test.json", {"adopted": True, "candidate": "NOT_A_SAVED_REVIEW"})
        before = self.snapshot()
        detail = race_detail(self.history, self.papers, self.race, version=2)
        self.assertEqual(detail["selected_version"], 2)
        reviews = {review["forecast_version"]: review for review in detail["reviews"]}
        self.assertEqual(set(reviews), {2, 3})
        for version, saved in expected.items():
            displayed = reviews[version]
            for field in ("forecast_sha256", "result_source_sha256", "result_normalization_version", "forecasters"):
                self.assertEqual(displayed[field], saved[field])
            self.assertEqual(displayed["verification"], "SAVED_CLAIM_ONLY")
            self.assertNotIn("adopted", displayed)
            self.assertNotIn("candidate", displayed)
        self.assertNotIn("reviewed_at", reviews[3])
        self.assertIsNone(reviews[2]["forecasters"][1]["top_pick_result"])
        self.assertEqual(self.snapshot(), before)

    def test_postrace_display_names_use_only_each_hash_matched_saved_forecast(self):
        saved = {}
        for version in (2, 3):
            forecast = json.loads((self.folder / f"v{version}.json").read_text())
            forecast["content_sha256"] = str(version) * 64
            for record in forecast["records"]:
                record["display_name"] = f"保存v{version}-{record['forecaster_id']}"
            self.write(self.folder / f"v{version}.json", forecast)
            settlement = {"race_id": self.race, "forecast_version": version,
                          "forecast_sha256": forecast["content_sha256"],
                          "summary": [{"forecaster_id": "specialist-0", "display_name": "精算原文名",
                                       "stake_yen": 100, "payout_yen": 0, "profit_yen": -100}]}
            review = {"race_id": self.race, "forecast_version": version,
                      "forecast_sha256": forecast["content_sha256"],
                      "forecasters": [{"forecaster_id": "specialist-0", "name": "反省原文名"}]}
            self.write(self.folder / f"settlement-v{version}-test.json", settlement)
            self.write(self.folder / f"post-race-review-v{version}-test.json", review)
            saved[version] = (settlement, review)
        before = self.snapshot()
        for selected in (2, 3, 2):
            detail = race_detail(self.history, self.papers, self.race, version=selected)
            for key, position, content in (("settlements", 0, "summary"), ("reviews", 1, "forecasters")):
                records = {record["forecast_version"]: record for record in detail[key]}
                self.assertEqual(set(records), {2, 3})
                for version, record in records.items():
                    self.assertEqual(record["forecast_display_names"]["specialist-0"],
                                     f"保存v{version}-specialist-0")
                    self.assertEqual(record["forecast_name_binding"], "MATCHED_SAVED_FORECAST_METADATA")
                    self.assertEqual(record[content], saved[version][position][content])
                    self.assertEqual(record["verification"], "SAVED_CLAIM_ONLY")
        self.assertEqual(self.snapshot(), before)

    def test_postrace_display_names_fail_closed_for_invalid_version_hash_or_name(self):
        forecast = json.loads((self.folder / "v2.json").read_text())
        forecast["content_sha256"] = "c" * 64
        self.write(self.folder / "v2.json", forecast)
        valid = {"race_id": self.race, "forecast_version": 2, "forecast_sha256": "c" * 64,
                 "summary": [{"forecaster_id": "specialist-0", "display_name": "精算原文名"}],
                 "forecasters": [{"forecaster_id": "specialist-0", "name": "反省原文名"}]}
        missing = object()
        cases = [("forecast_version", value) for value in (missing, None, True, "2", 2.0, 0, -1, 4)]
        cases += [("forecast_sha256", value) for value in (missing, None, False, 2, [], "", "c", "C" * 64, "d" * 64)]
        for field, value in cases:
            with self.subTest(field=field, value="MISSING" if value is missing else value):
                record = dict(valid)
                if value is missing:
                    record.pop(field)
                else:
                    record[field] = value
                self.write(self.folder / "settlement-v2-test.json", record)
                self.write(self.folder / "post-race-review-v2-test.json", record)
                detail = race_detail(self.history, self.papers, self.race, version=3)
                for key in ("settlements", "reviews"):
                    self.assertEqual(detail[key][0]["forecast_display_names"], {})
                    self.assertEqual(detail[key][0]["forecast_name_binding"], "UNVERIFIED")
        for value in (missing, None, False, [], "", "c", "C" * 64, "d" * 64):
            with self.subTest(forecast_content_sha256="MISSING" if value is missing else value):
                changed = dict(forecast)
                if value is missing:
                    changed.pop("content_sha256")
                else:
                    changed["content_sha256"] = value
                self.write(self.folder / "v2.json", changed)
                self.write(self.folder / "settlement-v2-test.json", valid)
                self.write(self.folder / "post-race-review-v2-test.json", valid)
                detail = race_detail(self.history, self.papers, self.race, version=3)
                for key in ("settlements", "reviews"):
                    self.assertEqual(detail[key][0]["forecast_display_names"], {})
                    self.assertEqual(detail[key][0]["forecast_name_binding"], "UNVERIFIED")
        forecast["records"][0]["forecaster_id"] = ["invalid ID"]
        forecast["records"][1]["display_name"] = {"invalid": "name"}
        forecast["records"][2]["display_name"] = ""
        self.write(self.folder / "v2.json", forecast)
        detail = race_detail(self.history, self.papers, self.race, version=3)
        for key in ("settlements", "reviews"):
            names = detail[key][0]["forecast_display_names"]
            self.assertNotIn("specialist-0", names)
            self.assertNotIn("specialist-1", names)
            self.assertNotIn("specialist-2", names)
            self.assertEqual(names["specialist-3"], "担当3")
            self.assertTrue(all(isinstance(identifier, str) and isinstance(name, str)
                                for identifier, name in names.items()))

    def test_selected_card_requires_its_recorded_timezone_aware_capture(self):
        forecast = json.loads((self.folder / "v3.json").read_text())
        missing = object()
        values = (missing, None, "", " ", False, 0, [], {}, "not-a-time", "2030-11-14",
                  "2030-11-14T08:00:00", "2030-11-14T08:00:00+99:00")
        for value in values:
            with self.subTest(captured_at="MISSING" if value is missing else value):
                changed = dict(forecast, metadata=dict(forecast["metadata"]))
                if value is missing:
                    changed["metadata"].pop("captured_at")
                else:
                    changed["metadata"]["captured_at"] = value
                self.write(self.folder / "v3.json", changed)
                # Even equal malformed captures cannot establish this binding.
                self.write(self.folder / "racecard-v3.json", dict(self.card, captured_at=value)
                           if value is not missing else dict(self.card))
                detail = race_detail(self.history, self.papers, self.race, version=3)
                self.assertIsNone(detail["card"])
                self.assertIn("SELECTED_FORECAST_CAPTURE_NOT_BOUND",
                              [issue["reason"] for issue in detail["errors"]])
        self.write(self.folder / "v3.json", forecast)
        self.write(self.folder / "racecard-v3.json", self.card)
        before = self.snapshot()
        detail = race_detail(self.history, self.papers, self.race, version=3)
        self.assertEqual(detail["card"]["captured_at"], forecast["metadata"]["captured_at"])
        self.assertEqual(detail["card"]["binding"], "MATCHED_SAVED_SOURCE_METADATA")
        self.assertEqual(self.snapshot(), before)

    def test_saved_claims_are_not_promoted_to_verified_contract_or_source(self):
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(detail["verification"]["saved_contract"], "NOT_CHECKED")
        self.assertEqual(detail["verification"]["official_source"], "SAVED_CLAIM_ONLY")
        self.assertTrue(detail["card"]["source_verified"])
        self.assertNotIn("raw_source_path", detail["card"])
        self.assertNotIn("execution", detail["forecast"]["records"][0])

    def test_selected_version_uses_its_exact_card_not_base_or_other_version(self):
        latest = json.loads((self.folder / "v3.json").read_text())
        latest["metadata"].update(source_sha256="c" * 64, captured_at="2030-11-15T09:00:00Z")
        self.write(self.folder / "v3.json", latest)
        updated = dict(self.card, source_sha256="c" * 64, captured_at="2030-11-15T09:00:00Z",
                       track_condition="HEAVY")
        name = "racecard-v3-source-" + "c" * 64 + "-" + "d" * 16 + ".json"
        self.write(self.folder / name, updated)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(detail["card"]["track_condition"], "HEAVY")
        self.assertEqual(detail["card"]["captured_at"], detail["forecast"]["captured_at"])
        self.assertEqual(detail["card"]["binding"], "MATCHED_SAVED_SOURCE_METADATA")
        final = race_detail(self.history, self.papers, self.race, version=2)
        self.assertEqual(final["card"]["source_sha256"], "a" * 64)
        (self.folder / name).unlink()
        missing = race_detail(self.history, self.papers, self.race)
        self.assertIsNone(missing["card"])
        self.assertIn("SELECTED_FORECAST_RACECARD_MISSING", [issue["reason"] for issue in missing["errors"]])

    def test_ambiguous_normalized_cards_with_same_capture_are_not_selected(self):
        self.write(self.folder / "racecard-v3.json", dict(self.card, track_condition="HEAVY"))
        detail = race_detail(self.history, self.papers, self.race)
        self.assertIsNone(detail["card"])
        self.assertIn("SELECTED_FORECAST_RACECARD_AMBIGUOUS", [issue["reason"] for issue in detail["errors"]])

    def test_corrupt_latest_is_visible_and_never_disguised_as_v2_success(self):
        (self.folder / "v3.json").write_bytes(b"not JSON")
        row = list_races(self.history)["races"][0]
        self.assertEqual(row["status"], "UNVERIFIED")
        self.assertEqual(row["latest_version"], 3)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertIsNone(detail["forecast"])
        self.assertIsNone(detail["latest_forecast"])
        self.assertEqual(detail["final_forecast"]["version"], 2)
        self.assertTrue(detail["errors"])

    def test_missing_meeting_and_incomplete_roster_retain_other_product_content(self):
        (self.folder / "roundtable-v1.json").unlink()
        value = json.loads((self.folder / "v3.json").read_text())
        value["records"].pop()
        value["records"][0]["tickets"][0]["stake_yen"] = 50
        self.write(self.folder / "v3.json", value)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertIsNone(detail["roundtable"])
        self.assertEqual(len(detail["forecast"]["records"]), 18)
        reasons = {issue["reason"] for issue in detail["errors"]}
        self.assertIn("MISSING_SAVED_RECORD", reasons)
        self.assertIn("INCOMPLETE_FORECASTER_ROSTER", reasons)
        self.assertIn("INVALID_100_YEN_TICKETS", reasons)

    def test_pending_paper_and_unlisted_file_have_no_download_link(self):
        pending = self.papers / self.race / "20301114T110000Z"
        state = dict(self.state, status="PENDING", published_at=None)
        self.write(pending / "publication-state.json", state)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(len(detail["papers"]), 1)
        unlisted = self.edition / "secret.pdf"
        unlisted.write_bytes(b"secret")
        token = base64.urlsafe_b64encode(str(unlisted.relative_to(self.papers)).encode()).decode().rstrip("=")
        with self.assertRaises(ValueError):
            resolve_asset(self.papers, token)

    def test_saved_sunday_branch_and_printed_version_are_navigable(self):
        race_papers = self.papers / self.race
        branch = self.papers / "sunday-final"
        branch.mkdir()
        race_papers.rename(branch / self.race)
        self.edition = branch / self.race / self.edition.name
        self.asset = self.edition / "attempt-01" / "paper" / "PRISM_M_PAPER.pdf"
        self.state["artifacts"][0]["path"] = str(self.asset)
        payload_path = self.edition / "attempt-01" / "newspaper-inputs.json"
        forecast = json.loads((self.folder / "v2.json").read_text())
        self.write(payload_path, {"race_id": self.race, "forecast": forecast})
        self.state["paper_inputs"] = str(payload_path)
        self.write(self.edition / "publication-state.json", self.state)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(len(detail["papers"]), 1)
        paper = detail["papers"][0]
        self.assertEqual(paper["forecast_version"], 2)
        self.assertEqual(paper["forecast_phase"], "FINAL")
        self.assertEqual(detail["forecast"]["version"], 3)
        self.assertEqual(resolve_asset(self.papers, paper["artifacts"][0]["token"]), self.asset)

    def test_modified_published_asset_loses_link_and_remains_unverified(self):
        token = race_detail(self.history, self.papers, self.race)["papers"][0]["artifacts"][0]["token"]
        self.asset.write_bytes(b"changed")
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(detail["papers"][0]["artifacts"], [])
        self.assertIn("UNVERIFIED_PUBLICATION_ASSET", [issue["reason"] for issue in detail["errors"]])
        with self.assertRaises(ValueError):
            resolve_asset(self.papers, token)

    def test_published_claim_without_complete_saved_signoff_has_no_asset_links(self):
        token = race_detail(self.history, self.papers, self.race)["papers"][0]["artifacts"][0]["token"]
        for review in (None, {"reviewer": "synthetic", "pages": [1]},
                       dict(self.state["visual_review"], artifact_sha256s=["f" * 64]),
                       dict(self.state["visual_review"], reviewed_at="2030-11-14T10:00:00")):
            self.write(self.edition / "publication-state.json", dict(self.state, visual_review=review))
            detail = race_detail(self.history, self.papers, self.race)
            self.assertEqual(detail["papers"][0]["status"], "UNVERIFIED")
            self.assertEqual(detail["papers"][0]["artifacts"], [])
            self.assertIn("UNVERIFIED_SAVED_VISUAL_SIGNOFF", [issue["reason"] for issue in detail["errors"]])
            with self.assertRaises(ValueError):
                resolve_asset(self.papers, token)

    def test_traversal_and_symlink_paths_are_rejected(self):
        for race in ("../outside", self.race + "/../escape", "20309999-JRA-KYOTO-11"):
            with self.assertRaises(ValueError):
                race_detail(self.history, self.papers, race)
        relative = "../outside.pdf"
        token = base64.urlsafe_b64encode(relative.encode()).decode().rstrip("=")
        with self.assertRaises(ValueError):
            resolve_asset(self.papers, token)
        original = self.asset.read_bytes()
        self.asset.unlink()
        outside = self.root / "outside.pdf"
        outside.write_bytes(original)
        self.asset.symlink_to(outside)
        detail = race_detail(self.history, self.papers, self.race)
        self.assertEqual(detail["papers"][0]["artifacts"], [])
        (self.folder / "v3.json").unlink()
        (self.folder / "v3.json").symlink_to(self.folder / "v2.json")
        self.assertIsNone(race_detail(self.history, self.papers, self.race)["forecast"])

    def test_identity_mismatch_duplicate_keys_and_invalid_pagination_are_not_success(self):
        (self.folder / "v3.json").write_text('{"race_id":"wrong","race_id":"wrong"}', encoding="utf-8")
        self.assertEqual(list_races(self.history)["races"][0]["status"], "UNVERIFIED")
        for kwargs in ({"limit": 0}, {"limit": 501}, {"offset": -1}, {"limit": True}, {"date": "tomorrow"}):
            with self.assertRaises(ValueError):
                list_races(self.history, **kwargs)
        self.assertEqual(list_races(self.history, query="不存在")["total"], 0)

    def test_unhashable_forecaster_identity_keeps_corrupt_and_good_races_visible(self):
        value = json.loads((self.folder / "v3.json").read_text())
        other = "20301115-JRA-KYOTO-12"
        self.write(self.history / other / "racecard.json", dict(self.card, race_id=other))
        self.write(self.history / other / "v3.json", dict(value, race_id=other))
        value["records"][0]["forecaster_id"] = {"malformed": "identity"}
        self.write(self.folder / "v3.json", value)
        index = list_races(self.history)
        self.assertEqual(index["total"], 2)
        rows = {row["race_id"]: row for row in index["races"]}
        self.assertEqual(rows[self.race]["status"], "UNVERIFIED")
        self.assertEqual(rows[other]["status"], "SAVED_ARCHIVE")
        self.assertIn("INCOMPLETE_FORECASTER_ROSTER", [issue["reason"] for issue in rows[self.race]["errors"]])
        self.assertEqual(len(race_detail(self.history, self.papers, self.race)["forecast"]["records"]), 19)


if __name__ == "__main__":
    unittest.main()
