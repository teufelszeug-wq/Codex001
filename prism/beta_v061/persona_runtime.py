"""PRISM 0.6.5: persistent event dispatch for saved verified evidence, no external API.
Actual local rule execution only. No acquisition, publication, purchase or model retraining.
"""
import argparse, copy, hashlib, json, sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from live_pipeline import local_reports, digest
from team_runtime import TEAMS, load_roster
VERSION='0.6.5'
STAGES=('REGISTRATION','ENTRIES','DRAW','PRE_DAY','RACE_DAY','RESULT')
ROLES={'ability':'堂前岳','course':'宮坂直矩','rio':'りお','agari':'高梨慧','condition':'佐伯恒一','nvalue':'御影透','arcana':'月詠紫苑'}
def now(): return datetime.now(timezone.utc).isoformat()
def dt(x):
    v=datetime.fromisoformat(x)
    if v.tzinfo is None: raise ValueError('naive timestamp')
    return v
def utc(x):return dt(x).astimezone(timezone.utc).isoformat()
def encode(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False)
def decode(x):return json.loads(x)
def sha(b):return hashlib.sha256(b).hexdigest()
def verified(path):
    p=Path(path); s=decode((p/'snapshot.json').read_bytes()); cb=(p/'card.json').read_bytes(); fb=(p/'forecast.json').read_bytes()
    if sha(cb)!=s['card_sha256'] or sha(fb)!=s['forecast_sha256']:raise ValueError('archive SHA mismatch')
    full=decode(cb); f=decode(fb); c=full
    if 'active_card_sha256' in s:
        a=(p/'active_card.json').read_bytes()
        if sha(a)!=s['active_card_sha256']:raise ValueError('active card SHA mismatch')
        c=decode(a)
    post,saved,created=dt(c['post_time']),dt(s['saved_at']),dt(f['created_at'])
    if not created<=saved<post or f['race_id']!=c['race_id'] or full['race_id']!=c['race_id']:raise ValueError('archive not preoff or identity mismatch')
    if s.get('execution',f['run_id'])!=f['run_id'] or dt(s.get('post',c['post_time']))!=post:raise ValueError('snapshot metadata mismatch')
    if digest(c)!=f['common_card_hash'] and (digest(full)!=f['common_card_hash'] or not c.get('official_cancelled_numbers')):raise ValueError('archive card mismatch')
    if not c.get('result_fields_excluded') or not c.get('sources'):raise ValueError('unverified input')
    if any(dt(x['observed_at'])>saved for x in c['sources'] if x.get('observed_at')):raise ValueError('source after archive save')
    race_day=c['post_time'][:10]; ns={h['number'] for h in c['horses']}
    if len(ns)!=len(c['horses']) or len(ns)!=c['expected_count'] or ns.intersection(c.get('official_cancelled_numbers',[])):raise ValueError('active field mismatch')
    for h in c['horses']:
        if any(q['date']>=race_day for q in h['past_runs']):raise ValueError('future history')
    context=copy.deepcopy(f.get('annual_context'))
    for e in (context or {}).get('entries',[]):
        for k in ('history','complete_sectional_evidence'):
            if any(q.get('date','9999')>=race_day for q in e.get(k,[])):raise ValueError('future context')
    if context:context['entries']=[e for e in context['entries'] if e['number'] in ns]
    return dict(card=c,archive=f,snapshot=s,context=context,archive_sha=sha(fb),card_sha=sha(encode(c).encode()))
