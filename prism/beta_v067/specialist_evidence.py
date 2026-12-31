"""PRISM v067 independent evidence jobs, no ranking, prediction, wagers or weight changes.
Separates official pair aggregates from ID-verified history and unconfirmed name aliases.
Position observations are descriptive, not a pace prediction or visual inspection.
"""
import argparse,hashlib,json,math,re,unicodedata
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from persona_runtime import verified
def now():return datetime.now(timezone.utc).isoformat()
def digest(a):return hashlib.sha256(json.dumps(a,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def norm(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s or '')).casefold()
def match(current,old,current_id=None,old_id=None):
    if current_id and old_id:return 'ID_MATCH' if current_id==old_id else 'DIFFERENT_ID'
    a,b=norm(current),norm(old)
    if not a or not b:return 'UNKNOWN'
    if a==b:return 'EXACT_NAME_CANDIDATE_NOT_ID'
    if min(len(a),len(b))>=2 and (a.startswith(b) or b.startswith(a)):return 'ABBREVIATED_NAME_CANDIDATE_NOT_ID'
    return 'NO_NAME_MATCH_NOT_ID_CONCLUSION'
def pair_report(c):
    rows=[]
    for h in c['horses']:
        r=h.get('official_current_pair_record');cid=h.get('official_jockey_id');url=h.get('jockey_profile_url')
        # Link presence alone is not proof of identity; historic source matched only explicit official IDs.
        if not isinstance(cid,str) or not cid or not h.get('jockey_id_verified_source'):cid=None
        rec_available=isinstance(r,list) and len(r)==4 and all(type(x) is int and x>=0 for x in r)
        n=sum(r) if rec_available else None
        runs=[]
        for q in sorted(h.get('past_runs',[]),key=lambda x:x['date'],reverse=True):
            oid=q.get('official_jockey_id') if q.get('jockey_id_verified_source') else None
            runs.append({'date':q['date'],'venue':q['venue'],'jockey_as_observed':q.get('jockey'),'identity_status':match(h.get('jockey'),q.get('jockey'),cid,oid),'source':q.get('source')})
        rows.append({'number':h['number'],'name':h['name'],'current_jockey':h.get('jockey'),'current_identity_status':'OFFICIAL_ID_WITH_SOURCE' if cid else ('PROFILE_LINK_UNCONFIRMED_ID' if url else 'ID_UNCONFIRMED_NO_PROFILE_LINK'),'official_pair_record':r if rec_available else None,'pair_status':'OFFICIAL_AGGREGATE_ZERO_STARTS_NOT_ZERO_RATE' if n==0 else ('OFFICIAL_AGGREGATE_OBSERVED' if n is not None else 'UNKNOWN_AGGREGATE'),'pair_starts':n,'pair_top3_count':sum(r[:3]) if rec_available else None,'pair_top3_rate':sum(r[:3])/n if n else None,'history':runs,'id_match_count':sum(x['identity_status']=='ID_MATCH' for x in runs),'name_candidates':sum(x['identity_status'] in ('EXACT_NAME_CANDIDATE_NOT_ID','ABBREVIATED_NAME_CANDIDATE_NOT_ID') for x in runs),'pair_rate_is_not_causal_jockey_effect':True})
    return rows
def position_report(c):
    rows=[]
    for h in c['horses']:
        samples=[]
        for q in sorted(h.get('past_runs',[]),key=lambda x:x['date'],reverse=True):
            n=q.get('field_size');pos=q.get('positions')
            if not n or not pos:continue
            if q.get('surface')!=c.get('surface'):continue
            same=q.get('venue')==c.get('venue') and q.get('distance')==c.get('distance')
            samples.append({'date':q['date'],'venue':q['venue'],'distance':q['distance'],'race':q['race'],'field_size':n,'observed_positions':pos,'first_observed':pos[0],'last_observed':pos[-1],'finish':q.get('finish'),'first_quarter_observed':pos[0]<=math.ceil(n/4),'same_venue_distance':same,'source':q['source']})
        same=[q for q in samples if q['same_venue_distance']]
        rows.append({'number':h['number'],'name':h['name'],'observed_count':len(samples),'same_condition_count':len(same),'first_quarter_observed_count':sum(x['first_quarter_observed'] for x in samples),'same_condition_first_quarter_count':sum(x['first_quarter_observed'] for x in same),'samples':samples,'status':'OBSERVED_POSITION_DATA' if samples else 'NO_POSITION_DATA','limitations':'first recorded point may differ by course; no claim of start speed, pace, lane, viewed video or forecast'})
    return rows
def run(p,out):
    v=verified(p);c=v['card'];before=digest(c);out.mkdir(parents=True,exist_ok=True)
    jobs=[]
    for role,fun in [('桐生駿',pair_report),('戸倉迅',position_report)]:
        target=out/(('jockey' if role=='桐生駿' else 'position')+'.json')
        if target.exists():
            z=json.loads(target.read_text())
            if z['input_hash']!=before:raise ValueError('source changed; separate output required')
        else:
            started=now();rows=fun(c)
            z={'role':role,'run_id':uuid4().hex,'input_hash':before,'archive_sha':v['archive_sha'],'started_at':started,'completed_at':now(),'status':'EXECUTED_DESCRIPTIVE_EVIDENCE_NOT_FORECAST','rows':rows,'video_viewed':False,'tickets':[],'no_purchase':True}
            tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps(z,ensure_ascii=False,indent=2,allow_nan=False));tmp.rename(target)
        jobs.append(z)
    assert digest(c)==before
    return jobs
def main():
    a=argparse.ArgumentParser();a.add_argument('--final-issue-dir',required=True,type=Path);a.add_argument('--sidecar',required=True,type=Path);o=a.parse_args()
    if o.sidecar.resolve()==o.final_issue_dir.resolve() or o.final_issue_dir.resolve() in o.sidecar.resolve().parents:raise ValueError('separate output')
    acc={'races':0,'heads':0,'jobs':0,'official_pair_aggregate':0,'official_pair_zero':0,'pair_unknown':0,'current_id_confirmed':0,'position_covered':0,'position_samples':0,'name_candidates':0,'abbreviations':0}
    for d in sorted(o.final_issue_dir.iterdir()):
        if not d.is_dir():continue
        j,p=run(d,o.sidecar/d.name);acc['races']+=1;acc['heads']+=len(j['rows']);acc['jobs']+=2
        for r in j['rows']:
            acc['official_pair_aggregate']+=r['pair_starts'] is not None;acc['official_pair_zero']+=r['pair_starts']==0;acc['pair_unknown']+=r['pair_starts'] is None
            acc['current_id_confirmed']+=r['current_identity_status']=='OFFICIAL_ID_WITH_SOURCE'
            acc['name_candidates']+=r['name_candidates'];acc['abbreviations']+=sum(x['identity_status']=='ABBREVIATED_NAME_CANDIDATE_NOT_ID' for x in r['history'])
        for r in p['rows']:acc['position_covered']+=r['observed_count']>0;acc['position_samples']+=r['observed_count']
    (o.sidecar/'summary.json').write_text(json.dumps(acc,ensure_ascii=False,indent=2));print(json.dumps(acc,ensure_ascii=False))
if __name__=='__main__':main()
