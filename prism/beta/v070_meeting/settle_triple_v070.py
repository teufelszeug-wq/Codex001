"""Read-only PRISM triple-only virtual settlement; no purchasing integration.

Official record is a separate, manually verified transcription with local source
artifacts, not a result generator. SHA validates retained evidence bytes, not
truth or independent provenance; a human/caller must verify official semantics.
Never mix results with ordinary ticket ledgers. CLI writes a new file only.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone, timedelta
from itertools import product
from pathlib import Path
from urllib.parse import urlparse

RULES = ["https://www.nankankeiba.com/info/spat4loto/howmuch.html",
         "https://www.nankankeiba.com/info/spat4loto/qanda.html",
         "https://www.nankankeiba.com/info/spat4loto/dividend.html"]
OFFICIAL_DOMAINS={"www.nankankeiba.com","nankankeiba.com","www.keiba.go.jp","keiba.go.jp",
                  "www.kawasaki-keiba.jp","kawasaki-keiba.jp","www.spat4.jp","spat4.jp"}
class IntegrityError(ValueError):
    pass

def require(predicate, message):
    if not predicate: raise IntegrityError(message)

def canon(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(x): return sha(canon(x))
def stamp(x):
    require(isinstance(x,str) and "T" in x,"timestamp missing")
    try: d=datetime.fromisoformat(x.replace("Z","+00:00"))
    except ValueError as e: raise IntegrityError("invalid timestamp") from e
    require(d.tzinfo is not None,"timestamp lacks timezone")
    return d.astimezone(timezone.utc)
def integer(x):
    return type(x) is int
def pair(a):
    require(isinstance(a,(list,tuple)) and len(a)==2 and all(integer(n) and n>0 for n in a) and a[0]!=a[1],"invalid ordered pair")
    return tuple(a)
def combo(a):
    require(isinstance(a,(list,tuple)) and len(a)==3,"three ordered legs required")
    return tuple(pair(x) for x in a)
def read_json(p):
    return json.loads(Path(p).read_bytes())

def verify_original(ledger_path, expected_ledger_sha256, leg_dirs):
    b=Path(ledger_path).read_bytes()
    require(sha(b)==expected_ledger_sha256,"ledger SHA mismatch")
    l=json.loads(b)
    require(l.get("schema")=="PRISM_TRIPLE_VIRTUAL_v064" and l.get("settlement_namespace")=="triple_only" and l.get("no_purchase") is True and l.get("unit_yen")==100 and l.get("official_min_yen")==50,"wrong ledger namespace/unit")
    ids=l.get("race_ids"); hashes=l.get("race_forecast_hashes")
    require(isinstance(ids,list) and len(ids)==3 and len(set(ids))==3 and isinstance(hashes,list) and len(hashes)==3 and len(leg_dirs)==3,"three ordered race IDs/hashes required")
    date=l["date"]
    require(all(i.startswith(date.replace("-","")+"-NAR-") for i in ids),"race date mismatch")
    forecasts=[]; cards=[]; posts=[]; created=stamp(l["created_at"])
    for rid,ch,p in zip(ids,hashes,leg_dirs):
        p=Path(p)
        fb=(p/"forecast.json").read_bytes();cb=(p/"card.json").read_bytes()
        f=json.loads(fb);c=json.loads(cb);s=read_json(p/"snapshot.json")
        require(f["race_id"]==rid==c["race_id"] and digest(f)==ch and f["common_card_hash"]==digest(c),"forecast/card digest or leg order mismatch")
        require(s["forecast_sha256"]==sha(fb) and s["card_sha256"]==sha(cb) and s["execution"]==f["run_id"],"frozen snapshot mismatch")
        post=stamp(c["post_time"])
        require(stamp(s["post"])==post and stamp(f["created_at"])<=stamp(s["saved_at"])<=created<post,"pre-off chronology mismatch")
        forecasts.append(f);cards.append(c);posts.append(post)
    require(posts[0]<posts[1]<posts[2] and created<=posts[0]-timedelta(minutes=5),"SPAT4 pre-close chronology mismatch")
    require(len({c["venue"] for c in cards})==1,"target venues differ")
    used=set(); subs=set(); tickets=[]; people=set()
    for s in l["submissions"]:
        person=s["person"]; role=s["role"]
        require(person not in people,"duplicate submission person");people.add(person)
        runs=[f["run_id"] if role=="editor" else f["readers"][role]["run_id"] for f in forecasts]
        require(s["source_run_ids"]==runs,"submission run IDs mismatch")
        sid=s["submission_id"]
        require(sid==digest([person,runs,"triple"]) and sid not in subs,"submission ID mismatch/duplicate");subs.add(sid)
        require(len(s["legs"])==3,"submission leg list mismatch")
        legs=[list(map(pair,a)) for a in s["legs"]]
        require(all(len(set(a))==len(a) for a in legs),"duplicate leg pair")
        for a,c in zip(legs,cards):
            numbers={h["number"] for h in c["horses"]}-set(c.get("official_cancelled_numbers",[]))
            require(all(set(x)<=numbers for x in a),"pair not in frozen eligible horse numbers")
        expected=set(product(*legs))
        seen=set()
        for t in s["combos"]:
            co=combo(t["ordered_pairs"]);tid=t["ticket_id"]
            require(tid not in used and tid==digest([person,runs,co]),"ticket ID mismatch/duplicate")
            require(co in expected and co not in seen and t.get("virtual_yen")==100,"ticket combination/amount invalid")
            used.add(tid);seen.add(co)
            tickets.append({"ticket_id":tid,"person":person,"ordered_pairs":[list(x) for x in co],"virtual_yen":100})
        require(seen==expected and s["points"]==len(seen) and s["virtual_yen"]==100*len(seen),"submission total mismatch")
        require(s["status"]==("VIRTUAL_SUBMITTED" if seen else "HOLD_NO_BET"),"submission status inconsistent")
    require(l["points"]==len(tickets) and l["virtual_yen"]==100*len(tickets),"ledger total mismatch")
    return l,cards,posts,tickets

def source_check(source, root, now, *, earliest=None, latest=None, synthetic=False):
    require(isinstance(root,Path),"evidence root required")
    require(isinstance(source,dict) and source.get("kind") in {"OFFICIAL_TRANSCRIPTION_VERIFIED","SYNTHETIC_TEST_ONLY"},"separate observed source required")
    require(source["kind"]=="OFFICIAL_TRANSCRIPTION_VERIFIED" or synthetic,"synthetic evidence prohibited")
    u=urlparse(source.get("url",""))
    require(u.scheme=="https" and u.hostname in OFFICIAL_DOMAINS,"official domain required")
    observed=stamp(source["observed_at"]);published=stamp(source["published_at"])
    require(published<=observed<=now,"future evidence prohibited")
    if earliest is not None: require(published>=earliest,"result before applicable race")
    if latest is not None: require(published<=latest,"announcement not available pre-off")
    f=(root/source["path"]).resolve()
    require(f.is_relative_to(root.resolve()) and f.is_file(),"official source artifact unavailable")
    require(sha(f.read_bytes())==source.get("sha256"),"official source SHA mismatch")

def settle_virtual_triple(ledger_path, expected_ledger_sha256, leg_dirs, official_record=None, *, as_of, evidence_root=None, synthetic=False):
    l,cards,posts,tickets=verify_original(ledger_path,expected_ledger_sha256,leg_dirs)
    now=stamp(as_of);require(now>=stamp(l["created_at"]),"as-of precedes ledger creation");root=Path(evidence_root) if evidence_root is not None else None
    out={"schema":"PRISM_TRIPLE_SETTLEMENT_v070","settlement_namespace":"triple_only","no_purchase":True,
         "source_ledger_sha256":expected_ledger_sha256,"target_race_ids":l["race_ids"],"as_of":as_of,
         "virtual_unit_yen":100,"points":len(tickets),"virtual_investment_yen":sum(t["virtual_yen"] for t in tickets),
         "official_rules_urls":RULES,"synthetic_test_only":synthetic,"status":"PENDING","reason":"OFFICIAL_TARGET_SALE_AND_FINAL_RESULT_NOT_VERIFIED",
         "virtual_payout_yen":None,"virtual_return_yen":None,"virtual_net_yen":None,"roi_percent":None,
         "tickets":[dict(t,status="PENDING",payout_yen=None,refund_yen=None) for t in tickets]}
    if official_record is None:return out
    r=official_record
    out["official_record_sha256"]=digest(r)
    # Wrong targets are never allowed to settle, even if results are otherwise valid.
    if r.get("race_ids")!=l["race_ids"] or r.get("date")!=l["date"] or r.get("venue")!=cards[0]["venue"]:
        out.update(status="HOLD",reason="OFFICIAL_TARGET_MISMATCH")
        return out
    try:
        require(r.get("schema")=="PRISM_TRIPLE_OFFICIAL_FACTS_v1","official record schema")
        sale=r.get("sale_status")
        require(sale in {"OFFERED","NOT_OFFERED","VOID"},"official sale status missing")
        source_check(r.get("announcement_source"),root,now,latest=posts[0],synthetic=synthetic)
        source_check(r.get("sale_status_source"),root,now,synthetic=synthetic)
        if sale=="NOT_OFFERED":
            out.update(status="HOLD",reason="OFFICIAL_NOT_OFFERED_NO_VIRTUAL_LOSS_RECORDED")
            return out
        actual_cutoff=stamp(r["sale_close_at"])
        require(stamp(l["created_at"])<=actual_cutoff<=posts[0]-timedelta(minutes=5),"official sale cutoff incompatible")
        if now<posts[-1]:
            require(sale!="OFFERED","results not yet due")
        final=r.get("settlement_status")
        require(final in {"FINAL","VOID_FINAL"},"official settlement finality absent")
        source_check(r.get("payout_source"),root,now,earliest=posts[-1] if final=="FINAL" else None,synthetic=synthetic)
        require((sale=="VOID")== (final=="VOID_FINAL"),"sale and finality inconsistent")
        legs=r.get("legs")
        require(isinstance(legs,list) and len(legs)==3,"official leg proof missing")
        winners=[];refund_horses=[]
        for j,(leg,c,post) in enumerate(zip(legs,cards,posts)):
            require(leg.get("race_id")==c["race_id"],"official leg order mismatch")
            require(leg.get("status") in {"FINAL","VOID"},"leg finality missing")
            require(final!="FINAL" or leg["status"]=="FINAL","void leg in final result")
            source_check(leg.get("source"),root,now,earliest=post if leg["status"]=="FINAL" else None,synthetic=synthetic)
            # Explicit official ordered pairs support dead heats without inferring finishing order.
            require(isinstance(leg.get("winning_ordered_pairs"),list) and isinstance(leg.get("refund_horse_numbers"),list),"winning/refund horse lists missing")
            pairs=list(map(pair,leg["winning_ordered_pairs"]))
            numbers={h["number"] for h in c["horses"]}
            ref=leg["refund_horse_numbers"]
            require(len(set(pairs))==len(pairs) and all(set(p)<=numbers for p in pairs),"invalid official ordered pairs")
            require(all(integer(n) and n in numbers for n in ref) and len(set(ref))==len(ref),"invalid refund horse numbers")
            require(all(not(set(p)&set(ref)) for p in pairs),"winning horse also refunded")
            require(leg["status"]=="VOID" or pairs,"final leg lacks ordered pairs")
            winners.append(pairs);refund_horses.append(set(ref))
        win_combos=set(product(*winners))
        require(r.get("official_payout_unit_yen") in (10,50,100),"official payout base unit missing/unsupported")
        unit=r["official_payout_unit_yen"]; require(100%unit==0,"cannot exactly scale to 100 yen")
        payout_rows=r.get("payouts"); refund_rows=r.get("refunds")
        require(isinstance(payout_rows,list) and isinstance(refund_rows,list),"official combo payouts/refunds missing")
        payouts={}; refunds={}
        for arr,dest in ((payout_rows,payouts),(refund_rows,refunds)):
            for x in arr:
                co=combo(x["ordered_pairs"]);amount=x["amount_yen"]
                require(co not in dest and integer(amount) and amount>=0,"duplicate/invalid official amount")
                require(all(set(p)<={h["number"] for h in c["horses"]} for p,c in zip(co,cards)),"official payout/refund unknown horses")
                dest[co]=amount*(100//unit)
        require(not(set(payouts)&set(refunds)),"payout/refund collision")
        require(set(payouts)<=win_combos and all(v>0 for v in payouts.values()),"payout combo outside official winners")
        require(all(v==100 for v in refunds.values()),"refund not full documented face value")
        require(final!="VOID_FINAL" or not payouts,"void cannot pay wins")
        require(r.get("refunds_complete") is True,"refund completeness not attested")
        if final=="FINAL":
            require(r.get("payouts_complete") is True,"payout completeness not attested")
            missing=win_combos-set(payouts)
            if missing:
                require(r.get("no_actual_winning_units") is True or r.get("unpaid_winning_combos") is not None,"missing official winning-combination payout")
                unpaid={combo(x) for x in r.get("unpaid_winning_combos",[])}
                require(missing==unpaid or (r.get("no_actual_winning_units") is True and not payouts),"unpaid winning combo proof mismatch")
        else:
            require(r.get("full_refund_confirmed") is True,"void without official full refund confirmation")
        rows=[]
        for t in tickets:
            co=combo(t["ordered_pairs"])
            # Explicit official horse-number refunds cover all combinations containing
            # those horses; full official refund flag covers cancelled pools.
            by_horse=any(set(p)&hs for p,hs in zip(co,refund_horses))
            if co in refunds or by_horse or (final=="VOID_FINAL" and r["full_refund_confirmed"]):
                row=dict(t,status="REFUND",payout_yen=0,refund_yen=100)
            elif co in payouts:
                row=dict(t,status="HIT",payout_yen=payouts[co],refund_yen=0)
            elif co in win_combos:
                row=dict(t,status="HOLD_NO_OFFICIAL_PAYOUT_FOR_VIRTUAL_WIN",payout_yen=None,refund_yen=None)
            else:
                row=dict(t,status="MISS",payout_yen=0,refund_yen=0)
            rows.append(row)
        out["tickets"]=rows
        if any(x["payout_yen"] is None for x in rows):
            out.update(status="HOLD",reason="VIRTUAL_WIN_WITHOUT_OFFICIAL_PAYOUT")
            return out
        payout=sum(x["payout_yen"] for x in rows);refund=sum(x["refund_yen"] for x in rows);investment=out["virtual_investment_yen"]
        out.update(status="SETTLED",reason="OFFICIAL_FINAL_CONFIRMED",official_payout_unit_yen=unit,
                   virtual_payout_yen=payout,virtual_return_yen=payout+refund,virtual_refund_yen=refund,
                   virtual_net_yen=payout+refund-investment,
                   conversion_note=f"Official {unit} yen base × {100//unit}; separately documented refunds at face value; not ordinary-ticket ledger.",roi_percent=100*(payout+refund)/investment if investment else None)
        return out
    except (IntegrityError,KeyError,TypeError,ValueError) as e:
        out.update(status="PENDING",reason="OFFICIAL_PROOF_INCOMPLETE_OR_INVALID: "+str(e))
        return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("ledger");p.add_argument("expected_sha256")
    p.add_argument("leg_dirs",nargs=3);p.add_argument("--as-of",required=True);p.add_argument("--official-record");p.add_argument("--evidence-root");p.add_argument("--out",required=True)
    a=p.parse_args()
    try:
        r=settle_virtual_triple(a.ledger,a.expected_sha256,a.leg_dirs,read_json(a.official_record) if a.official_record else None,as_of=a.as_of,evidence_root=a.evidence_root)
        with Path(a.out).open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    except (IntegrityError,KeyError,TypeError,ValueError,OSError) as e:
        print(json.dumps({"status":"REJECTED","reason":str(e)},ensure_ascii=False));return 1
    print(json.dumps({"status":r["status"],"reason":r["reason"],"points":r["points"]},ensure_ascii=False));return 0
if __name__=="__main__": raise SystemExit(main())
