"""PRISM v0.6.8 incremental PREOFF integration candidate.

Reads a normalized, source-timestamped official card once, preserving original bytes.
One committed rule forecast per immutable input/event. v065 queue receipts reuse
that run, v066 materials and v067 specialist jobs bind to its frozen copy.
Optional specialist failure never prevents paper handoff. No network, no purchase,
no odds/probability claims or automatic publication/settlement.
"""
from __future__ import annotations
import argparse, copy, fcntl, hashlib, json, os, shutil, tempfile
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4

from prism_beta.core import validate, digest
from live_pipeline import local_reports
from persona_runtime import Runtime, verified, ROLES, TEAMS, load_roster
from virtual_ledger import ledger
from roundtable_v066 import run as meeting
from presentation_materials import run as charts
from specialist_evidence import run as specialist_jobs
from render_annual_v068 import render

VERSION = '0.6.8-preoff.3'
GOOD_HISTORY = {'ANNUAL_OFFICIAL_ARCHIVE_PARTIAL','VISIBLE_CURRENT_CARD_RECENT_RUNS'}
EVENTS = {'DRAW','PRE_DAY','RACE_DAY'}
TARGET_FIELDS = {'result','results','winner','finish','finish_order','payout','refund','payoff','post_race','result_time'}
NAR = 'nar_dirt'

def now(): return datetime.now(timezone.utc)
def stamp(v):
    x=datetime.fromisoformat(v)
    if x.utcoffset() is None: raise ValueError('naive timestamp')
    return x
def sha(b): return hashlib.sha256(b).hexdigest()
def file_sha(p): return sha(p.read_bytes())
def read(p): return json.loads(p.read_bytes())
def raw(o): return json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False).encode()
def write(p,o):
    with p.open('xb') as f:
        f.write(raw(o));f.flush();os.fsync(f.fileno())
def verify_manifest(d, manifest):
    for name,expected in manifest.items():
        p=d/name
        if not p.is_file() or file_sha(p)!=expected:
            raise ValueError('immutable stage artifact mismatch: '+name)
def hashes(d):
    return {str(p.relative_to(d)):file_sha(p) for p in sorted(d.rglob('*')) if p.is_file()}
def finish_dir(tmp,dest):
    if dest.exists():raise FileExistsError(dest)
    tmp.rename(dest)
def stage_tmp(root,label):
    return Path(tempfile.mkdtemp(prefix='.'+label+'-',dir=root))

def check_source(c,t):
    validate(c)
    post=stamp(c['post_time'])
    if t>=post: raise ValueError('postoff: cannot create new preoff forecast')
    if c.get('stage')!='NUMBERED_CONFIRMED':raise ValueError('numbered confirmed card required')
    if not c.get('result_fields_excluded') or not c.get('sources'):raise ValueError('unverified result exclusion or sources')
    if set(c)&TARGET_FIELDS:raise ValueError('target result fields')
    observed=[]
    for s in c['sources']:
        if not s.get('url') or not s.get('observed_at'):raise ValueError('source timestamp/url missing')
        ts=stamp(s['observed_at'])
        if ts>t:raise ValueError('future source')
        if not any(isinstance(s.get(k),str) and len(s[k])==64 and all(q in '0123456789abcdef' for q in s[k]) for k in ('sha256','capture_sha256')):
            raise ValueError('source SHA missing')
        observed.append(ts)
    for h in c['horses']:
        if set(h)&TARGET_FIELDS:raise ValueError('target result fields in runner')
        cutoff=min(post.date(),t.astimezone(post.tzinfo).date()+timedelta(days=1))
        for r in h.get('past_runs',[]):
            if date.fromisoformat(r['date'])>=cutoff:raise ValueError('future historical row')
        if h.get('odds_observed_at') and stamp(h['odds_observed_at'])>t:raise ValueError('future odds')
        for o in h.get('observations',[]):
            if o.get('observed_at') and stamp(o['observed_at'])>t:raise ValueError('future observation')
    return max(observed)

