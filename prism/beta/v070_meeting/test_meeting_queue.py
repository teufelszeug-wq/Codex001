"""Queue regression. All commands work on synthetic, isolated tmp fixtures."""
import tempfile, unittest, json, hashlib, subprocess, sys, sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from meeting_queue import Queue, canonical_bytes, digest
from actual_exchange_gate import validate_exchange
class QueueTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        t=datetime.now(timezone.utc);source=(t-timedelta(days=2)).isoformat()
        self.raw=canonical_bytes({"post_time":(t+timedelta(days=1)).isoformat(),"sources":[{"url":"https://example.org","observed_at":source}],"horse":"テスト"})
        sha=hashlib.sha256(self.raw).hexdigest()
        self.pack=canonical_bytes({"card_sha256":sha,"cutoff":source,"evidence":[{"id":"e","card_sha256":sha,"pointer":"/horse","payload":"テスト","sha256":digest("テスト"),"observed_at":source}]})
        self.db=self.root/"queue.sqlite";self.q=Queue.init(self.db,self.raw,self.pack,["A","B","C"])
        self.answer=rb'{"text":"evidence","disposition":"present","claims":[{"evidence_id":"e","quote":"\u30c6\u30b9\u30c8"}]}'+b'\n'
    def tearDown(self):self.q.close();self.tmp.cleanup()
    def test_completion_resumes_and_preserves_bytes(self):
        j=self.q.claim("A",120)
        self.q.close();self.q=Queue(self.db)
        r=self.q.complete(j["run_id"],self.answer,"session-A","CHATGPT_AGENT",None)
        self.assertEqual(self.q.con.execute("SELECT answer FROM jobs WHERE id=?",(j["job_id"],)).fetchone()[0],self.answer)
        self.assertEqual(r["receipt"]["answer_sha256"],hashlib.sha256(self.answer).hexdigest())
        with self.assertRaises(ValueError):self.q.complete(j["run_id"],self.answer,"session-A","CHATGPT_AGENT",None)
        self.q.enqueue("B",j["job_id"])
        first=self.q.claim("B",120);self.q.release(first["run_id"],"optional presentation not ready",True)
        second=self.q.claim("B",120);self.assertEqual(second["parent_turn"]["id"],j["job_id"])
        answer=canonical_bytes({"text":"question","disposition":"question","claims":[]})
        x=self.q.complete(second["run_id"],answer,"session-B","WORK_AGENT",None)
        a=self.q.export(self.root/"meeting.json",self.root/"receipts.json",[x["turn"]["id"]]);self.assertEqual(a["turn_count"],2)
        self.assertEqual(a["missing_specialists"],["C"]);self.assertFalse(self.q.inspect()["paper_blocked"])
    def test_release_expiry_stale_and_invalid_claim(self):
        j=self.q.claim("A",120)
        with self.assertRaises(ValueError):self.q.complete(j["run_id"],canonical_bytes({"text":"bad","disposition":"present","claims":[{"evidence_id":"e","quote":"wrong"}]}),"session-A","CHATGPT_AGENT",None)
        self.q.release(j["run_id"],"retry")
        k=self.q.claim("A",120);self.assertNotEqual(j["run_id"],k["run_id"])
        with self.assertRaises(ValueError): self.q.complete(j["run_id"],self.answer,"session-A","CHATGPT_AGENT",None)
        # Test deterministic expiry without sleeping.
        with self.q.txn(): self.q.expire(datetime.now(timezone.utc)+timedelta(seconds=121))
        z=self.q.claim("A",120);self.assertNotEqual(z["run_id"],k["run_id"])
        with self.assertRaises(ValueError):self.q.complete(k["run_id"],self.answer,"session-A","CHATGPT_AGENT",None)
    def test_unknown_pack_actor_and_readonly_optional_handoff(self):
        pack=json.loads(self.pack);pack["participants"]=["A","B"]
        absent=self.root/"bad.sqlite"
        with self.assertRaisesRegex(ValueError,"outside material pack"):
            Queue.init(absent,self.raw,canonical_bytes(pack),["A","C"])
        self.assertFalse(absent.exists())
        db=self.root/"handoff.sqlite"
        q=Queue.init(db,self.raw,canonical_bytes(pack),["A","B"])
        try:
            state=q.handoff()
            self.assertEqual(state["status"],"NOT_RUN_PENDING_OPTIONAL")
            self.assertFalse(state["paper_blocked"]);self.assertEqual(state["selected_facts"],[])
            j=q.claim("A",120)
            self.assertEqual(q.handoff()["status"],"PENDING_OPTIONAL")
            q.release(j["run_id"],"not available",True)
            self.assertEqual(q.handoff()["status"],"FAILED_OR_EXPIRED_OPTIONAL")
            b=q.claim("B",120)
            r=q.complete(b["run_id"],self.answer,"session-B","CHATGPT_AGENT",None)
            before=hashlib.sha256(db.read_bytes()).hexdigest()
            read_only=Queue(db,readonly=True)
            try:
                out=self.root/"optional.json"
                x=read_only.handoff([r["turn"]["id"]],out)
                self.assertEqual(x["status"],"VALIDATED_OPTIONAL")
                self.assertEqual(x["selected_facts"][0]["evidence_id"],"e")
                self.assertFalse(x["forecast_or_ledger_changed"])
                self.assertFalse(x["paper_blocked"])
                with self.assertRaises(FileExistsError):read_only.handoff(None,out)
            finally:read_only.close()
            self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(),before)
        finally:q.close()
    def test_cli_and_original_nonoverwrite(self):
        for path,raw in [(self.root/"card.json",self.raw),(self.root/"pack.json",self.pack)]:path.write_bytes(raw)
        cli=Path(__file__).with_name("meeting_queue.py")
        args=[sys.executable,str(cli),"init",str(self.root/"cli.sqlite"),"--card",str(self.root/"card.json"),"--pack",str(self.root/"pack.json"),"--actor","X"]
        r=subprocess.run(args,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        r=subprocess.run(args,capture_output=True,text=True);self.assertNotEqual(r.returncode,0)
        r=subprocess.run([sys.executable,str(cli),"claim",str(self.root/"cli.sqlite"),"--actor","X"],capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertTrue(json.loads(r.stdout)["run_id"])
        h=subprocess.run([sys.executable,str(cli),"handoff",str(self.root/"cli.sqlite")],capture_output=True,text=True)
        self.assertEqual(h.returncode,0,h.stdout+h.stderr);self.assertEqual(json.loads(h.stdout)["status"],"PENDING_OPTIONAL")
        self.assertEqual((self.root/"card.json").read_bytes(),self.raw)
if __name__=="__main__":unittest.main()
