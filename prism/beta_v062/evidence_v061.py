"""Optional common evidence layer. Reader-only data, time-strict and scope-labelled.
No scoring coefficients are changed by these research features.
"""
from __future__ import annotations
import csv,io,json,re,zipfile,sqlite3,hashlib,unicodedata,copy
from pathlib import Path
from datetime import datetime,timezone,date
from collections import defaultdict
from urllib.parse import urlparse,parse_qs
from statistics import mean
from shared_store import SharedStore,sha,time
from prism_beta.core import digest
from live_pipeline import local_reports, norm
def canonical(x):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(x or '')))
def venue(x):return canonical(x).removeprefix('J').removesuffix('ナ')
def jname(x):return canonical(x).split('(')[0].lstrip('☆△▲★◇')
def rider_key(h):
    m=re.fullmatch(r'(.*?)\((.*?)\)',canonical(h.get('jockey')))
    if m:return (jname(m[1]),m[2])
    a=h.get('jockey_affiliation') or h.get('jockey所属')
    return (jname(h.get('jockey')),canonical(a)) if a else None
def horse_key(h):
    p=h.get('pedigree') or {}
    v=tuple(canonical(x) for x in [h.get('name'),h.get('birth_date'),p.get('sire'),p.get('dam'),p.get('damsire')])
    return v if all(v) else None
def pair_rate(rows):
    n=len(rows)
    return dict(observed_starts=n,wins=sum(x==1 for x in rows),top2=sum(1<=x<=2 for x in rows),top3=sum(1<=x<=3 for x in rows),win_pct=round(100*sum(x==1 for x in rows)/n,1) if n else None,top2_pct=round(100*sum(1<=x<=2 for x in rows)/n,1) if n else None,top3_pct=round(100*sum(1<=x<=3 for x in rows)/n,1) if n else None)
