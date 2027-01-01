"""Immutable, transferable checkpoint of an observed-meeting queue.
SQLite backup keeps committed leases/answers/receipts even if a worker disconnects.
No forecasts, paper, or tickets are written. Restore only into a new destination.
The expected outer SHA must come from a trusted external checkpoint record.
"""
import argparse, hashlib, json, os, sqlite3, tempfile, zipfile
from pathlib import Path
from actual_exchange_gate import canonical_bytes
from meeting_queue import Queue

def sha(raw): return hashlib.sha256(raw).hexdigest()
def require(ok, msg):
    if not ok: raise ValueError(msg)
def verify_queue(path):
    q=Queue(path,readonly=True)
    try:
        require(q.con.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite integrity check failed')
        require(not q.con.execute('PRAGMA foreign_key_check').fetchall(),'foreign key check failed')
        card,pack,roster=q.meta()
        hand=q.handoff()
        # The time-dependent status of an expired lease is not part of the identity.
        rows=q.con.execute('SELECT id,actor,kind,parent,status,run_id,claimed_at,lease_until,reason,answer,turn_json,receipt_json FROM jobs ORDER BY rowid').fetchall()
        rawjobs=[{**dict(r),'answer':None if r['answer'] is None else sha(r['answer'])} for r in rows]
        runs=[dict(r) for r in q.con.execute('SELECT * FROM runs ORDER BY rowid')]
        transitions=[dict(r) for r in q.con.execute('SELECT * FROM transitions ORDER BY id')]
        require(len({r['id'] for r in rawjobs})==len(rawjobs),'duplicate job identity')
        return {'card_sha256':sha(card),'pack_sha256':sha(canonical_bytes(pack)), 'actors':roster,
                'jobs':len(rawjobs),'complete_turns':hand['turn_count'],
                'state_sha256':sha(canonical_bytes({'jobs':rawjobs,'runs':runs,'transitions':transitions}))}
    finally:q.close()
def create(source,archive):
    source,archive=Path(source).resolve(),Path(archive).resolve()
    require(source.is_file() and not archive.exists() and archive!=source,'existing source and new archive required')
    with tempfile.TemporaryDirectory() as td:
        snapshot=Path(td)/'meeting_queue.sqlite'
        src=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True);dst=sqlite3.connect(snapshot)
        try:src.backup(dst)
        finally:dst.close();src.close()
        metadata=verify_queue(snapshot);raw=snapshot.read_bytes()
        manifest={'schema':'prism.meeting_checkpoint/v1','queue_sha256':sha(raw),'queue_bytes':len(raw),
                  **metadata,'changes_to_forecast_or_ticket':False,'publication':False}
        with archive.open('xb') as f:
            with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('manifest.json',canonical_bytes(manifest)+b'\n')
                z.writestr('meeting_queue.sqlite',raw)
            f.flush();os.fsync(f.fileno())
        return {**manifest,'archive_sha256':sha(archive.read_bytes()),'archive_bytes':archive.stat().st_size}
def restore(archive,expected,destination):
    archive,destination=Path(archive).resolve(),Path(destination).resolve()
    require(len(expected)==64 and sha(archive.read_bytes())==expected,'outer archive SHA mismatch')
    require(not destination.exists(),'new destination required')
    with zipfile.ZipFile(archive) as z:
        require(sorted(z.namelist())==['manifest.json','meeting_queue.sqlite'] and z.testzip() is None,'invalid archive contents')
        m=json.loads(z.read('manifest.json'));raw=z.read('meeting_queue.sqlite')
    require(m.get('schema')=='prism.meeting_checkpoint/v1' and m.get('queue_bytes')==len(raw) and m.get('queue_sha256')==sha(raw),'queue pin mismatch')
    require(m.get('changes_to_forecast_or_ticket') is False and m.get('publication') is False,'invalid checkpoint scope')
    # Verify in isolated temporary directory before publishing any restored file.
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'queue.sqlite';p.write_bytes(raw)
        metadata=verify_queue(p)
        require(all(m.get(k)==v for k,v in metadata.items()),'queue state pin mismatch')
    with destination.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    require(sha(destination.read_bytes())==m['queue_sha256'],'restored bytes differ')
    return {**m,'archive_sha256':expected,'restored':True}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest='cmd',required=True)
    c=s.add_parser('create');c.add_argument('source');c.add_argument('archive')
    r=s.add_parser('restore');r.add_argument('archive');r.add_argument('sha256');r.add_argument('destination')
    a=p.parse_args()
    result=create(a.source,a.archive) if a.cmd=='create' else restore(a.archive,a.sha256,a.destination)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
