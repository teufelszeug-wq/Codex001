"""ISOLATED SYNTHETIC TESTS ONLY; no live outcome asserted."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from settle_triple_v070 import settle_virtual_triple,digest,sha,IntegrityError

class TestSettlement(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.dirs=[]; self.ids=[];fs=[]
        for idx in (1,2,3):
            p=self.root/f"leg{idx}";p.mkdir();self.dirs.append(p)
            rid=f"20000101-NAR-TEST-{idx:02d}";self.ids.append(rid)
            c={"race_id":rid,"venue":"TEST","post_time":f"2000-01-01T1{idx}:00:00+09:00","horses":[{"number":x} for x in range(1,6)]}
            f={"race_id":rid,"created_at":"2000-01-01T06:00:00+09:00","run_id":f"run{idx}","common_card_hash":digest(c)}
            for n,v in (("card",c),("forecast",f)):
                (p/f"{n}.json").write_text(json.dumps(v))
            s={"saved_at":"2000-01-01T06:01:00+09:00","post":c["post_time"],"execution":f["run_id"],"card_sha256":sha((p/"card.json").read_bytes()),"forecast_sha256":sha((p/"forecast.json").read_bytes())}
            (p/"snapshot.json").write_text(json.dumps(s));fs.append(f)
        self.a=((1,2),(1,2),(1,2));self.b=((3,4),(1,2),(1,2))
        runs=[f["run_id"] for f in fs]
        legs=[[[1,2],[3,4]],[[1,2]],[[1,2]]]
        sub={"person":"synthetic","role":"editor","source_run_ids":runs,"submission_id":digest(["synthetic",runs,"triple"]),"legs":legs,"combos":[{"ordered_pairs":x,"ticket_id":digest(["synthetic",runs,x]),"virtual_yen":100} for x in (self.a,self.b)],"points":2,"virtual_yen":200,"status":"VIRTUAL_SUBMITTED"}
        self.ledger={"schema":"PRISM_TRIPLE_VIRTUAL_v064","settlement_namespace":"triple_only","no_purchase":True,"unit_yen":100,"official_min_yen":50,"date":"2000-01-01","race_ids":self.ids,"race_forecast_hashes":[digest(f) for f in fs],"created_at":"2000-01-01T07:00:00+09:00","submissions":[sub],"points":2,"virtual_yen":200}
        self.path=self.root/"triple.json";self.write_ledger()
        art=self.root/"SYNTHETIC_DO_NOT_USE_AS_OFFICIAL.txt";art.write_text("Synthetic fixture only")
        def source(published):
            return {"kind":"SYNTHETIC_TEST_ONLY","path":art.name,"sha256":sha(art.read_bytes()),"url":"https://www.nankankeiba.com/SYNTHETIC_TEST_ONLY","published_at":published,"observed_at":"2000-01-01T15:00:00+09:00"}
        self.record={"schema":"PRISM_TRIPLE_OFFICIAL_FACTS_v1","date":"2000-01-01","venue":"TEST","race_ids":list(self.ids),"sale_status":"OFFERED","sale_close_at":"2000-01-01T10:55:00+09:00","announcement_source":source("2000-01-01T08:00:00+09:00"),"sale_status_source":source("2000-01-01T10:55:00+09:00"),"settlement_status":"FINAL","payout_source":source("2000-01-01T14:00:00+09:00"),"official_payout_unit_yen":10,"payouts_complete":True,"refunds_complete":True,
            "legs":[{"race_id":rid,"status":"FINAL","winning_ordered_pairs":[[1,2]],"refund_horse_numbers":[],"source":source(f"2000-01-01T1{i}:30:00+09:00")} for i,rid in enumerate(self.ids,1)],"payouts":[{"ordered_pairs":self.a,"amount_yen":200}],"refunds":[]}
    def tearDown(self):self.tmp.cleanup()
    def write_ledger(self):self.path.write_text(json.dumps(self.ledger));self.h=sha(self.path.read_bytes())
    def run_settlement(self,record=True,**kw):
        opt={"as_of":"2000-01-01T16:00:00+09:00","evidence_root":self.root,"synthetic":True};opt.update(kw)
        return settle_virtual_triple(self.path,self.h,self.dirs,self.record if record else None,**opt)
    def test_ordinary_hit_and_miss_unit10(self):
        r=self.run_settlement();self.assertEqual(r["status"],"SETTLED");self.assertEqual(r["virtual_payout_yen"],2000);self.assertEqual(r["virtual_net_yen"],1800);self.assertEqual(r["roi_percent"],1000)
    def test_pending_no_results(self):
        r=self.run_settlement(False);self.assertEqual([t["status"] for t in r["tickets"]],["PENDING"]*2);self.assertIsNone(r["roi_percent"])
    def test_wrong_targets(self):
        self.record["race_ids"].reverse();self.assertEqual(self.run_settlement()["status"],"HOLD")
    def test_dead_heat_separate_amounts(self):
        self.record["legs"][0]["winning_ordered_pairs"]=[[1,2],[3,4]]
        self.record["payouts"].append({"ordered_pairs":self.b,"amount_yen":77})
        r=self.run_settlement();self.assertEqual(r["virtual_payout_yen"],2770)
    def test_missing_deadheat_payout(self):
        self.record["legs"][0]["winning_ordered_pairs"]=[[1,2],[3,4]]
        self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_refund_by_horse(self):
        self.record["legs"][0]["refund_horse_numbers"]=[3]
        r=self.run_settlement();self.assertEqual(r["virtual_refund_yen"],100)
    def test_explicit_refund(self):
        self.record["refunds"]=[{"ordered_pairs":self.b,"amount_yen":10}]
        self.assertEqual(self.run_settlement()["virtual_refund_yen"],100)
    def test_refund_requires_complete(self):
        self.record["refunds_complete"]=False;self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_carryover_virtual_winner_hold(self):
        self.record["payouts"]=[];self.record["no_actual_winning_units"]=True
        r=self.run_settlement();self.assertEqual(r["status"],"HOLD");self.assertIsNone(r["roi_percent"])
    def test_not_offered(self):
        self.record["sale_status"]="NOT_OFFERED";r=self.run_settlement();self.assertEqual(r["status"],"HOLD");self.assertIsNone(r["virtual_net_yen"])
    def test_void(self):
        self.record.update(sale_status="VOID",settlement_status="VOID_FINAL",payouts=[],full_refund_confirmed=True)
        self.record["legs"][0].update(status="VOID",winning_ordered_pairs=[])
        r=self.run_settlement();self.assertEqual(r["status"],"SETTLED");self.assertEqual(r["virtual_refund_yen"],200);self.assertEqual(r["virtual_net_yen"],0)
    def test_void_not_implicitly_refunded(self):
        self.record.update(sale_status="VOID",settlement_status="VOID_FINAL",payouts=[])
        self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_synthetic_disallowed(self):
        self.assertEqual(self.run_settlement(synthetic=False)["status"],"PENDING")
    def test_source_hash_tamper(self):
        self.record["payout_source"]["sha256"]="0"*64
        self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_future_observation(self):
        self.record["payout_source"]["observed_at"]="2000-01-02T15:00:00+09:00"
        self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_bad_unit(self):
        self.record["official_payout_unit_yen"]=None
        self.assertEqual(self.run_settlement()["status"],"PENDING")
    def test_ticket_duplicate(self):
        s=self.ledger["submissions"][0];s["combos"].append(s["combos"][0]);self.write_ledger()
        with self.assertRaisesRegex(IntegrityError,"duplicate"):self.run_settlement(False)
    def test_mutated_ledger(self):
        self.path.write_text("{}")
        with self.assertRaisesRegex(IntegrityError,"SHA mismatch"):self.run_settlement(False)
    def test_bad_forecast(self):
        p=self.dirs[0]/"forecast.json";d=json.loads(p.read_text());d["run_id"]="bad";p.write_text(json.dumps(d))
        with self.assertRaisesRegex(IntegrityError,"forecast/card"):self.run_settlement(False)
    def test_cli_pending(self):
        dest=self.root/"result.json";cmd=[sys.executable,str(Path(__file__).with_name("settle_triple_v070.py")),str(self.path),self.h,*map(str,self.dirs),"--as-of","2000-01-01T07:00:00+09:00","--out",str(dest)]
        self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,0);self.assertEqual(json.loads(dest.read_text())["status"],"PENDING")
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)

if __name__=="__main__":unittest.main()
