"""Durable API-free dispatch queue for observed specialist agents.

The observer claims before dispatch and records returned answer bytes. This module
does not launch agents and cannot cryptographically attest remote execution.
Quick start (all files newly created, no published-original writes):
  python meeting_queue.py init new.sqlite --card frozen/card.json --pack pack.json --actor A --actor B
  python meeting_queue.py claim new.sqlite --actor A
  # Observer dispatches the claimed job to the actual agent, then records exact JSON reply.
  python meeting_queue.py complete new.sqlite RUN --answer reply.json --session-id ACTUAL_SESSION --origin CHATGPT_AGENT
  python meeting_queue.py enqueue new.sqlite --actor B --reply-to COMPLETED_TURN_ID
  python meeting_queue.py inspect new.sqlite
  python meeting_queue.py handoff new.sqlite --output handoff.json --select TURN_ID
  python meeting_queue.py export new.sqlite --meeting meeting.json --receipts receipts.json --select TURN_ID
For a failed optional agent use fail, or release to retry. Expired leases become
pending on inspect/claim. The original answer bytes and their SHA are retained
in jobs.answer and the receipt, and claims are validated before completion.
Never point the queue or exports at originals.
"""
import argparse
import contextlib
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from actual_exchange_gate import (validate_exchange, timestamp, digest,
                                  GateError, canonical_bytes)

def now():
    return datetime.now(timezone.utc)

def read(path):
    return Path(path).read_bytes()

def die(msg):
    raise ValueError(msg)

def ensure(x, msg):
    if not x:
        die(msg)

def parse(raw):
    x = json.loads(raw)
    ensure(isinstance(x, dict), "expected JSON object")
    return x