def coverage(c):
    day=stamp(c['post_time']).date()
    rows=[]
    for h in c['horses']:
        rs=[r for r in h.get('past_runs',[]) if r.get('surface')==c['surface'] and r.get('finish') is not None and 0<(day-date.fromisoformat(r['date'])).days<=365]
        if not rs:rows.append({'number':h['number'],'name':h['name'],'reason':'NO_RECENT_COMPARABLE_RUN'})
        elif h.get('archive_identity',{}).get('status')=='NO_MATCH_OR_AMBIGUOUS':
            rows.append({'number':h['number'],'name':h['name'],'reason':'IDENTITY_NOT_RECONCILED'})
    mixed=sorted(h['number'] for h in c['horses'] if any(r.get('provider')=='JRA' or str(r.get('venue','')).startswith(('J','Ｊ')) for r in h.get('past_runs',[])))
    return {'missing':rows,'mixed_JRA_NAR_runner_numbers':mixed,'all_horses':len(c['horses']),'history_basis':c.get('history_basis')}

def gate(c,f,mode,restriction):
    cov=coverage(c);f['archive_coverage']=cov;f['draft_marks_only']=True
    f.setdefault('limitations',[])
    f['limitations'].append('v068発行前統合試験、確率校正・実購入なし')
    if f['classification'].startswith('HOLD') or restriction=='HOLD' or cov['missing'] or c.get('history_basis') not in GOOD_HISTORY or not f.get('editor_sources') or len(f.get('editor_rankings',[])) != len(c['horses']) or any(r.get('score') is None for r in f.get('editor_rankings',[])):
        f['classification']='HOLD_RECENT_COMPARATIVE_EVIDENCE_INCOMPLETE'
        f['editor_rankings']=[];f['editor_sources']=[]
    elif cov['mixed_JRA_NAR_runner_numbers'] or restriction=='NO_BETS':
        f['classification']='LIVE_PREOFF_MIXED_JRA_NAR_UNCALIBRATED_NO_BETS' if cov['mixed_JRA_NAR_runner_numbers'] else 'LIVE_PREOFF_RESTRICTED_NO_BETS'
    else:
        f['classification']='LIVE_PREOFF_NAR_ARCHIVE_WINDOW_TRIAL'
    if mode=='DEVELOPMENT':
        f['classification']+= '_DEVELOPMENT_ISOLATED_NO_BETS'
    return f

def freeze_ledger(c,f):
    l=ledger(f,c)
    if any(k in f['classification'] for k in ('HOLD','NO_BETS')):
        for x in l['submissions']:
            x.update(tickets=[],point_count=0,virtual_yen=0,status='HOLD_NO_BET',reason='比較資料不足または制約付き参考比較')
        l.update(points=0,virtual_yen=0,editorial_gate='NO_VIRTUAL_TICKETS')
    return l

def fallback_report(c,exc):
    """No invention of specialist IDs or rankings when forecasting engine errors."""
    return {'race_id':c['race_id'],'classification':'HOLD_ENGINE_ERROR','created_at':now().isoformat(),'run_id':uuid4().hex,'common_card_hash':digest(c),'field_size':len(c['horses']),'readers':{},'editor_rankings':[],'editor_sources':[],'jockey_pair_evidence':[],'annual_context':None,'tickets':[],'limitations':['予想処理エラー、資料のみ掲載'],'engine_error':f'{type(exc).__name__}: {exc}'}

