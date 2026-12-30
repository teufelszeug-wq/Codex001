"""Two independent, auditable evidence readers. Not calibrated forecast models."""
from __future__ import annotations
from collections import defaultdict
from uuid import uuid4
from datetime import datetime,timezone
from .core import digest
from .history import features
from .discipline import discipline

def build_shared(card, analysis=None):
    if discipline(card)!="flat": raise ValueError("障害または種別未確認は平地判断材料不可")
    # For numbered execution reuse the canonical history feature pass, not re-fetch.
    byname={r["name"]:r for r in analysis["rows"]} if analysis is not None else {}
    events=defaultdict(list)
    rows=[]
    for h in card["horses"]:
        f=byname.get(h["name"])
        if f is None: f=features(h,card)
        runs=f["history"]
        row={"name":h["name"],"number":h.get("number"),"weight":h.get("weight"),
             "pre_rating":h.get("pre_rating"),"ratings_sample_count":f["rating_sample_count"],
             "observed_rating_median":f["recent_rating_median"],
             "observed_rating_max":f["observed_rating_max"],
             "history_count":len(runs),"long_distance_count":f["long_distance_count"],
             "long_distance_top3":f["long_distance_top3"],"same_surface_count":f["same_surface_count"],
             "days_since_latest_observed":f["days_since_latest_observed"],"days_since_latest_flat_same_surface":f["days_since_latest_flat_same_surface"],
             "same_race_splits":[]}
        for r in runs:
            if discipline(r)!="flat" or r.get("surface")!=card["surface"] or r.get("agari") is None: continue
            key=(r["date"],r["venue"],r["race"],r["distance"],r["surface"],r["field_size"])
            events[key].append((row,r))
        rows.append(row)
    for key,obs in events.items():
        fastest=min(r["agari"] for _,r in obs)
        for row,r in obs:
            row["same_race_splits"].append({"date":key[0],"venue":key[1],"race":key[2],
                "distance":key[3],"field_size":key[5],"observed_rivals_including_self":len(obs),
                "agari":r["agari"],"delta_to_fastest_observed":round(r["agari"]-fastest,3) if len(obs)>1 else None,
                "finish":r["finish"],"last_recorded_position":r["positions"][-1] if r.get("positions") else None,
                "places_gained_after_last_recorded_position":r["positions"][-1]-r["finish"] if r.get("positions") else None,
                "source":r.get("detail_source",r["source"])})
    return {"race_id":card["race_id"],"stage":card.get("stage","NUMBERED_DEVELOPMENT_CARD"),
            "card_hash":digest(card),"rows":rows,"paired_race_count":sum(len(v)>1 for v in events.values()),
            "limits":["レース別レーティングと年度プレレーティングは別。SP指数・勝率とは異なる。",
                      "上がりは同一レースの取得済み馬内だけで比較し、区間ラップを推定しない。"]}

def nvalue_read(shared):
    observations=[]
    for r in shared["rows"]:
        if r["pre_rating"] is not None:
            status="RATING_SUPPORTED"
        elif r["ratings_sample_count"]:
            status="HISTORY_RATING_SUPPORTED"
        elif r["history_count"]:
            status="HISTORY_ONLY"
        else:
            status="WAITING_DATA"
        observations.append({"name":r["name"],"number":r["number"],"ability_evidence_status":status,
            "pre_rating":r["pre_rating"],"observed_rating_median":r["observed_rating_median"],
            "observed_rating_max":r["observed_rating_max"],"rating_sample_count":r["ratings_sample_count"],
            "history_count":r["history_count"],"long_distance_count":r["long_distance_count"],
            "value_status":"WAITING_CALIBRATION_AND_MARKET"})
    # A descriptive reference order, not a forecast. Never substitute missing PR
    # with zero or use differently scaled SP/market numbers.
    comparable=[r for r in observations if r["observed_rating_median"] is not None]
    comparable.sort(key=lambda r:(-r["observed_rating_median"],r["name"]))
    ref=[{"name":r["name"],"number":r["number"],"median_observed_rating":r["observed_rating_median"],
          "sample_count":r["rating_sample_count"],"pre_rating":r["pre_rating"]} for r in comparable]
    return {"reader":"nvalue","method":"rating_and_history_evidence_v1","classification":"EXPERIMENTAL_ABILITY_ASSESSMENT",
            "prediction_status":"WAITING_DATA","observations":observations,"ranking":[],
            "observed_rating_reference":{"order_by":"median_of_observed_same_surface_race_ratings","horses":ref,"not_a_prediction":True},
            "note":"取得済み評価・履歴の独立判断材料。N-Valueの完全再現や校正勝率・期待値ではない。オッズ欠損で能力材料を捨てない。"}

def agari_read(shared):
    observations=[]
    for r in shared["rows"]:
        splits=r["same_race_splits"]
        paired=[x for x in splits if x["observed_rivals_including_self"]>1]
        status="SAME_RACE_SPLIT_COMPARABLE" if paired else ("SINGLE_SPLIT_ONLY" if splits else "WAITING_SPLITS")
        observations.append({"name":r["name"],"number":r["number"],"sectional_evidence_status":status,
            "observed_split_count":len(splits),"paired_split_count":len(paired),"comparisons":splits})
    byevent=defaultdict(list)
    for r in observations:
        for x in r["comparisons"]:
            if x["observed_rivals_including_self"]<2: continue
            key=(x["date"],x["venue"],x["race"],x["distance"],x["field_size"])
            byevent[key].append({"name":r["name"],"number":r["number"],"agari":x["agari"],
                                 "delta_to_fastest_observed":x["delta_to_fastest_observed"],
                                 "places_gained":x["places_gained_after_last_recorded_position"]})
    event_refs=[{"date":k[0],"venue":k[1],"race":k[2],"distance":k[3],"field_size":k[4],
                 "horses":sorted(v,key=lambda x:(x["agari"],x["name"]))} for k,v in sorted(byevent.items())]
    return {"reader":"agari","method":"same_race_closing_and_position_evidence_v1","classification":"EXPERIMENTAL_SECTIONAL_ASSESSMENT",
            "prediction_status":"WAITING_DATA","observations":observations,"ranking":[],
            "same_race_observed_split_references":event_refs,
            "note":"同一レース内の実測上がり・位置取り材料。全区間・走法未取得。アガ理論の完全再現や最終予想ではない。"}

def execute_readers(shared):
    frozen=digest(shared)
    outputs=[]
    for reader in (nvalue_read,agari_read):
        result=reader(shared)
        if digest(shared)!=frozen: raise RuntimeError("共通データの変異を検出")
        result.update(common_input_hash=frozen,execution_id=uuid4().hex,
                      executed_at=datetime.now(timezone.utc).isoformat())
        outputs.append(result)
    return {"common_input_hash":frozen,"readers":outputs,"predictions_generated":0}
