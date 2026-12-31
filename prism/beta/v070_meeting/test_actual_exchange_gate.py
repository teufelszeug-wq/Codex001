import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from actual_exchange_gate import validate_exchange, digest, canonical_bytes, GateError

class TestGate(unittest.TestCase):
    def setUp(self):
        self.card = {"race_id":"sample","post_time":"2027-01-03T16:00:00+09:00", "sources":[{"url":"https://example.test/card","observed_at":"2026-12-31T19:42:00Z"}], "horses":[{"name":"馬A", "past_runs":[{"date":"2026-12-14","finish":3}]}]}
        self.cutoff = "2026-12-31T19:45:01Z"
        self.m = {"schema":"prism.actual_exchange.v1","cutoff": self.cutoff,
                  "roster":["course","pace","rio","missing"],"evidence":[{"id":"e1","pointer":"/horses/0/past_runs/0/finish","payload":3,"sha256":digest(3),"observed_at":"2026-12-31T19:42:00Z"}],
                  "turns":[{"id":"a","actor":"course","run_id":"run1","session_id":"agent1","receipt_id":"r1","kind":"presentation","reply_to":None,"claims":[{"evidence_id":"e1","quote":"3"}],"text":"資料に基づく発言","disposition":"present"},
                           {"id":"b","actor":"pace","run_id":"run2","session_id":"agent2","receipt_id":"r2","kind":"reply","reply_to":"a","claims":[{"evidence_id":"e1","quote":"3"}],"text":"同意します","disposition":"agree"},
                           {"id":"c","actor":"rio","run_id":"run3","session_id":"agent3","receipt_id":"r3","kind":"reply","reply_to":"b","claims":[],"text":"未確認です","disposition":"hold"}],
                  "editorial_selection":["a","c"]}
        self.bind_card()
        self.receipts={"receipts":[{"id":t["receipt_id"],"actor":t["actor"],"run_id":t["run_id"],"session_id":t["session_id"],"origin":"CHATGPT_AGENT","card_sha256":self.m["card_sha256"],"turn_sha256":digest(t),"observed_at":f"2026-12-31T20:3{i}:00Z"} for i,t in enumerate(self.m["turns"])]}

    def bind_card(self):
        self.b=canonical_bytes(self.card)
        self.m["card_sha256"]=hashlib.sha256(self.b).hexdigest()
        for e in self.m["evidence"]: e["card_sha256"]=self.m["card_sha256"]
        if hasattr(self,"receipts"):
            for r in self.receipts["receipts"]:r["card_sha256"]=self.m["card_sha256"]

    def rebind_turn(self,i):
        t=self.m["turns"][i];r=self.receipts["receipts"][i]
        for k in ("actor","run_id","session_id"):r[k]=t[k]
        r["turn_sha256"]=digest(t)

    def check(self):
        return validate_exchange(self.m,self.receipts,self.b)

    def reject(self, part):
        with self.assertRaisesRegex(GateError,part):self.check()

    def test_agreement_hold_missing_editor_selection(self):
        r=self.check()
        self.assertEqual(r["validated_claim_count"],2)
        self.assertEqual(r["missing_specialists"],["missing"])
        self.assertEqual(len(r["selected_facts"]),1)
        self.assertFalse(r["remote_agent_execution_cryptographically_verified"])

    def test_unregistered(self):
        self.m["turns"][0]["claims"][0]["evidence_id"]="fake"
        self.rebind_turn(0);self.reject("unregistered evidence")

    def test_forged_fact(self):
        self.m["turns"][0]["claims"][0]["quote"]="1"
        self.rebind_turn(0);self.reject("quote not supported")

    def test_wrong_pointer(self):
        self.m["evidence"][0]["payload"]=2
        self.m["evidence"][0]["sha256"]=digest(2)
        self.reject("payload differs")

    def test_card_mutation(self):
        self.b+=b" "
        self.reject("frozen card digest")

    def test_missing_receipt(self):
        self.receipts["receipts"].pop(0)
        self.reject("missing or reused")

    def test_template_receipt(self):
        self.receipts["receipts"][0]["origin"]="TEMPLATE"
        self.reject("actual agent origin")

    def test_collision(self):
        self.m["turns"][1]["run_id"]="run1"
        self.rebind_turn(1);self.reject("role collision")

    def test_post_cutoff_evidence(self):
        self.m["evidence"][0]["observed_at"]="2026-12-31T19:46:00Z"
        self.reject("source cutoff")

    def test_late_source_and_target_result(self):
        self.card["sources"][0]["observed_at"]="2027-01-01T12:00:00Z"
        self.bind_card();self.reject("post-cutoff source")
        self.card["sources"][0]["observed_at"]="2026-12-31T19:42:00Z"
        self.card["target_results"]={"winner":1}
        self.bind_card();self.reject("forbidden target")

    def test_late_receipt(self):
        self.receipts["receipts"][0]["observed_at"]="2027-01-03T16:00:00+09:00"
        self.reject("not pre-off")

    def test_unregistered_url(self):
        self.m["turns"][0]["text"]="根拠 https://outside.test/result"
        self.rebind_turn(0);self.reject("outside URL")

    def test_unstructured_claim_flag(self):
        self.m["turns"][0]["outside_source_claims"]=["external"]
        self.rebind_turn(0);self.reject("unsupported")

    def test_mutated_turn(self):
        self.m["turns"][0]["text"]="changed"
        self.reject("turn differs")

    def test_reply_to_self(self):
        self.m["turns"][1]["reply_to"]="b"
        self.rebind_turn(1);self.reject("earlier different actor")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as p:
            p=Path(p)
            (p/"m").write_bytes(canonical_bytes(self.m))
            (p/"r").write_bytes(canonical_bytes(self.receipts))
            (p/"c").write_bytes(self.b)
            cmd=[sys.executable,str(Path(__file__).with_name("actual_exchange_gate.py")),str(p/"m"),str(p/"r"),str(p/"c")]
            a=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(a.returncode,0,a.stdout+a.stderr)
            self.assertEqual(json.loads(a.stdout)["turn_count"],3)
            (p/"c").write_bytes(self.b+b" ")
            b=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(b.returncode,1)
            self.assertEqual(json.loads(b.stdout)["status"],"REJECTED")

if __name__=="__main__":unittest.main()