class BoundRuntime(Runtime):
    """v065 actual SQLite event/queue machinery, replacing its replay compute with
    an exact receipt binding to the already executed independent local rules.
    No duplicate call to local_reports, no synthetic execution of missing roles.
    """
    def _compute(self,src,tmp):
        c=src['card'];f=src['archive'];roster,rhash=load_roster();before=digest(c)
        field={(h['number'],h['name']) for h in c['horses']}
        facts={};seen=set();teams={}
        for t,(rep,members,role) in TEAMS.items():
            ms=list(dict.fromkeys([rep,*members,*tmp.get(t,[])]))
            teams[t]={'representative':rep,'members':ms,'temporary_members':[m for m in ms if m not in [rep,*members]],'engine_role':role}
        for k,r in f.get('readers',{}).items():
            if k not in ROLES or {(q['number'],q['name']) for q in r['rows']}!=field or len(r['rows'])!=len(field) or r['run_id'] in seen:
                raise ValueError('invalid immutable reader evidence')
            seen.add(r['run_id']);facts[ROLES[k]]={'engine_role':k,'engine_run_id':r['run_id'],'engine_status':r['status'],'rows':r['rows'],'ranking':r['ranking']}
            if k=='arcana':facts[ROLES[k]]['symbolic']=r.get('symbolic')
        jobs=[]
        for name,rec in roster.items():
            j={'job_id':uuid4().hex,'person_id':rec['person_id'],'person':name,'teams':[k for k,t in teams.items() if name in t['members']],'input_hash':before,'completed_at':now().isoformat()}
            if name in facts:
                j.update(status='BOUND_EXISTING_EXECUTED_LOCAL_RULE',report=facts[name])
            elif name=='篠宮律':
                j.update(status='BOUND_EXISTING_AGGREGATION_ONLY',report={'ranking':f['editor_rankings'],'sources':f['editor_sources'],'publication_status':'DRAFT_LIMITED_EVIDENCE' if f['editor_rankings'] else 'HOLD_DISPLAY_CARD_ONLY','independent_editor_review':'NOT_IMPLEMENTED','official_publish':False})
            else:j.update(status='NOT_IMPLEMENTED_IN_FORECAST',reason='NO_FRAME_EVIDENCE' if name=='三崎レイ' else 'INDEPENDENT_ENGINE_NOT_IMPLEMENTED')
            jobs.append(j)
        return {'version':VERSION,'run_id':uuid4().hex,'forecast_execution_id':f['run_id'],'completed_at':now().isoformat(),'race_id':c['race_id'],'post_time':c['post_time'],'archive_saved_at':src['snapshot']['saved_at'],'card_hash':before,'card_sha':src['card_sha'],'archive_forecast_sha':src['archive_sha'],'roster_sha':rhash,'roster_count':len(roster),'teams':teams,'jobs':jobs,'entertainment':{**facts.get('月詠紫苑',{}),'person':'月詠紫苑','excluded_from_editor':True},'engine_count':len(seen),'rule_evaluations_repeated':0,'network_requests':0,'actual_bets':0,'auto_weights_changed':False}

def freeze_base(source,c,eventdir,meta):
    base=eventdir/'frozen'
    if base.exists():
        s=read(base/'snapshot.json')
        verify_manifest(base,{'card.json':s['card_sha256'],'forecast.json':s['forecast_sha256'],'ledger.json':s['ledger_sha256']})
        if s['card_sha256']!=meta['input_sha256'] or s['event_id']!=meta['event_id']:raise ValueError('frozen event mismatch')
        verified(base)
        f=read(base/'forecast.json');l=read(base/'ledger.json')
        if l['forecast_hash']!=digest(f) or s['execution']!=f['run_id'] or l['points'] and any(k in f['classification'] for k in ('HOLD','NO_BETS')):raise ValueError('invalid frozen ledger')
        return base,f,l
    check_source(c,now())
    if c.get('race_type')!='flat' or c.get('surface')!='dirt' or c.get('model_family')!=NAR:
        raise ValueError('unsupported discipline: route to fact-only paper')
    temp=stage_tmp(eventdir,'forecast')
    try:
        try:f=local_reports(copy.deepcopy(c))
        except Exception as e:f=fallback_report(c,e)
        f=gate(c,f,meta['mode'],meta['restriction'])
        if f['common_card_hash']!=digest(c):raise ValueError('forecast/card mismatch')
        l=freeze_ledger(c,f)
        (temp/'card.json').write_bytes(source);write(temp/'forecast.json',f);write(temp/'ledger.json',l)
        saved=now()
        if saved>=stamp(c['post_time']):raise ValueError('postoff during execution')
        s={'saved_at':saved.isoformat(),'post':c['post_time'],'execution':f['run_id'],'card_sha256':file_sha(temp/'card.json'),'forecast_sha256':file_sha(temp/'forecast.json'),'ledger_sha256':file_sha(temp/'ledger.json'),'ledger_saved_at':saved.isoformat(),'snapshot_origin':VERSION+' '+meta['mode'],'event_id':meta['event_id']}
        write(temp/'snapshot.json',s)
        verified(temp)
        finish_dir(temp,base)
        return base,f,l
    finally:
        if temp.exists():shutil.rmtree(temp)