class Runtime:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=30,isolation_level=None);self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE IF NOT EXISTS inputs(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,race_id TEXT NOT NULL,stage TEXT NOT NULL,due_at TEXT NOT NULL,input_key TEXT NOT NULL,temporary TEXT NOT NULL,mode TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,completed_at TEXT,receipt TEXT,error TEXT,attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS computations(cache_key TEXT PRIMARY KEY,receipt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY,race_id TEXT NOT NULL,event_id TEXT NOT NULL,person_id TEXT NOT NULL,body TEXT NOT NULL);""")
    def close(self):self.db.close()
    def _put(self,eid,race,stage,due,ik,src,tmp,mode):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT OR IGNORE INTO inputs VALUES (?,?)',(ik,encode(src)))
            self.db.execute('INSERT OR IGNORE INTO events(id,race_id,stage,due_at,input_key,temporary,mode,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(eid,race,stage,utc(due),ik,encode(tmp),mode,'QUEUED',now()))
            self.db.execute('COMMIT')
        except BaseException:self.db.execute('ROLLBACK');raise
        return eid
    def enqueue(self,stage,path,due_at,temporary=None,mode='REPLAY'):
        if stage not in STAGES[:-1] or mode not in ('REPLAY','LIVE'):raise ValueError('invalid stage/mode')
        src=verified(path);roster,rhash=load_roster();tmp=temporary or {}
        if any(t not in TEAMS or not isinstance(ms,list) or any(m not in roster or m in ('篠宮律','りお') for m in ms) for t,ms in tmp.items()):raise ValueError('bad team membership')
        tmp={t:sorted(set(ms)) for t,ms in tmp.items()};due=dt(due_at);post=dt(src['card']['post_time']);saved=dt(src['snapshot']['saved_at'])
        if not saved<=due<post:raise ValueError('due must be between evidence save and post')
        if mode=='LIVE' and dt(now())>=post:raise ValueError('cannot enqueue live postoff')
        if stage in ('DRAW','PRE_DAY','RACE_DAY') and src['card'].get('stage')!='NUMBERED_CONFIRMED':raise ValueError('numbered confirmed data needed')
        ik=digest([src['card_sha'],src['archive_sha'],rhash]);eid=digest([VERSION,src['card']['race_id'],stage,utc(due_at),ik,tmp,mode])
        return self._put(eid,src['card']['race_id'],stage,due_at,ik,src,tmp,mode)
    def _compute(self,src,tmp):
        c=src['card'];roster,rhash=load_roster();before=digest(c);start=now();x=local_reports(copy.deepcopy(c),copy.deepcopy(src['context']))
        if digest(c)!=before or set(x['readers'])!=set(ROLES):raise ValueError('engine/input mismatch')
        field={(h['number'],h['name']) for h in c['horses']};ids=set();facts={};teams={}
        for t,(rep,members,role) in TEAMS.items():
            ms=list(dict.fromkeys([rep,*members,*tmp.get(t,[])]));teams[t]={'representative':rep,'members':ms,'temporary_members':[m for m in ms if m not in [rep,*members]],'engine_role':role}
        for k,r in x['readers'].items():
            if {(q['number'],q['name']) for q in r['rows']}!=field or len(r['rows'])!=len(field) or r['run_id'] in ids:raise ValueError('invalid reader evidence')
            ids.add(r['run_id']);facts[ROLES[k]]={'engine_role':k,'engine_run_id':r['run_id'],'engine_status':r['status'],'rows':r['rows'],'ranking':r['ranking']}
            if k=='arcana':facts[ROLES[k]]['symbolic']=r.get('symbolic')
        jobs=[]
        for name,rec in roster.items():
            f=facts.get(name);job={'job_id':uuid4().hex,'person_id':rec['person_id'],'person':name,'legacy_record':rec['legacy_record'],'teams':[k for k,t in teams.items() if name in t['members']],'input_hash':before,'started_at':start,'completed_at':now()}
            if f:
                job.update(status='EXECUTED_LOCAL_RULE',report=f)
                if f['ranking']:
                    top=f['ranking'][0];job['article_proposal']={'subject':top['name'],'horse_no':top['number'],'basis':top.get('reason'),'evidence':top.get('evidence',[]),'status':'INTERNAL_EVIDENCE_PROPOSAL_NOT_PRINT_ARTICLE'}
            elif name=='篠宮律':
                ranks=x['editor_rankings'];oldhold='HOLD' in src['archive']['classification'] or src['archive'].get('editor_rankings_not_final',False)
                valid=not oldhold and bool(x['editor_sources']) and len(ranks)==len(field) and all(q['score'] is not None for q in ranks)
                job.update(status='EXECUTED_AGGREGATION_ONLY',report={'ranking':ranks if valid else [],'sources':x['editor_sources'],'publication_status':'DRAFT_LIMITED_EVIDENCE' if valid else 'HOLD_DISPLAY_CARD_ONLY','independent_editor_review':'NOT_IMPLEMENTED','official_publish':False})
            elif name=='桐生駿' and x.get('jockey_pair_evidence'):
                job.update(status='SHARED_EVIDENCE_ONLY',report={'jockey_pair_evidence':x['jockey_pair_evidence']})
            else:job.update(status='NOT_IMPLEMENTED',reason='NO_FRAME_EVIDENCE' if name=='三崎レイ' else 'INDEPENDENT_ENGINE_NOT_IMPLEMENTED')
            jobs.append(job)
        return {'version':VERSION,'run_id':uuid4().hex,'started_at':start,'completed_at':now(),'race_id':c['race_id'],'post_time':c['post_time'],'archive_saved_at':src['snapshot']['saved_at'],'card_hash':before,'card_sha':src['card_sha'],'archive_forecast_sha':src['archive_sha'],'roster_sha':rhash,'roster_count':len(roster),'teams':teams,'jobs':jobs,'entertainment':{**facts['月詠紫苑'],'person':'月詠紫苑','excluded_from_editor':True},'engine_count':len(ids),'network_requests':0,'actual_bets':0,'auto_weights_changed':False}
    def dispatch_due(self):
        results=[]
        while True:
            e=None;self.db.execute('BEGIN IMMEDIATE')
            try:
                e=self.db.execute("SELECT * FROM events WHERE status='QUEUED' AND due_at<=? ORDER BY due_at,CASE stage WHEN 'REGISTRATION' THEN 1 WHEN 'ENTRIES' THEN 2 WHEN 'DRAW' THEN 3 WHEN 'PRE_DAY' THEN 4 WHEN 'RACE_DAY' THEN 5 ELSE 6 END,id LIMIT 1",(utc(now()),)).fetchone()
                if not e:self.db.execute('COMMIT');break
                self.db.execute('UPDATE events SET attempts=attempts+1 WHERE id=?',(e['id'],));src=decode(self.db.execute('SELECT payload FROM inputs WHERE key=?',(e['input_key'],)).fetchone()[0]);tmp=decode(e['temporary'])
                missed=lambda:{'event_id':e['id'],'stage':e['stage'],'status':'MISSED_POST_TIME','no_execution':True,'at':now()}
                if e['mode']=='LIVE' and dt(now())>=dt(src['card']['post_time']):receipt=missed()
                elif e['stage']=='RESULT':receipt=self._feedback(e,src)
                else:
                    ck=digest([VERSION,e['input_key'],tmp]);hit=self.db.execute('SELECT receipt FROM computations WHERE cache_key=?',(ck,)).fetchone();comp=decode(hit[0]) if hit else self._compute(src,tmp)
                    if e['mode']=='LIVE' and dt(now())>=dt(src['card']['post_time']):receipt=missed()
                    else:
                        if not hit:self.db.execute('INSERT INTO computations VALUES (?,?)',(ck,encode(comp)))
                        receipt={'event_id':e['id'],'stage':e['stage'],'status':'REUSED_INPUT_IDENTICAL' if hit else 'EXECUTED','mode':'ARCHIVE_REPLAY_NOT_PREOFF' if e['mode']=='REPLAY' else 'LIVE_DEVELOPMENT_ONLY','due_at':e['due_at'],'executed_at':now(),'computation':comp,'network_requests':0,'no_purchase':True,'official_publish':False}
                self.db.execute('UPDATE events SET status=?,completed_at=?,receipt=?,error=NULL WHERE id=?',('DONE',now(),encode(receipt),e['id']));self.db.execute('COMMIT');results.append(receipt)
            except Exception as exc:
                self.db.execute('ROLLBACK')
                if not e:raise
                self.db.execute("UPDATE events SET status='FAILED',attempts=attempts+1,error=? WHERE id=? AND status='QUEUED'",(str(exc),e['id']));results.append({'event_id':e['id'],'status':'FAILED','error':str(exc)})
        return results
    def retry(self,eid):return self.db.execute("UPDATE events SET status='QUEUED' WHERE id=? AND status='FAILED'",(eid,)).rowcount==1
    def enqueue_result(self,event_id,result_path,due_at):
        e=self.db.execute("SELECT * FROM events WHERE id=? AND status='DONE' AND stage!='RESULT'",(event_id,)).fetchone()
        if not e or not e['receipt']:raise ValueError('forecast event not completed')
        comp=decode(e['receipt']).get('computation')
        if not comp:raise ValueError('forecast did not execute')
        data=decode(Path(result_path).read_bytes());source=data.get('source','');observed=dt(data['observed_at']);post=dt(comp['post_time']);due=dt(due_at)
        if data['race_id']!=comp['race_id'] or not post<observed<=due or not isinstance(source,str) or not source.startswith('https://'):raise ValueError('result source/time/race mismatch')
        official=Path(result_path).parent/data['source_artifact']
        if official.resolve().parent!=Path(result_path).resolve().parent or sha(official.read_bytes())!=data['source_sha256']:raise ValueError('result artifact SHA mismatch')
        field={r['number'] for j in comp['jobs'] if j['person']=='堂前岳' for r in j['report']['rows']};finish=data['finishes'];nums=[x['number'] for x in finish]
        if set(nums)!=field or len(nums)!=len(field) or any(x['finish'] is not None and (not isinstance(x['finish'],int) or not 1<=x['finish']<=len(field)) for x in finish) or not any(x['finish']==1 for x in finish):raise ValueError('result field mismatch')
        src={'event_id':event_id,'result':data};ik=digest(src);eid=digest([VERSION,'RESULT',ik])
        return self._put(eid,comp['race_id'],'RESULT',due_at,ik,src,{},'REPLAY')
    def _feedback(self,e,src):
        p=decode(self.db.execute('SELECT receipt FROM events WHERE id=?',(src['event_id'],)).fetchone()[0]);c=p['computation'];d=src['result'];fin={x['number']:x['finish'] for x in d['finishes']};out=[]
        for j in c['jobs']:
            ranks=(j.get('report') or {}).get('ranking',[])
            if not ranks:continue
            top=ranks[0];f=fin[top['number']];ident=digest([c['run_id'],j['person_id'],d['source_sha256']]);body={'feedback_id':ident,'person_id':j['person_id'],'person':j['person'],'forecast_event_id':src['event_id'],'forecast_engine_run':(j.get('report') or {}).get('engine_run_id'),'top_horse_no':top['number'],'finish':f,'winner_hit':f==1,'top3_hit':f is not None and f<=3,'classification':'REFERENCE_ONLY_NOT_CALIBRATION','source':d['source'],'source_sha256':d['source_sha256'],'observed_at':d['observed_at'],'recorded_at':now(),'weight_change':None}
            self.db.execute('INSERT OR IGNORE INTO feedback VALUES(?,?,?,?,?)',(ident,c['race_id'],src['event_id'],j['person_id'],encode(body)));out.append(body)
        return {'event_id':e['id'],'stage':'RESULT','status':'FEEDBACK_OBSERVATIONS_RECORDED','feedback':out,'calibration':'NOT_PERFORMED','actual_bets':0}
    def status(self):
        return {'events':[dict(x) for x in self.db.execute('SELECT id,race_id,stage,due_at,mode,status,attempts,error FROM events ORDER BY due_at,id')],'computations':self.db.execute('SELECT count(*) FROM computations').fetchone()[0],'feedback':[decode(x[0]) for x in self.db.execute('SELECT body FROM feedback ORDER BY id')]}
def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('enqueue');a.add_argument('--stage',required=True,choices=STAGES[:-1]);a.add_argument('--snapshot-dir',required=True);a.add_argument('--due-at',required=True);a.add_argument('--temporary',default='{}');a.add_argument('--mode',choices=['LIVE','REPLAY'],default='REPLAY')
    a=sub.add_parser('result');a.add_argument('--event-id',required=True);a.add_argument('--result-json',required=True);a.add_argument('--due-at',required=True)
    a=sub.add_parser('retry');a.add_argument('--event-id',required=True);sub.add_parser('dispatch');sub.add_parser('status');o=p.parse_args();r=Runtime(o.db)
    try:
        if o.command=='enqueue':x=r.enqueue(o.stage,o.snapshot_dir,o.due_at,decode(o.temporary),o.mode)
        elif o.command=='result':x=r.enqueue_result(o.event_id,o.result_json,o.due_at)
        elif o.command=='retry':x=r.retry(o.event_id)
        elif o.command=='dispatch':x=r.dispatch_due()
        else:x=r.status()
        print(encode(x))
    finally:r.close()
if __name__=='__main__':main()
