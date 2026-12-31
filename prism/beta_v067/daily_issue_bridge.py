"""Connect archived daily newspaper inputs to specialist dispatch and editorial materials.
Separate immutable sidecars; does not alter, re-issue, or re-register virtual tickets.
Source is the already frozen final daily issue, not an unissued draft.
"""
import argparse, collections, hashlib, json, os, tempfile, shutil
from datetime import datetime,timezone
from pathlib import Path
from persona_runtime import Runtime, verified, dt, digest
from roundtable_v066 import run as meeting
from presentation_materials import run as charts
VERSION='0.6.7-bridge.1'
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,o):
    t=p.with_name(p.name+'.tmp')
    t.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False))
    os.replace(t,p)
FILES=('card.json','forecast.json','snapshot.json','ledger.json','paper.receipt.json')
def source(p):
    v=verified(p); c,f,s=v['card'],v['archive'],v['snapshot']; l,pr=read(p/'ledger.json'),read(p/'paper.receipt.json')
    hashes={k:sha(p/k) for k in FILES}
    if s['ledger_sha256']!=hashes['ledger.json'] or pr['virtual_ledger_sha256']!=hashes['ledger.json']:raise ValueError('ledger mismatch')
    if any(pr[k+'_sha256']!=hashes[k+'.json'] for k in ('card','forecast','snapshot')):raise ValueError('paper receipt mismatch')
    if l['race_id']!=c['race_id'] or l['forecast_run_id']!=f['run_id'] or l['card_hash']!=digest(c) or l['forecast_hash']!=digest(f):raise ValueError('ledger identity')
    if not l['no_purchase'] or l['unit_yen']!=100 or l['virtual_yen']!=100*l['points']:raise ValueError('invalid ledger totals')
    if any(k in f['classification'] for k in ('HOLD','NO_BETS')) and l['points']:raise ValueError('forbidden ledger')
    if sum(x['point_count'] for x in l['submissions'])!=l['points']:raise ValueError('ledger sum')
    if set(x['submission_id'] for x in pr['virtual_edge_refs'])!=set(x['submission_id'] for x in l['submissions']):raise ValueError('paper submission mismatch')
    tickets=[t['ticket_id'] for s in l['submissions'] for t in s['tickets']]
    if len(set(tickets))!=len(tickets):raise ValueError('duplicate ticket')
    if not (dt(s['saved_at'])<=dt(s['ledger_saved_at'])<dt(c['post_time']) and dt(pr['paper_generated_at'])<dt(c['post_time'])):raise ValueError('not preoff')
    return v,l,pr,hashes
def event_record(rt,eid):
    row=rt.db.execute('SELECT status,receipt,error FROM events WHERE id=?',(eid,)).fetchone()
    if not row:raise ValueError('dispatch missing')
    if row['status']=='FAILED':raise ValueError(row['error'])
    if row['status']!='DONE':raise ValueError('not completed')
    return json.loads(row['receipt'])
def claimed_comp(src,receipt):
    f=src['archive'];comp=receipt['computation']
    by={j['report']['engine_role']:j['report'] for j in comp['jobs'] if j['status']=='EXECUTED_LOCAL_RULE'}
    by['arcana']=comp['entertainment']
    if set(by)!=set(f['readers']):raise ValueError('local reader mismatch')
    checks={}
    for k,v in by.items():
        orig=f['readers'][k]
        # Same rule + same archived evidence should reproduce same numbers, not same execution ID.
        nowrank=[(x['number'],x['score']) for x in v['ranking']]
        oldrank=[(x['number'],x['score']) for x in orig['ranking']]
        checks[k]={'rank_reproduced':nowrank==oldrank,'original_run_id':orig['run_id'],'new_run_id':v['engine_run_id']}
    return checks
def stable_receipt(p,hashes):
    old=read(p/'bridge_receipt.json')
    if old['source_hashes']!=hashes:raise ValueError('existing sidecar source changed')
    if any(sha(p/k)!=v for k,v in old['files'].items()):raise ValueError('existing sidecar artifact changed')
    return old