def optional(root,base,name,fn):
    dest=root/name
    if dest.exists():
        receipt=read(dest/'stage_receipt.json');verify_manifest(dest,receipt['files'])
        if receipt['forecast_sha256']!=file_sha(base/'forecast.json'):raise ValueError('stage bound to different forecast')
        return receipt
    temp=stage_tmp(root,name)
    started=now()
    try:
        try:
            details=fn(temp)
            receipt={'stage':name,'status':'COMPLETE','started_at':started.isoformat(),'completed_at':now().isoformat(),'forecast_sha256':file_sha(base/'forecast.json'),'details':details,'files':hashes(temp)}
        except Exception as e:
            # Neither partial artifacts nor claimed material are exposed to editorial gate.
            for p in temp.iterdir():
                if p.is_dir():shutil.rmtree(p)
                else:p.unlink()
            receipt={'stage':name,'status':'FAILED_OPTIONAL_NOT_BLOCKING','started_at':started.isoformat(),'completed_at':now().isoformat(),'forecast_sha256':file_sha(base/'forecast.json'),'error':f'{type(e).__name__}: {e}','files':{}}
        write(temp/'stage_receipt.json',receipt)
        finish_dir(temp,dest)
        return receipt
    finally:
        if temp.exists():shutil.rmtree(temp)