class Queue:
    def __init__(self, db, readonly=False):
        self.db = Path(db)
        ensure(self.db.is_file(), "queue DB missing")
        self.con = sqlite3.connect(self.db.resolve().as_uri()+"?mode=ro" if readonly else self.db, uri=readonly, isolation_level=None, timeout=15)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys=ON")
        if not readonly:
            self.con.execute("PRAGMA synchronous=FULL")
        ensure(self.con.execute("PRAGMA application_id").fetchone()[0] == 0x50524d37,
               "not a PRISM queue")
    @classmethod
    def init(cls, db, card, pack, actors):
        db = Path(db)
        c,p = parse(card),parse(pack)
        sha = hashlib.sha256(card).hexdigest()
        ensure(p.get("card_sha256") == sha, "pack/card mismatch")
        cutoff = timestamp(p.get("cutoff"))
        post = timestamp(c.get("post_time"))
        ensure(cutoff < post and now() < post, "invalid preoff cutoff")
        actors = list(actors)
        ensure(actors and len(set(actors)) == len(actors) and all(isinstance(a,str) and a.strip() for a in actors), "invalid roster")
        if "participants" in p:
            participants=p["participants"]
            ensure(isinstance(participants,list) and all(isinstance(a,str) and a.strip() for a in participants),
                   "invalid pack participants")
            ensure(set(actors).issubset(participants),"actor outside material pack participants")
        ensure(isinstance(p.get("evidence"),list), "missing evidence pack")
        # Exclusive creation; never overwrite or convert an existing input.
        with db.open("xb"): pass
        con = sqlite3.connect(db)
        try:
            con.executescript("""
            CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK(id=1),card BLOB NOT NULL,pack BLOB NOT NULL,roster TEXT NOT NULL);
            CREATE TABLE jobs(id TEXT PRIMARY KEY,actor TEXT NOT NULL,kind TEXT NOT NULL,parent TEXT, status TEXT NOT NULL,
              run_id TEXT UNIQUE,claimed_at TEXT,lease_until TEXT,reason TEXT,answer BLOB,turn_json TEXT,receipt_json TEXT,
              FOREIGN KEY(parent) REFERENCES jobs(id));
            CREATE TABLE transitions(id INTEGER PRIMARY KEY,job TEXT NOT NULL,status TEXT NOT NULL,at TEXT NOT NULL,run_id TEXT,reason TEXT);
            CREATE TABLE runs(run_id TEXT PRIMARY KEY,job TEXT NOT NULL,claim_at TEXT NOT NULL);
            """)
            con.execute("PRAGMA application_id="+str(0x50524d37))
            con.execute("INSERT INTO meta VALUES(1,?,?,?)",(card,pack,json.dumps(actors,ensure_ascii=False)))
            for a in actors:
                j=uuid4().hex
                con.execute("INSERT INTO jobs(id,actor,kind,status) VALUES(?,?,?,?)",(j,a,"presentation","PENDING"))
                con.execute("INSERT INTO transitions(job,status,at) VALUES(?,?,?)",(j,"PENDING",now().isoformat()))
            con.commit()
        finally:
            con.close()
        return cls(db)
    @contextlib.contextmanager
    def txn(self):
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.con.execute("COMMIT")
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
    def close(self):
        self.con.close()
    def meta(self):
        r = self.con.execute("SELECT * FROM meta WHERE id=1").fetchone()
        return r["card"],parse(r["pack"]),json.loads(r["roster"])
    def check_preoff(self, when):
        raw,p,_=self.meta()
        ensure(timestamp(p["cutoff"])<=when<timestamp(parse(raw)["post_time"]), "not in source cutoff/pre-off window")
    def trans(self,j,status,at,run=None,reason=None):
        self.con.execute("INSERT INTO transitions(job,status,at,run_id,reason) VALUES(?,?,?,?,?)",(j,status,at.isoformat(),run,reason))
    def expire(self, at):
        rows=self.con.execute("SELECT * FROM jobs WHERE status='CLAIMED'").fetchall()
        for r in rows:
            if timestamp(r["lease_until"])<=at:
                self.trans(r["id"],"EXPIRED",at,r["run_id"],"lease timeout")
                self.con.execute("UPDATE jobs SET status='PENDING',run_id=NULL,claimed_at=NULL,lease_until=NULL,reason=? WHERE id=?",("lease timeout",r["id"]))
    def enqueue(self,actor,reply_to):
        with self.txn():
            at=now();self.check_preoff(at)
            _,_,roster=self.meta()
            ensure(actor in roster,"actor outside roster")
            r=self.con.execute("SELECT * FROM jobs WHERE id=? AND status='COMPLETE'",(reply_to,)).fetchone()
            ensure(r is not None and r["actor"]!=actor,"reply must target completed turn by different actor")
            j=uuid4().hex
            self.con.execute("INSERT INTO jobs(id,actor,kind,parent,status) VALUES(?,?,?,?,?)",(j,actor,"reply",reply_to,"PENDING"))
            self.trans(j,"PENDING",at)
            return {"job_id":j,"actor":actor,"reply_to":reply_to}
    def claim(self,actor,lease_seconds):
        ensure(isinstance(lease_seconds,int) and 0<lease_seconds<=86400,"invalid lease")
        with self.txn():
            at=now();self.check_preoff(at);self.expire(at)
            raw,p,roster=self.meta()
            ensure(actor in roster,"actor outside roster")
            j=self.con.execute("SELECT * FROM jobs WHERE actor=? AND status='PENDING' ORDER BY rowid LIMIT 1",(actor,)).fetchone()
            ensure(j is not None,"no pending job")
            run=uuid4().hex
            post=timestamp(parse(raw)["post_time"])
            expiry=min(at+timedelta(seconds=lease_seconds),post)
            self.con.execute("UPDATE jobs SET status='CLAIMED',run_id=?,claimed_at=?,lease_until=?,reason=NULL WHERE id=?",(run,at.isoformat(),expiry.isoformat(),j["id"]))
            self.con.execute("INSERT INTO runs VALUES(?,?,?)",(run,j["id"],at.isoformat()))
            self.trans(j["id"],"CLAIMED",at,run)
            prior=None
            if j["parent"]:
                prior=json.loads(self.con.execute("SELECT turn_json FROM jobs WHERE id=?",(j["parent"],)).fetchone()[0])
            return {"job_id":j["id"],"run_id":run,"actor":actor,"kind":j["kind"],"reply_to":j["parent"],"parent_turn":prior,
                    "claimed_at":at.isoformat(),"lease_until":expiry.isoformat(),"card_sha256":p["card_sha256"],"cutoff":p["cutoff"]}
    def exchange(self, selections=None):
        raw,p,roster=self.meta()
        # Receipt timestamps and parent completion ordering are captured by transition IDs.
        rows=self.con.execute("""SELECT j.* FROM jobs j JOIN transitions t ON j.id=t.job
               WHERE j.status='COMPLETE' AND t.status='COMPLETE' ORDER BY t.id""").fetchall()
        turns=[json.loads(r["turn_json"]) for r in rows]
        receipts=[json.loads(r["receipt_json"]) for r in rows]
        meeting={"schema":"prism.actual_exchange.v1","card_sha256":p["card_sha256"],"cutoff":p["cutoff"],"roster":roster,"evidence":p["evidence"],"turns":turns,"editorial_selection":list(selections or [])}
        return meeting,{"receipts":receipts},raw
    def complete(self,run,answer,session,origin,observed):
        a=parse(answer);at=now()
        ensure(set(a)=={"text","disposition","claims"},"answer must contain exact text, disposition, claims")
        ensure(session and origin in {"CHATGPT_AGENT","WORK_AGENT"},"observer must supply agent session and origin")
        t_obs=timestamp(observed) if observed else at
        with self.txn():
            self.check_preoff(t_obs);self.check_preoff(at)
            r=self.con.execute("SELECT * FROM jobs WHERE run_id=? AND status='CLAIMED'",(run,)).fetchone()
            ensure(r is not None,"unclaimed/stale/completed run")
            ensure(timestamp(r["claimed_at"]) <= t_obs <= at, "observed time outside claimed execution")
            ensure(at < timestamp(r["lease_until"]), "lease expired")
            _,p,_=self.meta()
            t={"id":r["id"],"actor":r["actor"],"run_id":run,"session_id":session,"receipt_id":uuid4().hex,"kind":r["kind"],"reply_to":r["parent"],**a}
            receipt={"id":t["receipt_id"],"actor":r["actor"],"run_id":run,"session_id":session,"origin":origin,"observed_at":t_obs.isoformat(),"card_sha256":p["card_sha256"],"turn_sha256":digest(t),
                     "answer_sha256":hashlib.sha256(answer).hexdigest()}
            m,rs,raw=self.exchange()
            m["turns"].append(t);rs["receipts"].append(receipt)
            result=validate_exchange(m,rs,raw)
            self.con.execute("UPDATE jobs SET status='COMPLETE',answer=?,turn_json=?,receipt_json=? WHERE id=?",(answer,json.dumps(t,ensure_ascii=False),json.dumps(receipt,ensure_ascii=False),r["id"]))
            self.trans(r["id"],"COMPLETE",at,run)
            return {"turn":t,"receipt":receipt,"validation":result}
    def release(self,run,reason,failed=False):
        ensure(reason.strip(),"reason required")
        with self.txn():
            r=self.con.execute("SELECT * FROM jobs WHERE run_id=? AND status='CLAIMED'",(run,)).fetchone()
            ensure(r is not None,"unclaimed/stale/completed run")
            status="FAILED_OPTIONAL" if failed else "PENDING"
            self.con.execute("UPDATE jobs SET status=?,reason=?,run_id=NULL,claimed_at=NULL,lease_until=NULL WHERE id=?",(status,reason,r["id"]))
            self.trans(r["id"],"FAILED_OPTIONAL" if failed else "RELEASED",now(),run,reason)
            return {"job_id":r["id"],"status":status,"reason":reason}
    def inspect(self):
        at=now()
        with self.txn():
            self.expire(at)
            result=[dict(r) for r in self.con.execute("SELECT id,actor,kind,parent,status,run_id,claimed_at,lease_until,reason FROM jobs ORDER BY rowid")]
        return {"jobs":result,"paper_blocked":False}
    def handoff(self, selections=None, output=None):
        """Read-only editorial status. Never creates a forecast or changes an issue.

        Expiration is shown without writing; inspect/claim are the mutating
        recovery commands. A completed turn must pass exchange and raw-answer
        consistency checks before any fact can be selected.
        """
        self.con.execute("BEGIN")
        try:
            at=now()
            m,r,raw=self.exchange(selections)
            jobs=self.con.execute("SELECT id,actor,kind,parent,status,claimed_at,lease_until,reason,answer,receipt_json FROM jobs ORDER BY rowid").fetchall()
            details=[]
            for j in jobs:
                status=j["status"]
                if status=="CLAIMED" and timestamp(j["lease_until"])<=at:
                    status="LEASE_EXPIRED_OPTIONAL"
                details.append({"job_id":j["id"],"actor":j["actor"],"kind":j["kind"],"reply_to":j["parent"],"status":status,"reason":j["reason"]})
            card_sha=hashlib.sha256(raw).hexdigest()
            ensure(m["card_sha256"]==card_sha,"pack/card mismatch")
            participants=self.meta()[1].get("participants")
            if participants is not None:
                ensure(set(m["roster"]).issubset(participants),"actor outside material pack participants")
            result={"schema":"prism.meeting_handoff.v1","card_sha256":card_sha,"source_cutoff":m["cutoff"],
                    "status_as_of":at.isoformat(),"paper_blocked":False,
                    "forecast_or_ledger_changed":False,"automatic_publication":False,
                    "jobs":details,"turn_count":0,"selected_facts":[],"editorial_selection":[],
                    "validation":None}
            if m["turns"]:
                for j in jobs:
                    if j["status"]=="COMPLETE":
                        ensure(j["answer"] is not None and hashlib.sha256(j["answer"]).hexdigest()==json.loads(j["receipt_json"])["answer_sha256"],"stored answer bytes mismatch")
                validation=validate_exchange(m,r,raw)
                result.update(status="VALIDATED_OPTIONAL",turn_count=validation["turn_count"],selected_facts=validation["selected_facts"],editorial_selection=validation["editorial_selection"],validation=validation)
            else:
                ensure(not selections,"cannot select nonexistent turn")
                statuses={j["status"] for j in details}
                if statuses & {"FAILED_OPTIONAL","LEASE_EXPIRED_OPTIONAL"}:
                    status="FAILED_OR_EXPIRED_OPTIONAL"
                elif "CLAIMED" in statuses:
                    status="PENDING_OPTIONAL"
                else:
                    status="NOT_RUN_PENDING_OPTIONAL"
                result.update(status=status)
        finally:
            self.con.execute("ROLLBACK")
        if output is not None:
            with Path(output).open("xb") as f:f.write(canonical_bytes(result))
        return result
    def export(self, meeting_path, receipts_path, selections):
        m,r,raw=self.exchange(selections)
        result=validate_exchange(m,r,raw)
        # Never overwrite originals; export separate, new files only.
        for path in [meeting_path,receipts_path]:
            ensure(not Path(path).exists(),"export destination exists")
        for path,data in [(meeting_path,m),(receipts_path,r)]:
            with Path(path).open("xb") as f:f.write(canonical_bytes(data))
        return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="command",required=True)
    q=s.add_parser("init");q.add_argument("db");q.add_argument("--card",required=True);q.add_argument("--pack",required=True);q.add_argument("--actor",action="append",required=True)
    q=s.add_parser("claim");q.add_argument("db");q.add_argument("--actor",required=True);q.add_argument("--lease-seconds",type=int,default=600)
    q=s.add_parser("enqueue");q.add_argument("db");q.add_argument("--actor",required=True);q.add_argument("--reply-to",required=True)
    q=s.add_parser("complete");q.add_argument("db");q.add_argument("run_id");q.add_argument("--answer",required=True);q.add_argument("--session-id",required=True);q.add_argument("--origin",choices=["CHATGPT_AGENT","WORK_AGENT"],required=True);q.add_argument("--observed-at")
    for command in ["fail","release"]:
        q=s.add_parser(command);q.add_argument("db");q.add_argument("run_id");q.add_argument("--reason",required=True)
    q=s.add_parser("inspect");q.add_argument("db")
    q=s.add_parser("handoff");q.add_argument("db");q.add_argument("--output");q.add_argument("--select",action="append")
    q=s.add_parser("export");q.add_argument("db");q.add_argument("--meeting",required=True);q.add_argument("--receipts",required=True);q.add_argument("--select",action="append")
    a=p.parse_args(argv);queue=None
    try:
        if a.command=="init":
            queue=Queue.init(a.db,read(a.card),read(a.pack),a.actor);v=queue.inspect()
        else:
            queue=Queue(a.db,readonly=a.command=="handoff")
            if a.command=="claim":v=queue.claim(a.actor,a.lease_seconds)
            elif a.command=="enqueue":v=queue.enqueue(a.actor,a.reply_to)
            elif a.command=="complete":v=queue.complete(a.run_id,read(a.answer),a.session_id,a.origin,a.observed_at)
            elif a.command in {"fail","release"}:v=queue.release(a.run_id,a.reason,a.command=="fail")
            elif a.command=="handoff":v=queue.handoff(a.select,a.output)
            elif a.command=="export":v=queue.export(a.meeting,a.receipts,a.select)
            else:v=queue.inspect()
        print(json.dumps(v,ensure_ascii=False));return 0
    except (ValueError,OSError,sqlite3.Error,GateError) as e:
        print(json.dumps({"status":"REJECTED","reason":str(e)},ensure_ascii=False));return 1
    finally:
        if queue:queue.close()
if __name__=="__main__":raise SystemExit(main())