def run_one(p,out,rt,mode):
    src,l,pr,hashes=source(p)
    dest=out/p.name
    if dest.exists():return stable_receipt(dest,hashes)
    # Event ID deterministic from frozen source; repeated runs reuse the same computation.
    eid=rt.enqueue('PRE_DAY',p,src['snapshot']['saved_at'],mode=mode)
    rt.dispatch_due();rec=event_record(rt,eid)
    if 'computation' not in rec:raise ValueError('no runtime computation')
    checks=claimed_comp(src,rec)
    temp=Path(tempfile.mkdtemp(prefix='.pending-',dir=out))
    try:
        write(temp/'runtime_receipt.json',rec)
        m=meeting(p,temp/'meeting')
        charts(temp/'meeting',p/'card.json',temp/'presentations')
        if hashes!={k:sha(p/k) for k in FILES}:raise ValueError('source mutated')
        comp=rec['computation']; f=src['archive']
        row={'version':VERSION,'race_id':src['card']['race_id'],'source_code':p.name,'source_hashes':hashes,'event_id':eid,'completed_at':now(),'mode':rec['mode'],'publication':'SEPARATE_INTERNAL_SIDECAR_NOT_REISSUED','heads':len(src['card']['horses']),'source_classification':f['classification'],'source_points':l['points'],'source_virtual_yen':l['virtual_yen'],'source_paper_verified':True,'jobs':dict(collections.Counter(j['status'] for j in comp['jobs'])),'ranks':checks,'all_ranks_reproduced':all(x['rank_reproduced'] for x in checks.values()),'materials':m['materials'],'turns':m['turns'],'selection_count':m['selected'],'extra_graphs':len(list((temp/'presentations').glob('*.svg'))),'forecasts_changed':False,'tickets_added':0,'no_purchase':True,'limitations':['会議文は既存ルールの文型試作、独立AIによる実討議ではない','未取得映像・調教・取材・モデル校正は未完','新聞掲載内容を変更していない']}
        row['files']={str(x.relative_to(temp)):sha(x) for x in temp.rglob('*') if x.is_file()}
        write(temp/'bridge_receipt.json',row)
        os.rename(temp,dest)
        return row
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True);raise
def run(root,out,mode='REPLAY'):
    root=root.resolve();out=out.resolve()
    if root==out or root in out.parents or out in root.parents:raise ValueError('separate source/output required')
    out.mkdir(parents=True,exist_ok=True);rt=Runtime(out/'queue.sqlite')
    reports=[];errors=[]
    try:
        for p in sorted(root.iterdir()):
            if not p.is_dir():continue
            try:
                row=run_one(p,out,rt,mode)
                reports.append(row);print(p.name,row['heads'],row['all_ranks_reproduced'],row['turns'],flush=True)
            except Exception as e:errors.append({'code':p.name,'error':str(e)});print(p.name,'FAILED',str(e),flush=True)
        st=rt.status()
        s={'version':VERSION,'checked_at':now(),'mode':mode,'count':len(reports),'heads':sum(x['heads'] for x in reports),'source_points':sum(x['source_points'] for x in reports),'source_virtual_yen':sum(x['source_virtual_yen'] for x in reports),'ranking_reproduced':sum(x['all_ranks_reproduced'] for x in reports),'jobs':dict(sum((collections.Counter(x['jobs']) for x in reports),collections.Counter())),'materials':sum(x['materials'] for x in reports),'turns':sum(x['turns'] for x in reports),'extra_graphs':sum(x['extra_graphs'] for x in reports),'computations':st['computations'],'queue_events':len(st['events']),'errors':errors,'new_tickets':0,'no_purchase':True,'no_source_mutation':True,'publication':'NOTE: sidecar generated against final issue receipts; original issue not republished','races':[{k:x[k] for k in ('race_id','source_code','event_id','source_classification','heads','source_points','all_ranks_reproduced','turns')} for x in reports]}
        write(out/'daily_bridge_summary.json',s)
        return s
    finally:rt.close()
def main():
    a=argparse.ArgumentParser();a.add_argument('--final-issue-dir',required=True,type=Path);a.add_argument('--sidecar',required=True,type=Path);a.add_argument('--mode',choices=['REPLAY','LIVE'],default='REPLAY')
    p=a.parse_args();s=run(p.final_issue_dir,p.sidecar,p.mode)
    print(json.dumps({k:v for k,v in s.items() if k!='races'},ensure_ascii=False))
    if s['errors']:raise SystemExit(1)
if __name__=='__main__':main()