def run_event(card_path,out_root,config,mode='DEVELOPMENT',stage='PRE_DAY',restriction='AUTO',render_paper=False):
    if mode not in ('DEVELOPMENT','LIVE') or stage not in EVENTS or restriction not in ('AUTO','HOLD','NO_BETS'):raise ValueError('invalid event settings')
    card_path=Path(card_path).resolve();out_root=Path(out_root).resolve();config=Path(config).resolve()
    if out_root==card_path.parent or out_root in card_path.parents or card_path.parent in out_root.parents:raise ValueError('source/output must be disjoint')
    source=card_path.read_bytes();c=json.loads(source);inputsha=sha(source)
    event_id=digest([VERSION,c['race_id'],inputsha,mode,restriction,file_sha(config)])
    out_root.mkdir(parents=True,exist_ok=True);d=out_root/event_id;d.mkdir(exist_ok=True)
    with (d/'.lock').open('a+b') as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
        ep=d/'event.json'
        if ep.exists():
            meta=read(ep)
            if meta['event_id']!=event_id or meta['input_sha256']!=inputsha or meta['config_sha256']!=file_sha(config):raise ValueError('event ID mismatch')
        else:
            last_observed=check_source(c,now())
            meta={'event_id':event_id,'version':VERSION,'mode':mode,'stage':stage,'restriction':restriction,'race_id':c['race_id'],'registered_at':now().isoformat(),'input_sha256':inputsha,'config_sha256':file_sha(config),'latest_source_observed_at':last_observed.isoformat()}
            # Atomic event registration.
            tmp=d/'.event.tmp'
            if tmp.exists():tmp.unlink()
            write(tmp,meta);tmp.rename(ep)
        if c.get('race_type')!='flat' or c.get('surface')!='dirt' or c.get('model_family')!=NAR:
            fact=d/'fact_only.json'
            if not fact.exists():
                write(fact,{'event_id':event_id,'status':'FACT_ONLY_UNSUPPORTED_MODEL','no_purchase':True,'input_sha256':inputsha,'paper_handoff':'separate existing fact-card renderer; no fabricated marks'})
            return {'event_dir':str(d),'status':'FACT_ONLY_UNSUPPORTED_MODEL'}
        base,f,l=freeze_base(source,c,d,meta)
        frozenhash=hashes(base)
        handoff_path=d/'editorial_handoff.json'
        if handoff_path.exists():
            hand=read(handoff_path)
            if hand['frozen_files']!=frozenhash:raise ValueError('frozen source changed')
            for name,r in hand['stages'].items():
                if r!=read(d/name/'stage_receipt.json'):raise ValueError('stage receipt changed')
                verify_manifest(d/name,r['files'])
        else:
            if now()>=stamp(c['post_time']):raise ValueError('postoff: new editorial handoff not allowed')
            def bind(t):
                r=BoundRuntime(t/'queue.sqlite')
                try:
                    due=read(base/'snapshot.json')['saved_at']
                    eid=r.enqueue(meta['stage'],base,due,mode='LIVE')
                    r.dispatch_due()
                    x=r.db.execute('SELECT status,receipt,error FROM events WHERE id=?',(eid,)).fetchone()
                    if not x or x['status']!='DONE':raise ValueError('runtime event failed: '+str(x['error'] if x else None))
                    rec=json.loads(x['receipt'])
                    if rec.get('computation',{}).get('forecast_execution_id')!=f['run_id']:raise ValueError('queue receipt not linked')
                    write(t/'runtime_receipt.json',rec)
                    return {'event_id':eid,'engine_count':rec['computation']['engine_count'],'forecast_execution_id':f['run_id'],'duplicate_local_reports':0}
                finally:r.close()
            def spec(t):
                jobs=specialist_jobs(base,t/'evidence')
                return {'independent_evidence_jobs':len(jobs),'roles':[j['role'] for j in jobs],'not_rankings':True}
            def discuss(t):
                m=meeting(base,t/'meeting');charts(t/'meeting',base/'card.json',t/'presentations')
                return {'materials':m['materials'],'turns':m['turns'],'extra_graphs':len(list((t/'presentations').glob('*.svg'))),'mode':'RULE_TEMPLATES_NOT_INDEPENDENT_AI_DIALOGUE'}
            r={name:optional(d,base,name,fn) for name,fn in [('runtime',bind),('specialists',spec),('discussion',discuss)]}
            if now()>=stamp(c['post_time']):raise ValueError('postoff before editorial handoff; frozen forecast preserved')
            if hashes(base)!=frozenhash or card_path.read_bytes()!=source:raise ValueError('source mutation')
            hand={'event_id':event_id,'version':VERSION,'mode':mode,'stage':meta['stage'],'race_id':c['race_id'],'frozen_files':frozenhash,'forecast_execution_id':f['run_id'],'classification':f['classification'],'virtual_points':l['points'],'virtual_yen':l['virtual_yen'],'no_purchase':True,'stages':r,'editorial_ready_at':now().isoformat(),'editorial_review':'PENDING_EDITOR_SELECTION_AND_CHECK','publication':'NOT_ISSUED','optional_failed':sum(v['status']!='COMPLETE' for v in r.values()),'editorial_handoff':'frozen/ + specialists/evidence/ + discussion/{meeting,presentations}/ when complete','limitations':['会議文型は実AI会議ではない','専門資料は予想順位ではない','映像、調教、校正未完。掲載内容は編集長が選別']}
            tmp=d/'.handoff.tmp'
            if tmp.exists():tmp.unlink()
            write(tmp,hand);tmp.rename(handoff_path)
        proof_error=None
        if render_paper:
            # render is a layout proof; not publication. Resume checks immutable receipt and files.
            proof=d/'paper_proof'
            if proof.exists():
                pm=read(proof/'proof_manifest.json')
                verify_manifest(proof,pm['files'])
                if pm['handoff_sha256']!=file_sha(handoff_path):raise ValueError('paper proof handoff changed')
            else:
                t=stage_tmp(d,'paper')
                try:
                    rec=render(base,config,t/'paper.pdf')
                    if rec['card_sha256']!=frozenhash['card.json'] or rec['forecast_sha256']!=frozenhash['forecast.json'] or rec['virtual_ledger_sha256']!=frozenhash['ledger.json']:
                        raise ValueError('paper not linked to immutable input/ledger')
                    write(t/'proof_manifest.json',{'event_id':event_id,'status':'LAYOUT_PROOF_NOT_ISSUED','handoff_sha256':file_sha(handoff_path),'files':hashes(t)})
                    finish_dir(t,proof)
                except Exception as exc:
                    proof_error=f'{type(exc).__name__}: {exc}'
                finally:
                    if t.exists():shutil.rmtree(t)
        # Same card/restriction/config across DRAW/PRE_DAY/RACE_DAY: one rule execution.
        # New, changed card bytes produce a separate immutable event.
        request_path=d/('request_'+stage+'.json')
        if not request_path.exists():
            tmp=d/('.request_'+stage+'.tmp')
            if tmp.exists():tmp.unlink()
            write(tmp,{'requested_stage':stage,'initial_stage':meta['stage'],'event_id':event_id,'observed_at':now().isoformat(),'status':'REUSED_IDENTICAL_INPUT' if stage!=meta['stage'] else 'ORIGINAL_EVENT','handoff_sha256':file_sha(handoff_path)})
            tmp.rename(request_path)
        return {'event_dir':str(d),'status':'EDITORIAL_HANDOFF_READY','handoff':hand,'requested_stage':stage,'reused_identical_input':stage!=meta['stage'],'paper_proof':bool((d/'paper_proof').exists()),'paper_proof_error':proof_error}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--card-dir',required=True,type=Path,help='directory of per-race folders containing card.json')
    p.add_argument('--out',required=True,type=Path);p.add_argument('--config',required=True,type=Path)
    p.add_argument('--mode',choices=['LIVE','DEVELOPMENT'],default='DEVELOPMENT')
    p.add_argument('--stage',choices=sorted(EVENTS),default='PRE_DAY');p.add_argument('--restriction',choices=['AUTO','HOLD','NO_BETS'],default='AUTO')
    p.add_argument('--render-proof',action='store_true')
    a=p.parse_args();rows=[]
    for d in sorted(a.card_dir.iterdir()):
        if not d.is_dir() or not (d/'card.json').is_file():continue
        try:
            r=run_event(d/'card.json',a.out,a.config,a.mode,a.stage,a.restriction,a.render_proof)
            h=r.get('handoff',{});row={'code':d.name,'status':r['status'],'event_dir':r['event_dir'],'classification':h.get('classification'),'virtual_points':h.get('virtual_points'),'optional_failed':h.get('optional_failed'),'paper_proof':r.get('paper_proof'),'paper_proof_error':r.get('paper_proof_error'),'requested_stage':r.get('requested_stage'),'reused_identical_input':r.get('reused_identical_input')}
        except Exception as e:row={'code':d.name,'status':'FAILED_SOURCE_OR_RENDER','error':f'{type(e).__name__}: {e}'}
        rows.append(row);print(json.dumps(row,ensure_ascii=False),flush=True)
    print(json.dumps({'version':VERSION,'mode':a.mode,'count':len(rows),'ready':sum(x['status']=='EDITORIAL_HANDOFF_READY' for x in rows),'failed':sum(x['status']=='FAILED_SOURCE_OR_RENDER' for x in rows),'not_published':True,'rows':rows},ensure_ascii=False))
if __name__=='__main__':main()
