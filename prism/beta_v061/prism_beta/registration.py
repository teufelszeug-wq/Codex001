"""Registration-stage evidence and explicit, non-destructive draw binding."""
from __future__ import annotations
import copy
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import re
from .core import digest, validate
from .history import validate_history
from .discipline import discipline

STAGE = "REGISTRATION_UNNUMBERED"
DRAW = "NUMBERED_CONFIRMED"
TEST_DRAW = "NUMBERED_SYNTHETIC_TEST"

def _time(value):
    try:
        t = datetime.fromisoformat(value)
    except (TypeError, ValueError) as e:
        raise ValueError("時刻不正") from e
    if t.utcoffset() is None:
        raise ValueError("時刻のタイムゾーン必須")
    return t

def validate_registration(reg):
    if reg.get("stage") != STAGE or reg.get("prediction_eligible") is not False:
        raise ValueError("登録段階の原本ではない")
    post = _time(reg.get("post_time")); captured = _time(reg.get("date_observed"))
    if captured >= post:
        raise ValueError("登録記録が発走以後")
    if not reg.get("race_id") or not reg.get("sources") or not reg.get("horses"):
        raise ValueError("登録原本・出典不足")
    hs = reg["horses"]; n = reg.get("registered_count"); cap = reg.get("max_field_size")
    if type(n) is not int or n != len(hs) or type(cap) is not int or not 2 <= cap <= 18:
        raise ValueError("登録頭数または上限不正")
    if len({h.get("name") for h in hs}) != n or any(not isinstance(h.get("name"), str) or not h["name"].strip() for h in hs):
        raise ValueError("登録馬名の重複または欠損")
    if discipline(reg) not in ("flat","jump"): raise ValueError("レース種別未確認")
    for h in hs:
        if h.get("number") is not None or h.get("frame") is not None:
            raise ValueError("登録原本に未確定馬番・枠番")
        if any(k in h and h[k] is not None for k in ("odds","speed_mean3","speed_last")):
            raise ValueError("登録原本に未確定オッズ・別種の指数")
        validate_history(h,post)
        if any(datetime.fromisoformat(x["date"]).date() > captured.date() for x in h.get("past_runs",[])):
            raise ValueError("登録時点より後の履歴")
        if h.get("pre_rating") is not None and (type(h["pre_rating"]) is not int or h["pre_rating"] <= 0):
            raise ValueError("プレレーティング不正")
    return reg

def _official_draw_source(s, race_id):
    if not isinstance(s,dict) or s.get("authority") != "JRA":
        return False
    u = urlparse(s.get("url",""))
    if not (u.scheme == "https" and u.hostname in {"jra.go.jp","www.jra.go.jp","jra.jp","sp.jra.jp","app.jra.jp","own.jra.jp"}
            and u.path == "/JRADB/accessD.html"):
        return False
    # Check the official card locator is for the target race, not just the domain.
    # This is a locator/identity validation; it does not authenticate downloaded bytes.
    target = re.fullmatch(r"(\d{8})-JRA-([A-Z]+)-(\d{1,2})", race_id)
    codes={"SAPPORO":"01","HAKODATE":"02","FUKUSHIMA":"03","NIIGATA":"04","TOKYO":"05",
           "NAKAYAMA":"06","CHUKYO":"07","KYOTO":"08","HANSHIN":"09","KOKURA":"10"}
    if not target or target.group(2) not in codes: return False
    ids=parse_qs(u.query).get("CNAME",[])
    if len(ids)!=1: return False
    match=re.fullmatch(r"(?:pw|sw)\d{2}dd[de]\d{2}(\d{2})\d{8}(\d{2})(\d{8})/[A-Fa-f0-9]{2}",ids[0])
    return bool(match and match.group(1)==codes[target.group(2)] and int(match.group(2))==int(target.group(3)) and match.group(3)==target.group(1))

