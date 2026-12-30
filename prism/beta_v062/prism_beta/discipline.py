"""Discipline gates. Surface alone never determines a jump event."""
import re
from collections import defaultdict

JUMP_RE=re.compile(r"障害|障S|障特|ジャンプ|ハイJ|中山GJ|新春JS|(?:J[・･.・]?G[ⅠⅡⅢ123I])",re.I)
def discipline(record):
    explicit=record.get("race_type")
    hint=any(JUMP_RE.search(str(record.get(k) or "")) for k in ("name","race","grade")) or record.get("surface")=="jump"
    if explicit is not None:
        if explicit not in ("flat","jump"): return "unknown"
        if explicit=="flat" and hint:return "unknown"
        return explicit
    if hint:return "jump"
    # Compatibility for old archived cards. Do not infer from surface for new stages.
    if record.get("stage") in ("NUMBERED_CONFIRMED","REGISTRATION_UNNUMBERED") and record.get("race_id") not in ("20261227-JRA-NAKAYAMA-11",):
        return "unknown"
    return "flat" if record.get("surface") in ("turf","dirt") else "unknown"

def jump_evidence(card):
    from .core import digest
    from .history import validate_history
    from datetime import datetime
    if discipline(card)!="jump": raise ValueError("障害カードではない")
    events=defaultdict(list);rows=[]
    for h in card["horses"]:
        validate_history(h,datetime.fromisoformat(card["post_time"]))
        runs=[r for r in h.get("past_runs",[]) if discipline(r)=="jump"]
        row={"name":h["name"],"number":h.get("number"),"observed_jump_starts":len(runs),
             "observed_jump_top3":sum(r.get("finish") is not None and r["finish"]<=3 for r in runs),
             "observed_jump_nonfinish":sum(r.get("finish") is None for r in runs),
             "course_jump_starts":sum(r["venue"]==card["venue"] for r in runs),
             "history":runs,"status":"PARTIAL_OBSERVED" if runs else "WAITING_HISTORY"}
        rows.append(row)
        for r in runs:
            avg=r.get("average_1f")
            if type(avg) in (float,int):
                key=(r["date"],r["venue"],r["race"],r["distance"],r["field_size"])
                events[key].append({"name":h["name"],"finish":r["finish"],"average_1f":avg,"positions":r.get("positions",[]),"source":r["source"]})
    comparisons=[{"date":k[0],"venue":k[1],"race":k[2],"distance":k[3],"field_size":k[4],"observed":sorted(v,key=lambda x:x["finish"])} for k,v in sorted(events.items()) if len(v)>1]
    return {"classification":"JUMP_EVIDENCE_ONLY","race_id":card["race_id"],"input_hash":digest(card),"rows":rows,
            "same_jump_race_comparisons":comparisons,"prediction_status":"WAITING_JUMP_MODEL","flat_predictions":0,"jump_predictions":0,
            "notes":["障害の平均1Fは平地の上がり3Fとは異なる。異なる障害コース・距離の時計の直接比較なし。","履歴は部分取得。飛越・不利・調教・当日状態は未評価。"]}