def local_rider_index(files,cutoff):
    """Only public monthly sources already saved; no network or future dates."""
    cutoff=cutoff.replace('-',''); allrows={};sources=[]
    for path in sorted(map(Path,files)):
        raw=path.read_bytes();source_sha=sha(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            def get(suffix):
                f=[n for n in z.namelist() if n.endswith(suffix)]
                if len(f)!=1:raise ValueError('monthly archive schema')
                return csv.DictReader(io.StringIO(z.read(f[0]).decode('utf-8-sig')))
            races={(r['競馬場'],r['競走年月日'],r['レース番号']):r for r in get('_racelist.csv')}
            count=0
            for r in get('_horselist.csv'):
                d=r['競走年月日']
                if d>=cutoff or not r['着順'].isdigit() or int(r['着順'])<=0:continue
                k=(r['競馬場'],d,r['レース番号']);rr=races.get(k)
                if not rr:raise ValueError('missing race row')
                if rr['芝ダート区分'] not in ('ダート','ダ','芝'):continue
                hk=tuple(canonical(r[k]) for k in ['馬名','生年月日','父馬名','母馬名','母父馬名'])
                jk=jname(r['騎手名']),canonical(r['騎手所属'])
                if not all(hk) or not all(jk):continue
                row=dict(day=d,venue=venue(r['競馬場']),number=r['馬番'],horse=hk,jockey=jk,grade=rr['競走種類名称'],surface='turf' if rr['芝ダート区分']=='芝' else 'dirt',distance=int(rr['距離']),going=rr['馬場'],sex=r['性'],age=r['齢'],finish=int(r['着順']),popularity=int(r['人気']) if r['人気'].isdigit() else None,source_sha=source_sha)
                key=k+(r['馬番'],)
                if key in allrows and allrows[key]!=row:raise ValueError('conflicting monthly row')
                allrows[key]=row;count+=1
            sources.append(dict(file_name=path.name,sha256=source_sha,eligible_rows=count))
    return list(allrows.values()),sources
def rider_features(card,monthly,source_list,study_db=None):
    byj=defaultdict(list);byh=defaultdict(list)
    for row in monthly:byj[tuple(row['jockey'])].append(row);byh[tuple(row['horse'])].append(row)
    cut=card['post_time'][:10];out=[];db=None
    if study_db:
        db=sqlite3.connect(Path(study_db).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
        db.row_factory=sqlite3.Row
    try:
        for h in card['horses']:
            key=rider_key(h);hk=horse_key(h);recent=sorted([p for p in h.get('past_runs',[]) if p.get('date','')<cut],key=lambda p:p['date'],reverse=True)
            current_name=jname(h['jockey']);nmatch=sum(jname(p.get('jockey'))==current_name for p in recent)
            streak=0
            for p in recent:
                if jname(p.get('jockey'))!=current_name:break
                streak+=1
            pair=h.get('official_current_pair_record') or h.get('pair_record')
            official=pair_rate([1]*pair[0]+[2]*pair[1]+[3]*pair[2]+[4]*pair[3]) if isinstance(pair,list) and len(pair)==4 and all(type(x)==int and x>=0 for x in pair) else None
            jr=byj.get(key,[]);hr=byh.get(hk,[])
            age=str(h.get('age',''));sex=canonical(h.get('sex'));sx={'セ':'セン'}.get(sex,sex)
            scopes={'all':jr,'venue':[x for x in jr if x['venue']==venue(card['venue'])],'distance':[x for x in jr if x['distance']==card['distance'] and x['surface']==card['surface']],'venue_distance':[x for x in jr if x['venue']==venue(card['venue']) and x['distance']==card['distance'] and x['surface']==card['surface']],'sex_age':[x for x in jr if x['sex']==sx and x['age']==age]}
            # Identified grade only: not guess a grade/class from an arbitrary race title.
            if card.get('grade_class'):scopes['grade']=[x for x in jr if x['grade']==card['grade_class']]
            hp=[x for x in hr if tuple(x['jockey'])==key]
            alias=[]
            if db and hk:
                for r in db.execute('SELECT * FROM horses WHERE name=?',(h['name'],)):
                    if tuple(canonical(r[k]) for k in ['name','dob','sire','dam','damsire'])==hk:
                        alias.append(dict(horse_key=r['horse_key'],identity_status=r['identity_status']))
            # Separate historical study for JRA official same-name ID; never map NAR short name to JRA ID.
            jra_ref=None
            if db and card.get('provider')=='JRA':
                # Match explicit official JRA ID only, not a shortened display name.
                ident=h.get('jockey_id')
                if ident:
                    rows=db.execute('SELECT finish FROM rides WHERE provider=? AND jockey_id=? AND day<? AND venue=? AND surface=? AND distance=? AND finish IS NOT NULL',('JRA',str(ident),cut,card['venue'],card['surface'],card['distance'])).fetchall()
                    jra_ref=pair_rate([a[0] for a in rows])
            out.append(dict(number=h['number'],name=h['name'],jockey=h['jockey'],official_profile=h.get('jockey_profile_url'),official_pair=official,last5_count=len(recent),last5_candidate_name_matches=nmatch,last5_candidate_streak=streak,latest_jockey=recent[0].get('jockey') if recent else None,change_candidate=(jname(recent[0].get('jockey'))!=current_name) if recent and recent[0].get('jockey') else None,local_rider_key=list(key) if key else None,condition_observations={k:pair_rate([x['finish'] for x in y]) for k,y in scopes.items()},pair_observed_monthly=pair_rate([x['finish'] for x in hp]),horse_observed_monthly_starts=len(hr),observed_monthly_share_pct=round(100*len(hp)/len(hr),1) if hr else None,matched_study_horse_aliases=alias,jra_official_id_condition_reference=jra_ref,identity_scope='NAR display name+affiliation research match, no historical rider ID guarantee',coverage='Partial cached months, not entire career; no main jockey certification or rating adjustment'))
    finally:
        if db:db.close()
    return dict(rows=out,source_files=source_list,coverage_cutoff=cut,rows_in_index=len(monthly),weighted_in_main=False)
def sectional_evidence(card,src,context,annual_db=None,rider_db=None):
    if src['race_id']!=card['race_id'] or time(src['observed_at'])>=time(card['post_time']):raise ValueError('source not preoff or wrong race')
    cut=card['post_time'][:10];new=copy.deepcopy(context);lookup={a['number']:a for a in new['entries']}
    for s in src['sectionals']:
        if s['date']>=cut or len(s['rows'])!=s['field_size'] or len({x[0] for x in s['rows']})!=len(s['rows']):raise ValueError('invalid field/date')
        if any((x[2] is None)!=(x[3] is None) or (x[3] is not None and not 20<=x[3]<=90) for x in s['rows']):raise ValueError('invalid finish/sectional')
        valid=[x for x in s['rows'] if x[3] is not None]
        if len(valid)<2:continue
        for h in card['horses']:
            for q in h['past_runs']:
                if (q['date'],venue(q['venue']),q['distance'],q['surface'],q['field_size'])!=(s['date'],s['venue'],s['distance'],s['surface'],s['field_size']):continue
                a=[x for x in valid if (x[0],x[1],x[2],x[3])==(q['horse_number'],h['name'],q['finish'],q['agari'])]
                if len(a)!=1:raise ValueError('transcribed target mismatch')
                v=a[0][3];ev={'date':q['date'],'venue':q['venue'],'race':q['race'],'agari':v,'field_size':s['field_size'],'observed_rivals':len(valid),'nonfinish_excluded':len(s['rows'])-len(valid),'percentile':sum(x[3]>v for x in valid)/(len(valid)-1),'source':s['source'],'supplemental_sources':s.get('supplemental_sources',[]),'source_sha':digest(s),'comparison_scope':'OFFICIAL_FINISHERS_ALL' if len(valid)<len(s['rows']) else 'OFFICIAL_COMPLETE_FIELD','source_method':'MANUAL_PUBLIC_FACT_TRANSCRIPTION'}
                dest=lookup[h['number']].setdefault('complete_sectional_evidence',[])
                if not any(x['date']==ev['date'] and venue(x['venue'])==venue(ev['venue']) for x in dest):dest.append(ev)
    # Match JRA horse by all five identity fields in the separately archived research DB.
    if annual_db and rider_db:
        db=sqlite3.connect(Path(annual_db).resolve().as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
        rd=sqlite3.connect(Path(rider_db).resolve().as_uri()+'?mode=ro&immutable=1',uri=True);rd.row_factory=sqlite3.Row
        try:
            for h in card['horses']:
                hk=horse_key(h);dest=lookup[h['number']].setdefault('complete_sectional_evidence',[])
                if not hk:continue
                aliases=[r['horse_key'] for r in rd.execute('SELECT * FROM horses WHERE name=?',(h['name'],)) if r['horse_key'].startswith('JRA:') and tuple(canonical(r[k]) for k in ['name','dob','sire','dam','damsire'])==hk]
                if len(aliases)!=1:continue
                for q in h['past_runs']:
                    if q['provider']!='JRA' or q['surface']!='dirt' or q['date']>=cut or q.get('agari') is None:continue
                    matches=db.execute('SELECT r.race_id,v.agari,v.source_sha FROM jra_reconstruction_result v JOIN jra_reconstruction_race r ON v.race_id=r.race_id WHERE v.horse_id=? AND substr(r.post_time,1,10)=? AND r.venue=? AND r.distance=? AND r.surface=? AND v.actual_finish=? AND v.time=? AND v.agari=?',(aliases[0],q['date'],venue(q['venue']),q['distance'],q['surface'],q['finish'],q['time'],q['agari'])).fetchall()
                    if len(matches)!=1:continue
                    m=matches[0];rs=db.execute('SELECT actual_finish,agari,status,source_sha FROM jra_reconstruction_result WHERE race_id=?',(m['race_id'],)).fetchall()
                    if len(rs)!=q['field_size'] or len({r['source_sha'] for r in rs})!=1:continue
                    vals=[r['agari'] for r in rs if r['actual_finish'] is not None and r['agari'] is not None]
                    if len(vals)<2 or any(r['actual_finish'] is not None and r['agari'] is None for r in rs):continue
                    ev={'date':q['date'],'venue':q['venue'],'race':q['race'],'agari':q['agari'],'field_size':len(rs),'observed_rivals':len(vals),'nonfinish_excluded':len(rs)-len(vals),'percentile':sum(x>q['agari'] for x in vals)/(len(vals)-1),'source_race_id':m['race_id'],'source_sha':m['source_sha'],'comparison_scope':'OFFICIAL_FINISHERS_ALL' if len(vals)<len(rs) else 'OFFICIAL_COMPLETE_FIELD','source_method':'READ_ONLY_YEARLY_JRA_EXACT_HORSE_ID'}
                    if not any(x['date']==ev['date'] and venue(x['venue'])==venue(ev['venue']) for x in dest):dest.append(ev)
        finally:db.close();rd.close()
    return new
def workout_video(card,src):
    cut=card['post_time'][:10];entries=[];by={h['number']:h for h in card['horses']}
    m={}
    for w in src['workouts']:
        if w['number'] not in by or by[w['number']]['name']!=w['name'] or w['date']>=cut:raise ValueError('workout identity/time')
        if w['number'] in m:raise ValueError('duplicate workout')
        s=w['splits'];keys=sorted(s,key=lambda x:int(x[:-1]))
        if not all(re.fullmatch('[1-6]F',k) and 8<=s[k]<=100 for k in keys) or any(s[a]>=s[b] for a,b in zip(keys,keys[1:])):raise ValueError('workout clock')
        m[w['number']]=dict(w,source=src['workout_source'],publisher=src['workout_publisher'],scope='PUBLISHED_CLOCK_ONLY; third-party qualitative grade separate')
    for v in src['video_refs']:
        if v['status']!='LINK_ONLY' or not v['url'].startswith('https://') or v['published_day']>=cut:raise ValueError('video not published before target')
    for h in card['horses']:
        entries.append({'number':h['number'],'name':h['name'],'workout':m.get(h['number']),'video_links':[dict(url=v['url'],chapter_seconds=t,source=v['source'],status='LINK_ONLY') for v in src['video_refs'] for t,name in v.get('chapters',[]) if name==h['name']],'observed_motion':None})
    # Same reported course, date, going, split only; unknown load => no rank or adjustment.
    groups=defaultdict(list)
    for n,w in m.items():
        if w.get('going'):
            for split,val in w['splits'].items():groups[(w['date'],w['course'],w['going'],split)].append((n,val))
    return {'entries':entries,'published_clock_comparisons':[dict(date=k[0],course=k[1],going=k[2],split=k[3],values=v,scope='OBSERVED_TIMES_ONLY; effort unknown') for k,v in groups.items() if len(v)>1],'video_refs':src['video_refs'],'video_analysis_status':'NOT_VIEWED_LINK_ONLY','weighted_in_main':False}
def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--card',required=True);p.add_argument('--original-forecast',required=True);p.add_argument('--source',required=True);p.add_argument('--annual-db');p.add_argument('--rider-db');p.add_argument('--nar-month',nargs='*',default=[]);p.add_argument('--incident',nargs='*',default=[]);p.add_argument('--store',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    card=json.loads(Path(a.card).read_text());orig=json.loads(Path(a.original_forecast).read_text());src=json.loads(Path(a.source).read_text());before=digest(card)
    if orig['common_card_hash']!=before or orig['race_id']!=card['race_id']:raise ValueError('forecast/card mismatch')
    # Preserve archive and research re-run as separate revision, do not change live main ranking.
    ctx=orig['annual_context'];assert ctx['strict_prior_date']==card['post_time'][:10]
    def filehash(p):
        if p:
            with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
    inputs={'card':before,'source':digest(src),'annual_db':filehash(a.annual_db),'rider_db':filehash(a.rider_db),'monthly':[filehash(x) for x in a.nar_month],'original_forecast':digest(orig),'incident_sources':[filehash(x) for x in a.incident]}
    st=SharedStore(a.store);rev=digest(inputs);now=datetime.now(timezone.utc).isoformat()
    def collect():
        sectionals=sectional_evidence(card,src,ctx,a.annual_db,a.rider_db)
        monthly,sources=local_rider_index(a.nar_month,card['post_time'][:10])
        riders=rider_features(card,monthly,sources,a.rider_db)
        from incident_store import ingest_incidents,for_forecast
        records=[json.loads(Path(x).read_text()) for x in a.incident]
        for incident in records:ingest_incidents(st,incident)
        incidents=[]
        for row in riders['rows']:
            ids=[x['horse_key'] for x in row['matched_study_horse_aliases']]
            vals=[fact for rec in records for hid in ids for fact in for_forecast(rec,card['post_time'],now,hid)]
            incidents.append({'number':row['number'],'name':row['name'],'official_incident_refs':vals})
        result=dict(inputs=inputs,annual_context=sectionals,rider=riders,observations=workout_video(card,src),incidents=incidents,observed_at=now,source_observed_at=src['observed_at'])
        return json.dumps(result,ensure_ascii=False,sort_keys=True).encode(),dict(source='Archived monthly data+public official facts',observed_at=now,data_as_of=now)
    cached,status=st.get_or_collect(card['race_id']+'/v061_extra_evidence',rev,collect)
    result=json.loads(cached.payload);r=local_reports(card,result['annual_context'])
    # Existing main weights unchanged and scores compared, not overwritten.
    assert r['editor_rankings']==orig['editor_rankings'] and digest(card)==before
    r['classification']='PREOFF_OPTIONAL_EVIDENCE_DEVELOPMENT' if time(r['created_at'])<time(card['post_time']) else 'ARCHIVE_REPLAY_NOT_NEW_PREOFF_FORECAST'
    r['source_observed_at']=orig['source_observed_at'];r['extra_evidence']=result;r['extra_evidence_cache']=status;r['extra_evidence_sha256']=cached.digest;r['parent_forecast_hash']=digest(orig);r['weights_changed']=False
    # An actual descriptive reader for every horse, not a claimed video reading or calibrated score.
    for role,label,field in [('jockey','桐生駿','rider'),('workout','鷹取美冬','observations'),('video','三崎レイ','observations')]:
        data=result[field]['rows' if role=='jockey' else 'entries'];rows=[]
        for e in data:
            if role=='jockey':evidence=e;why='公表済みコンビ実績と保存済み月次条件別実績。未校正。'
            elif role=='workout':evidence=e['workout'];why='主催者サイト掲載の調教時計。未公表の馬は欠損のまま。'
            else:evidence=e['video_links'];why='動画リンクのみ、視聴・映像解析未実施。'
            rows.append(dict(number=e['number'],name=e['name'],score=None,evidence=evidence,reason=why))
        r['readers'][role]={'name':label,'status':'FACTUAL_REFERENCE_ONLY' if role!='video' else 'LINK_ONLY_NOT_ANALYZED','rows':rows,'ranking':[]}
    r['reader_count']=len(r['readers'])
    r['limitations']=['上がり：過去の公式全完走馬比較。調教時計・騎手参考は予想重みに未反映。','映像は参照リンク、未視聴・未解析。','校正なし、正式19担当・買い目なし。']
    o=Path(a.out);o.mkdir(parents=True,exist_ok=False);(o/'forecast.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));(o/'extra_evidence.json').write_bytes(cached.payload)
    print(json.dumps({'race':r['race_id'],'cache':status,'agari':len(r['readers']['agari']['ranking']),'full_comparison':sum(bool(x['complete_sectional_evidence']) for x in result['annual_context']['entries']),'full_comparisons':sum(len(x['complete_sectional_evidence']) for x in result['annual_context']['entries']),'jockey':sum(bool(x['condition_observations']['all']['observed_starts']) for x in result['rider']['rows']),'monthly_starts':result['rider']['rows_in_index'],'workout':sum(x['workout'] is not None for x in result['observations']['entries']),'linked_horses':sum(bool(x['video_links']) for x in result['observations']['entries']),'main_unchanged':True,'classification':r['classification']},ensure_ascii=False))
if __name__=='__main__':main()