def _history_merge(staged, confirmed):
    """Keep source rows, require matching observed facts; prefer confirmed labels."""
    out = copy.deepcopy(confirmed)
    bydate = {}
    for r in out:
        if r["date"] in bydate:
            raise ValueError("確定側の同日履歴重複")
        bydate[r["date"]] = r
    seen=set()
    for r in staged:
        day=r["date"]
        if day in seen: raise ValueError("登録側の同日履歴重複")
        seen.add(day)
        if day not in bydate:
            out.append(copy.deepcopy(r)); continue
        dst = bydate[day]
        for k,v in r.items():
            if k in {"venue","race","source","detail_source","rating_verified_source"}:
                continue
            if v is None: continue
            if k in dst and dst[k] is not None and dst[k] != v:
                # A raw image and later official row disagree: never silently guess.
                raise ValueError(f"過去走の観測競合: {day} {k}")
            if dst.get(k) is None: dst[k] = copy.deepcopy(v)
        dst["registration_reference"] = {k:r[k] for k in ("venue","race","source","detail_source","rating_verified_source") if k in r}
    out.sort(key=lambda r:r["date"],reverse=True)
    return out

def bind_registration(reg, draw, *, allow_synthetic=False):
    """An already captured, numbered official card is required. No fetching/guessing."""
    validate_registration(reg)
    synthetic = draw.get("stage") == TEST_DRAW
    if synthetic:
        if not allow_synthetic: raise ValueError("合成カードは正式接続不可")
    elif draw.get("stage") != DRAW or not any(_official_draw_source(s, reg["race_id"]) for s in draw.get("sources",[])):
        raise ValueError("JRA馬番付き出馬表の出典が必要")
    captured = _time(draw.get("observed_at"))
    if captured < _time(reg["date_observed"]) or captured >= _time(reg["post_time"]):
        raise ValueError("枠順確定記録の時刻が範囲外")
    for key in ("race_id","post_time","distance","surface"):
        if draw.get(key)!=reg.get(key):
            raise ValueError("登録原本とのレース同一性不一致: "+key)
    if draw.get("expected_count",0) > reg["max_field_size"]:
        raise ValueError("確定出走頭数が上限超過")
    if discipline(draw)!=discipline(reg): raise ValueError("平地・障害の種別不一致")
    validate(draw)
    byname={h["name"]:h for h in reg["horses"]}
    bound=copy.deepcopy(draw)
    if not bound.get("venue"): bound["venue"]=reg.get("venue")
    changes=[]
    for h in bound["horses"]:
        old=byname.get(h["name"])
        if old is None:
            raise ValueError("登録原本に存在しない馬: "+h["name"])
        if not h.get("jockey") or h.get("weight") is None:
            raise ValueError("確定騎手・斤量不足: "+h["name"])
        for key in ("weight","pre_rating"):
            if h.get(key) is not None and old.get(key) is not None and h[key]!=old[key]:
                changes.append({"name":h["name"],"field":key,"registration":old[key],"confirmed":h[key]})
        for key in ("sex","age","color","trainer","registration_group","pre_rating","pre_rating_distance_categories","pedigree","career"):
            if h.get(key) is None and old.get(key) is not None:
                h[key]=copy.deepcopy(old[key])
        h["past_runs"]=_history_merge(old.get("past_runs",[]),h.get("past_runs",[]))
        if any(datetime.fromisoformat(x["date"]).date()>captured.date() for x in h["past_runs"]):
            raise ValueError("確定時点より後の履歴")
    bound["sources"]+=copy.deepcopy(reg["sources"])
    bound["registration_binding"]={"stage_hash":digest(reg),"draw_hash":digest(draw),"matched":len(bound["horses"]),
        "excluded_registration_names":sorted(set(byname)-{h["name"] for h in bound["horses"]}),
        "changes":changes,"classification":"SYNTHETIC_TEST" if synthetic else "NUMBERED_CARD_BOUND"}
    bound["prediction_eligible"]=not synthetic and discipline(draw)=="flat"
    # An explicit classification prevents treating a test as an official forecast.
    bound["stage"]=TEST_DRAW if synthetic else DRAW
    validate(bound)
    return bound

def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def save_new(path, obj):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
    return p
