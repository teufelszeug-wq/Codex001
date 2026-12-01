"""Synthetic behavioral tests; no fabricated data is counted as live learning."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from prism_learning.local_feedback import (
    ingest_feedback, read_feedback_context, read_entity_feedback, build_calibration_candidate, apply_calibration,
)


def fixture(day=1, winner=1, probabilities=None):
    date = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day - 1)
    at = lambda hour: (date + timedelta(hours=hour)).isoformat()
    race = date.strftime("%Y%m%d") + "-JRA-TOKYO-11"
    horse = lambda n: {"horse_no": n, "horse_name": "架空馬" + str(n), "horse_id": str(100 + n),
                       "jockey_id": str(200 + n), "jockey_name": "架空騎手" + str(n)}
    runners = [horse(1), horse(2)]
    record = {"forecaster_id": "SYNTHETIC-SPECIALIST", "execution_id": "synthetic-" + race,
              "execution": {"provider": "local_program", "program_version": "fixture"},
              "mode": "independent_specialist_program", "picks": [{"horse_no": 1, "mark": "◎"}],
              "diagnoses": [{**horse(n), "score": 90 - n, "reason": "合成検証用"} for n in (1, 2)],
              "tickets": [{"type": "WIN", "horse_nos": [1], "stake_yen": 100}]}
    if probabilities is not None:
        record["win_probabilities"] = probabilities
    forecast = {"schema": "prism.forecast_history/v1", "race_id": race, "runners": runners,
                "content_sha256": str(day % 10) * 64, "saved_at": at(10), "off_at": at(11),
                "records": [record]}
    result = {"schema": "prism.official_result/v1", "race_id": race,
              "official_source": "https://www.jra.go.jp/JRADB/accessS.html?CNAME=synthetic",
              "source_sha256": "e" * 64, "published_at": at(12), "published_at_basis": "synthetic-test",
              "finishers": [{**horse(n), "finish": 1 if n == winner else 2, "status": "1" if n == winner else "2"}
                            for n in (1, 2)],
              "payouts": [{"type": "WIN", "horse_nos": [winner], "payout_per_100_yen": 250}],
              "complete_payout_types": ["WIN"]}
    paid = 250 if winner == 1 else 0
    settlement = {"schema": "prism.official_settlement/v1", "race_id": race,
                  "forecast_sha256": forecast["content_sha256"], "official_result_source_sha256": result["source_sha256"],
                  "official_source": result["official_source"], "result_published_at": at(12), "settled_at": at(13),
                  "summary": [{"forecaster_id": record["forecaster_id"], "stake_yen": 100,
                               "payout_yen": paid, "profit_yen": paid - 100}]}
    card = {"race_id": race, "authority": "JRA", "venue": "東京", "course": {"surface": "TURF", "distance_m": 2400},
            "runners": runners}
    return forecast, result, settlement, card, at(14)


def put(db, values):
    f, r, s, c, timestamp = values
    return ingest_feedback(db, f, r, s, card=c, recorded_at=timestamp)


def test_idempotent_import_fixed_yen_metrics_and_entity_history(tmp_path):
    db = tmp_path / "feedback.sqlite"
    values = fixture(probabilities={"1": .8, "2": .2})
    first = put(db, values)
    assert first["created"] is True
    assert put(db, values)["created"] is False
    context = read_feedback_context(db, as_of="2026-01-02T10:00:00+00:00", current_race_id="SYNTHETIC-NEXT")
    assert len(context["reviews"]) == 1
    review = context["reviews"][0]
    assert review["metrics"]["brier_score"] == pytest.approx(.08)
    assert review["metrics"]["log_loss"] == pytest.approx(-math.log(.8))
    assert context["condition_performance"][0]["profit_yen"] == 150
    assert context["condition_performance"][0]["roi_percent"] == 250
    assert context["condition_performance"][0]["calibration_bins"][1]["observed_frequency"] == 1
    horse = read_entity_feedback(db, subject_type="HORSE", source_identity="official:JRA:101", as_of=context["as_of"])
    assert horse["reviews"][0]["mark"] == "◎"
    assert not read_entity_feedback(db, subject_type="HORSE", source_identity="official:NAR:101", as_of=context["as_of"])["reviews"]
    assert not read_entity_feedback(db, subject_type="HORSE", source_identity="official:JRA:101",
        as_of=context["as_of"], current_race_id=values[0]["race_id"])["reviews"]
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT count(*) FROM lf_entity_reviews").fetchone()[0] == 4
        assert con.execute("SELECT count(*) FROM lf_feedback").fetchone()[0] == 1
        assert len(json.loads(con.execute("SELECT originals_json FROM lf_input_originals").fetchone()[0])["forecast"]["runners"]) == 2
        assert con.execute("SELECT source_identity FROM lf_entity_reviews WHERE subject_type='HORSE' ORDER BY source_identity").fetchone()[0] == "official:JRA:101"
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            con.execute("DELETE FROM lf_feedback")


def test_missing_probabilities_are_never_fitted_from_scores(tmp_path):
    db = tmp_path / "feedback.sqlite"
    put(db, fixture())
    context = read_feedback_context(db, as_of="2026-01-02T10:00:00+00:00")
    review = context["reviews"][0]
    assert review["metrics"] == {"brier_score": None, "log_loss": None}
    assert review["metrics_unavailable_reason"] == "WIN_PROBABILITIES_NOT_RECORDED"
    candidate = build_calibration_candidate(db, forecaster_id="SYNTHETIC-SPECIALIST",
        as_of="2026-01-02T10:00:00+00:00", created_at="2026-01-02T10:01:00+00:00")
    assert candidate["adopted"] is False
    assert candidate["temperature"] is None
    assert candidate["status"] == "INSUFFICIENT_PROBABILITY_HISTORY"


def test_unknown_publication_is_quarantined_and_own_or_future_races_not_read(tmp_path):
    db = tmp_path / "feedback.sqlite"
    unknown = fixture()
    unknown[1]["published_at"] = None
    unknown[2]["result_published_at"] = None
    receipt = put(db, unknown)
    assert receipt["unavailable_reason"] == "RESULT_PUBLICATION_TIME_UNKNOWN"
    assert not read_feedback_context(db, as_of="2026-01-03T10:00:00+00:00")["reviews"]
    known = fixture(day=2)
    put(db, known)
    assert not read_feedback_context(db, as_of="2026-01-02T13:59:59+00:00")["reviews"]
    assert not read_feedback_context(db, as_of="2026-01-03T00:00:00+00:00", current_race_id=known[0]["race_id"])["reviews"]


def test_observed_availability_never_claims_actual_official_publication(tmp_path):
    values = fixture()
    result = values[1]
    result.update(published_at_basis="observed_at_collection", observed_at=result["published_at"],
                  actual_publication_time=None)
    db = tmp_path / "observed.sqlite"
    receipt = put(db, values)
    assert receipt["result_time_basis"] == "observed_at_collection"
    assert receipt["actual_result_publication_time"] is None
    assert receipt["result_available_at"] == result["observed_at"]
    assert not read_feedback_context(db, as_of="2026-01-01T13:59:59+00:00")["reviews"]
    review = read_feedback_context(db, as_of="2026-01-01T14:00:00+00:00")["reviews"][0]
    assert review["actual_result_publication_time"] is None
    assert review["result_observed_at"] == result["observed_at"]


def test_correction_keeps_original_and_asof_uses_only_known_latest_version(tmp_path):
    db = tmp_path / "feedback.sqlite"
    values = fixture()
    put(db, values)
    f, r, s, c, at = deepcopy(values)
    r["source_sha256"] = "f" * 64
    r["published_at"] = "2026-01-02T12:00:00+00:00"
    r["payouts"][0]["payout_per_100_yen"] = 300
    s.update(official_result_source_sha256=r["source_sha256"], result_published_at=r["published_at"],
             settled_at="2026-01-02T13:00:00+00:00")
    s["summary"][0].update(payout_yen=300, profit_yen=200)
    ingest_feedback(db, f, r, s, card=c, recorded_at="2026-01-02T14:00:00+00:00")
    earlier = read_feedback_context(db, as_of="2026-01-02T11:00:00+00:00")
    later = read_feedback_context(db, as_of="2026-01-03T00:00:00+00:00")
    assert earlier["reviews"][0]["payout_yen"] == 250
    assert later["reviews"][0]["payout_yen"] == 300
    assert len(later["reviews"]) == 1
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT count(*) FROM lf_feedback").fetchone()[0] == 2


def test_rejects_changed_bound_original_wrong_payout_non100_and_bad_probability(tmp_path):
    db = tmp_path / "feedback.sqlite"
    values = fixture(probabilities={"1": .8, "2": .2})
    put(db, values)
    changed = deepcopy(values)
    changed[0]["records"][0]["diagnoses"][0]["reason"] = "改変"
    with pytest.raises(ValueError, match="changed content"):
        put(db, changed)
    cases = [
        (lambda v: v[2]["summary"][0].update(payout_yen=999), "disagrees"),
        (lambda v: v[0]["records"][0]["tickets"][0].update(stake_yen=200), "100-yen"),
        (lambda v: v[0]["records"][0].update(win_probabilities={"1": .9, "2": .9}), "sum to one"),
        (lambda v: v[1].update(official_source="https://example.org/result"), "official JRA"),
        (lambda v: v[0].update(saved_at=v[0]["off_at"]), "pre-off"),
    ]
    for mutate, pattern in cases:
        value = deepcopy(values)
        mutate(value)
        with pytest.raises(ValueError, match=pattern):
            put(db, value)


def test_dead_heat_probabilities_use_equal_label_mass(tmp_path):
    values = fixture(probabilities={"1": .7, "2": .3})
    values[1]["finishers"][1].update(finish=1, status="1同着")
    values[1]["payouts"].append({"type": "WIN", "horse_nos": [2], "payout_per_100_yen": 180})
    put(tmp_path / "dead.sqlite", values)
    review = read_feedback_context(tmp_path / "dead.sqlite", as_of="2026-01-02T00:00:00+00:00")["reviews"][0]
    assert review["metrics"]["brier_score"] == pytest.approx(.08)
    assert review["metrics"]["log_loss"] == pytest.approx(-.5 * (math.log(.7) + math.log(.3)))


def test_temperature_fit_holdout_and_next_cutoff_without_api(tmp_path):
    db = tmp_path / "learning.sqlite"
    for day in range(1, 31):
        put(db, fixture(day=day, winner=1 if day % 2 else 2, probabilities={"1": .9, "2": .1}))
    candidate = build_calibration_candidate(db, forecaster_id="SYNTHETIC-SPECIALIST",
        as_of="2026-02-01T09:00:00+00:00", created_at="2026-02-01T09:01:00+00:00")
    assert candidate["adopted"] is True
    assert candidate["temperature"] == 2.0
    replay = build_calibration_candidate(db, forecaster_id="SYNTHETIC-SPECIALIST",
        as_of="2026-02-01T10:00:00+00:00", created_at="2026-02-01T10:01:00+00:00")
    assert replay == candidate
    assert candidate["train_races"] == 20 and candidate["validation_races"] == 10
    assert candidate["validation"]["candidate"]["log_loss"] < candidate["validation"]["baseline"]["log_loss"]
    adjusted = apply_calibration({"1": .9, "2": .1}, candidate, as_of="2026-02-02T00:00:00+00:00", target_race_id="SYNTHETIC-FUTURE")
    assert adjusted["1"] == pytest.approx(.75)
    assert sum(adjusted.values()) == pytest.approx(1)
    with pytest.raises(ValueError, match="earlier"):
        apply_calibration({"1": .9, "2": .1}, candidate, as_of="2026-02-01T09:00:00+00:00", target_race_id="SYNTHETIC-FUTURE")
    with pytest.raises(ValueError, match="unseen"):
        apply_calibration({"1": .9, "2": .1}, candidate, as_of="2026-02-02T00:00:00+00:00", target_race_id=fixture()[0]["race_id"])
    context = read_feedback_context(db, as_of="2026-02-02T00:00:00+00:00", current_race_id="SYNTHETIC-FUTURE")
    assert len(context["validated_calibration_candidates"]) == 1


def test_retrospective_late_import_cannot_certify_historical_training_availability(tmp_path):
    db = tmp_path / "late.sqlite"
    for day in range(1, 31):
        f, r, s, c, _ = fixture(day=day, winner=1 if day % 2 else 2, probabilities={"1": .9, "2": .1})
        ingest_feedback(db, f, r, s, card=c, recorded_at="2026-02-01T08:00:00+00:00")
    candidate = build_calibration_candidate(db, forecaster_id="SYNTHETIC-SPECIALIST",
        as_of="2026-02-01T09:00:00+00:00", created_at="2026-02-01T09:01:00+00:00")
    assert candidate["adopted"] is False
    assert candidate["status"] == "HISTORICAL_AVAILABILITY_UNVERIFIED"


def test_cli_reads_saved_context(tmp_path):
    db = tmp_path / "cli.sqlite"
    put(db, fixture())
    cli = Path(__file__).resolve().parents[2] / "scripts/run_local_feedback.py"
    output = subprocess.run([sys.executable, str(cli), "--db", str(db), "context", "--as-of", "2026-01-03T00:00:00+00:00"],
                            text=True, capture_output=True, check=True)
    value = json.loads(output.stdout)
    assert len(value["reviews"]) == 1


def test_prospective_python_candidate_drives_verified_js_execution_and_next_feedback(tmp_path):
    """Cross-language synthetic loop: actual local program runs, not real races."""
    root = Path(__file__).resolve().parents[3]
    helper = (root / "prism/tests/fixtures/local_calibration_fixture.mjs").as_uri()
    calibration = (root / "prism/src/operations/local_calibrated_probabilities.mjs").as_uri()
    history = (root / "prism/src/operations/forecast_history.mjs").as_uri()
    generate = (f"import {{rawFixture}} from {json.dumps(helper)};"
                "console.log(JSON.stringify({history:Array.from({length:30},(_,i)=>"
                "rawFixture('2026-01-'+String(i+1).padStart(2,'0'))),current:rawFixture()}));")
    fixtures = json.loads(subprocess.run(["node", "--input-type=module", "-e", generate],
        capture_output=True, text=True, check=True).stdout)
    db = tmp_path / "prospective.sqlite"
    for i, supplied in enumerate(fixtures["history"]):
        card, record = supplied["card"], supplied["record"]
        f, r, s, _, _ = fixture(day=i+1, winner=i % 2+1)
        # These are newly executed baseline records for synthetic races. The
        # loop never adds probabilities to an already saved historical ledger.
        f.update(race_id=card["race_id"], runners=card["active_runners"],
            saved_at=card["race_date"]+"T09:00:02+09:00",off_at=card["off_at"],records=[record])
        r.update(race_id=card["race_id"],published_at=card["race_date"]+"T16:00:00+09:00")
        r["finishers"] = [{**h,"finish":1 if h["horse_no"]==i%2+1 else 2} for h in card["active_runners"]]
        s.update(race_id=card["race_id"],result_published_at=r["published_at"],settled_at=card["race_date"]+"T16:05:00+09:00")
        s["summary"][0]["forecaster_id"]=record["forecaster_id"]
        recorded_at=card["race_date"]+"T17:00:00+09:00"
        ingest_feedback(db,f,r,s,card=card,recorded_at=recorded_at)
        if i == 0:
            with sqlite3.connect(db) as con:
                original=json.loads(con.execute("SELECT originals_json FROM lf_input_originals").fetchone()[0])
            assert ingest_feedback(db,original["forecast"],original["result"],original["settlement"],
                card=original["card"],recorded_at=recorded_at)["created"] is False
    agent_id=fixtures["current"]["record"]["forecaster_id"]
    candidate=build_calibration_candidate(db,forecaster_id=agent_id,
        as_of="2026-02-01T08:00:00+09:00",created_at="2026-02-01T08:01:00+09:00")
    assert candidate["adopted"] is True
    assert candidate["application_eligible"] is True
    assert candidate["train_races"] == 20 and candidate["validation_races"] == 10
    assert all(r["probability_provenance_verified"] for r in candidate["validation_history"])
    context=read_feedback_context(db,as_of="2026-02-02T08:59:00+09:00",
        current_race_id=fixtures["current"]["card"]["race_id"])
    program=(f"import {{readFileSync}} from 'node:fs'; import {{applyValidatedLocalCalibration,verifyAppliedLocalCalibration}} from {json.dumps(calibration)};"
        f"import {{createPreRaceLedger}} from {json.dumps(history)};const x=JSON.parse(readFileSync(0,'utf8'));"
        "const r=applyValidatedLocalCalibration(x.record,{card:x.card,priorFeedback:x.context,asOf:x.record.execution.finished_at});"
        "if(!verifyAppliedLocalCalibration(r,{card:x.card,priorFeedback:x.context}))process.exit(3);"
        "console.log(JSON.stringify(createPreRaceLedger({race_id:x.card.race_id,race_name:x.card.race_name,"
        "off_at:x.card.off_at,runners:x.card.active_runners,records:[r],saved_at:'2026-02-02T09:00:03+09:00'}))); ")
    forecast=json.loads(subprocess.run(["node","--input-type=module","-e",program],
        input=json.dumps({**fixtures["current"],"context":context}),text=True,capture_output=True,check=True).stdout)
    adjusted=forecast["records"][0]
    assert adjusted["execution"]["learning_context"]["applied_rule_count"] == 1
    assert adjusted["win_probabilities"] == fixtures["current"]["record"]["win_probabilities"]
    assert adjusted["applied_win_probabilities"] != adjusted["win_probabilities"]
    card=fixtures["current"]["card"]
    _,result,settlement,_,_=fixture(day=33,winner=2)
    result.update(race_id=forecast["race_id"],published_at="2026-02-02T16:00:00+09:00")
    result["finishers"]=[{**h,"finish":1 if h["horse_no"]==2 else 2} for h in card["active_runners"]]
    settlement.update(race_id=forecast["race_id"],forecast_sha256=forecast["content_sha256"],
        result_published_at=result["published_at"],settled_at="2026-02-02T16:05:00+09:00")
    settlement["summary"][0]["forecaster_id"]=agent_id
    ingest_feedback(db,forecast,result,settlement,card=card,recorded_at="2026-02-02T17:00:00+09:00")
    review=read_feedback_context(db,as_of="2026-02-03T08:00:00+09:00")["reviews"][-1]
    assert review["probability_scoring_source"] == "APPLIED_VALIDATED_CALIBRATION"
    assert review["baseline_win_probabilities"] == adjusted["win_probabilities"]
    assert review["win_probabilities"] == adjusted["applied_win_probabilities"]
    assert review["metrics"]["log_loss"] == pytest.approx(-math.log(adjusted["applied_win_probabilities"]["2"]))
    corrupt=deepcopy(forecast)
    corrupt["records"][0]["applied_win_probabilities"]["1"] += .01
    with pytest.raises(ValueError,match="failed provenance"):
        ingest_feedback(tmp_path/"corrupt.sqlite",corrupt,result,settlement,card=card,recorded_at="2026-02-02T17:00:00+09:00")


def test_unverified_or_incomplete_baseline_history_is_never_application_eligible(tmp_path):
    db=tmp_path/"unverified.sqlite"
    for day in range(1,31):
        put(db,fixture(day=day,winner=1 if day%2 else 2,probabilities={"1":.9,"2":.1}))
    candidate=build_calibration_candidate(db,forecaster_id="SYNTHETIC-SPECIALIST",
        as_of="2026-02-01T08:00:00+00:00",created_at="2026-02-01T08:01:00+00:00")
    assert candidate["adopted"] is True  # descriptive holdout fit only
    assert candidate["application_eligible"] is False
    assert not any(r["probability_provenance_verified"] for r in candidate["validation_history"])
    with pytest.raises(ValueError,match="20 train and 10 validation"):
        build_calibration_candidate(db,forecaster_id="SYNTHETIC-SPECIALIST",
            as_of=candidate["as_of"],created_at=candidate["created_at"],min_train=2,min_validation=1)


def test_frame_payouts_and_same_frame_scratch_refunds_recalculate_in_fixed_yen(tmp_path):
    values = fixture()
    f, r, s, c, _ = values
    for runner in f['runners'] + r['finishers'] + c['runners']:
        runner['frame_no'] = 1
    f['records'][0]['tickets'] = [{'type': 'FRAME', 'frame_nos': [1, 1], 'stake_yen': 100}]
    r.update(normalization_version=2, complete_payout_types=['WIN', 'FRAME'])
    r['payouts'].append({'type': 'FRAME', 'frame_nos': [1, 1], 'payout_per_100_yen': 600})
    s['result_normalization_version'] = 2
    s['summary'][0].update(payout_yen=600, profit_yen=500)
    assert put(tmp_path / 'frame.sqlite', values)['created']
    duplicate = deepcopy(values)
    duplicate[1]['payouts'].append(duplicate[1]['payouts'][-1])
    with pytest.raises(ValueError, match='duplicate'):
        put(tmp_path / 'duplicate.sqlite', duplicate)
    scratched = deepcopy(values)
    scratched[1]['payouts'] = scratched[1]['payouts'][:1]
    scratched[1]['finishers'][1].update(finish=None, status='取消')
    scratched[1]['refunded_horse_nos'] = [2]
    scratched[1]['complete_payout_types'] = ['WIN']
    scratched[2]['summary'][0].update(payout_yen=100, profit_yen=0)
    assert put(tmp_path / 'scratch.sqlite', scratched)['created']


def test_result_renormalization_retains_raw_sha_and_prior_learning_original(tmp_path):
    db = tmp_path / 'normalized.sqlite'
    old = fixture()
    old_receipt = put(db, old)
    modern = deepcopy(old)
    modern[1]['normalization_version'] = 2
    modern[2]['result_normalization_version'] = 2
    for runner in modern[0]['runners'] + modern[1]['finishers'] + modern[3]['runners']:
        runner['frame_no'] = 1
    modern[1]['payouts'].append({'type': 'FRAME', 'frame_nos': [1, 1], 'payout_per_100_yen': 600})
    modern[1]['complete_payout_types'].append('FRAME')
    receipt = put(db, modern)
    assert receipt['id'] != old_receipt['id']
    assert receipt['result_source_sha256'] == old_receipt['result_source_sha256']
    assert receipt['result_normalization_version'] == 2
    assert put(db, modern)['created'] is False
    with sqlite3.connect(db) as con:
        assert con.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 2
    context = read_feedback_context(db, as_of='2026-01-02T10:00:00+00:00')
    assert len(context['reviews']) == 1
    assert context['reviews'][0]['result_source_sha256'] == modern[1]['source_sha256']
