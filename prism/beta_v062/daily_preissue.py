"""One shared official monthly card; 59 next-day races. No network in this entry point.
Preserve full numbered printed card; exclude officially scratched horses only from active view.
Prior history cutoff is the day BEFORE publication (not target-day-1 if today's races are in progress).
"""
from __future__ import annotations
from pathlib import Path
from datetime import datetime,timezone,timedelta,date
from hashlib import sha256
import argparse,csv,io,zipfile,json,sqlite3,collections,re,unicodedata,sys,traceback
from lxml import html
from live_pipeline import local_reports
from prism_beta.core import validate,digest
from prism_beta.discipline import JUMP_RE
from shared_store import SharedStore

JST=timezone(timedelta(hours=9)); NORM=lambda s:unicodedata.normalize('NFKC',str(s)).strip()
def canonical(h):return tuple(NORM(h[k]) for k in ('馬名','生年月日','父馬名','母馬名','母父馬名'))
def ident(a):return 'NARCSV:'+sha256(json.dumps(tuple(a),ensure_ascii=False).encode()).hexdigest()
def key(x):return (x['競走年月日'],x['競馬場'],int(x['レース番号']))
def jbytes(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def save(p,x):
    with p.open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,indent=2,allow_nan=False)
def integer(v):
    try:return int(v)
    except (TypeError,ValueError):return None
def scalar(v):
    try:return float(v)
    except (TypeError,ValueError):return None
def weight(v):
    m=re.fullmatch(r'[^0-9]*([0-9]+(?:\.[0-9]+)?)',NORM(v))
    return float(m[1]) if m else None
def record(v):
    if not re.fullmatch(r'\d+-\d+-\d+-\d+',v):raise ValueError('公式成績欄不正 '+v)
    return list(map(int,v.split('-')))
def iso(day):return f'{day[:4]}-{day[4:6]}-{day[6:]}'
def cap(p):
    at,u,h=p.with_suffix('.capture.txt').read_text().splitlines();assert sha256(p.read_bytes()).hexdigest()==h,p
    return dict(file=p.name,observed_at=at,url=u,sha256=h)
def readzip(path):
    with zipfile.ZipFile(path) as z:
        def read(s):return list(csv.DictReader(io.StringIO(z.read(next(n for n in z.namelist() if n.endswith(s))).decode('utf-8-sig'))))
        return read('racelist.csv'),read('horselist.csv')
def history(h,r,src):
    fin=integer(h['着順']);n=integer(r['頭数']);d=integer(r['距離']);ag=scalar(h['上がり3F'])
    if not fin or not n or not 1<=fin<=n or not d or h['競馬場']=='帯広ば' or r['芝ダート区分'] not in ('芝','ダート'):return None
    if ag is None or not 25<=ag<=60:ag=None
    return dict(date=iso(h['競走年月日']),venue=h['競馬場'],race=r['レース名'],race_type='flat',surface='dirt' if r['芝ダート区分']=='ダート' else 'turf',distance=d,field_size=n,finish=fin,positions=[],agari=ag,weight=weight(h['負担重量']),source=src['url'],archive_sha256=src['sha256'],archive_observed_at=src['observed_at'],going=r['馬場'] or None,time=h['タイム'] or None,provider='NAR',horse_number=integer(h['馬番']),jockey=h['騎手名'],bodyweight=integer(h['馬体重']),popularity=integer(h['人気']),margin=None,official_grade=r['競走種類名称'],prior_race_key=list(key(h)),raw_corner_ref=[r.get('コーナー通過順'+str(i)) for i in range(1,9) if r.get('コーナー通過順'+str(i))])
def jra_profiles(identities,cut,cache,basezip,deltazip):
    sys.path.insert(0,str(cache));from jra_history_table import history_rows
    # The early profile index is incomplete; verified 12,140-profile registry is the current source.
    idx=json.loads((cache/'jra_identity_registry_snapshot_20261228T025457Z.json').read_text())['profiles']
    exact={tuple(map(NORM,v['identity'])):(v['official_id'].split(':',1)[1],v) for v in idx.values()}
    assert len(exact)==len(idx)==12140
    b=zipfile.ZipFile(basezip);d=zipfile.ZipFile(deltazip);names=set(d.namelist())
    def read(name):
        return d.read(name) if name in names else b.read('PRISM_NValue_2026_replay/'+name)
    con=sqlite3.connect('file:'+str(cache/'horse_ability.sqlite')+'?mode=ro',uri=True)
    from_db={}
    for a in identities:
        row=con.execute('select jra_id from nar_bulk_verified_jra_alias where identity_id=?',(ident(a),)).fetchone()
        if row:from_db[a]=row[0].split(':',1)[-1]
    con.close();out={};proofs={};errors=[]
    tx=lambda e:NORM(' '.join(e.text_content().split()))
    for a in identities:
        q=exact.get(a);jid=q[0] if q else from_db.get(a)
        if not jid:continue
        try:
            st='sources/jra_horse_'+jid;raw=read(st+'.html');at,url,h=read(st+'.capture.txt').decode().splitlines()
            assert sha256(raw).hexdigest()==h
            doc=html.fromstring(raw.decode('cp932'));name=NORM(''.join(doc.xpath('//h1//span[@class="txt"]')[0].xpath('./text()')))
            fields={tx(x):tx(x.getnext()) for x in doc.xpath('//dt') if x.getnext() is not None and x.getnext().tag=='dd'}
            y,m,da=map(int,re.fullmatch(r'(\d{4})年(\d{1,2})月(\d{1,2})日',fields['生年月日']).groups())
            ea=tuple(map(NORM,(name,f'{y:04d}{m:02d}{da:02d}',fields['父'],fields['母'].removesuffix('産駒'),fields['母の父'])))
            assert ea==a,(ea,a)
            rr=[]
            for tr in history_rows(doc):
                v=[tx(x) for x in tr.xpath('./td')];m=re.fullmatch(r'(\d+)年(\d+)月(\d+)日',v[0]);ds=re.fullmatch(r'([芝ダ])([0-9]+)',v[3].replace(',',''))
                if len(v)!=14 or not m or not ds or JUMP_RE.search(v[2]) or re.search(r'JS$',v[2],re.I) or v[1] not in ('札幌','函館','福島','新潟','東京','中山','中京','京都','阪神','小倉') or not v[5].isdigit() or not v[7].isdigit():continue
                dt=datetime(*map(int,m.groups())).date().isoformat()
                if dt>=cut or not 0<int(v[7])<=int(v[5]):continue
                body=re.match(r'\d+',v[10])
                rr.append(dict(date=dt,venue='J'+v[1],race=v[2],distance=int(ds[2]),surface='turf' if ds[1]=='芝' else 'dirt',race_type='flat',provider='JRA',field_size=int(v[5]),finish=int(v[7]),positions=[],weight=weight(v[9]),going=v[4],agari=None,time=v[11] or None,source=url,archive_sha256=h,archive_observed_at=at,jockey=v[8],bodyweight=int(body[0]) if body else None,margin=None,popularity=integer(v[6])))
            out[a]=rr;proofs[a]=dict(jra_id='JRA:'+jid,source=url,sha256=h,observed_at=at,matched_fields=5)
        except Exception as exc:errors.append(dict(horse=a[0],jra_id=jid,error=str(exc)))
    b.close();d.close()
    return out,proofs,errors
def shared_histories(paths,ids,cut):
    recent=collections.defaultdict(list);comparison={};metadata=[];total_finished=0
    # One pass per archive; collect only races that contain an exact target identity, then compare all finishers.
    for path in paths:
        src=cap(path);rr,hh=readzip(path);rm={key(r):r for r in rr if r['競走年月日']<cut and r['競馬場']!='帯広ば'}
        targets=set();matched=0
        for h in hh:
            k=key(h)
            if k not in rm:continue
            a=canonical(h)
            if a not in ids:continue
            row=history(h,rm[k],src)
            if row:
                recent[a].append(row);targets.add(k);matched+=1
        full=collections.defaultdict(list);allrows=collections.Counter()
        for h in hh:
            k=key(h)
            if k not in targets:continue
            allrows[k]+=1
            row=history(h,rm[k],src)
            if row:full[k].append(row)
        for k,rows in full.items():
            # Every numbered row must be present; non-finishers excluded from denominator.
            if allrows[k]!=int(rm[k]['頭数']) or len(rows)<2 or any(x['agari'] is None for x in rows):continue
            comparison[k]=dict(timings={x['horse_number']:x['agari'] for x in rows},field=int(rm[k]['頭数']),source=src)
            total_finished+=len(rows)
        metadata.append({**src,'target_history_rows':matched,'matching_prior_races':len(targets),'cutoff_exclusive':cut})
    return recent,comparison,metadata,total_finished
def prior_sectional(h,comparison):
    out=[]
    for r in h['past_runs']:
        if r['surface']!='dirt' or not r.get('prior_race_key') or r['agari'] is None:continue
        c=comparison.get(tuple(r['prior_race_key']))
        if not c:continue
        times=c['timings'];n=r['horse_number']
        if n not in times or times[n]!=r['agari']:continue
        out.append(dict(date=r['date'],venue=r['venue'],race=r['race'],agari=r['agari'],observed_rivals=len(times),official_field_size=c['field'],percentile=sum(t>r['agari'] for t in times.values())/(len(times)-1),comparison_scope='OFFICIAL_FINISHERS_ALL',source=c['source']['url'],source_sha256=c['source']['sha256'],observed_at=c['source']['observed_at']))
    return out
def active_projection(card):
    excluded=card.get('official_cancelled_numbers',[])
    if not excluded:return card
    act={**card,'listed_count':card['expected_count'],'horses':[h for h in card['horses'] if h['number'] not in excluded],'expected_count':card['expected_count']-len(excluded),'active_projection':True}
    validate(act)
    return act
def execute(card,context):
    active=active_projection(card);report=local_reports(active,context)
    exclusions=set(card.get('official_cancelled_numbers',[]))
    assert all(not exclusions.intersection(q['number'] for q in reader['ranking']) for reader in report['readers'].values())
    if not any(k!='course' for k in report['editor_sources']):
        report['editor_rankings_not_final']=report['editor_rankings'];report['editor_rankings']=[]
        report['classification']='LIVE_PREOFF_HOLD_INSUFFICIENT_COMPARABLE_EVIDENCE'
    if exclusions:
        report['active_card_hash']=digest(active);report['active_field_size']=active['expected_count'];report['field_size']=card['expected_count'];report['common_card_hash']=digest(card)
        for reader in report['readers'].values():
            reader['rows'].extend(dict(number=h['number'],name=h['name'],score=None,reason='公式出走取消・予想対象外') for h in card['horses'] if h['number'] in exclusions)
            reader['rows'].sort(key=lambda r:r['number'])
        report['cancelled_numbers']=sorted(exclusions)
    for t in report['jockey_pair_evidence']:t['verification']='OFFICIAL_CSV_CURRENT_PAIR_AGGREGATE; RIDER NUMERIC ID NOT IN CSV; PRIOR NAME MATCH ONLY'
    report['limitations']+=['前日予想：12/29までの実戦のみ、12/30進行中の成績は不使用。','当日オッズ・馬場・馬体重・映像・調教は未反映。','能力・りおは地方過去走＋確認できたJRA過去走。N-Value未校正。']
    return report
def main():
    a=argparse.ArgumentParser();a.add_argument('--root',type=Path,required=True);a.add_argument('--basezip',type=Path,required=True);a.add_argument('--deltazip',type=Path,required=True);args=a.parse_args()
    P=args.root.resolve();S=P/'sources';cache=P/'cache';DAY='20261231';CUT='20261230';cut=iso(CUT)
    source=S/'nar_202612_race_snapshot_20261230.zip';src=cap(source)
    L=json.loads((S/'official_schedule.json').read_text());schedules={(x['venue'],r['race_no']):(x,r) for x in L['venues'] for r in x['races']}
    ref=json.loads((S/'graded_reference_observations.json').read_text())
    rr,hh=readzip(source);rr=[r for r in rr if r['競走年月日']==DAY];hh=[h for h in hh if h['競走年月日']==DAY];assert len(rr)==len(schedules)==59 and len(hh)==615
    assert not any(r['馬場'] or r['天候'] or r['上がり3F'] for r in rr)
    assert not any(h['着順'] or h['タイム'] or h['上がり3F'] or h['人気'] or h['馬体重'] for h in hh)
    by=collections.defaultdict(list)
    for h in hh:by[key(h)].append(h)
    assert set(by)=={key(r) for r in rr}
    store=SharedStore(P/'shared')
    rev='preissue_20261230_1119'
    observe=src['observed_at']
    raw,raw_status=store.get_or_collect('NAR/20261231/monthly_official',rev,lambda:(source.read_bytes(),dict(source=src['url'],observed_at=observe,data_as_of=observe)))
    raw2,hit=store.get_or_collect('NAR/20261231/monthly_official',rev,lambda:(_ for _ in ()).throw(RuntimeError('repeat fetch')))
    assert raw.digest==src['sha256']==raw2.digest and hit=='CACHE_HIT'
    ids={canonical(h) for h in hh}
    paths=sorted(cache.glob('nar_*_race.zip'))+[source]
    hist,comps,historical_sources,num_finishers=shared_histories(paths,ids,CUT)
    jra,jproof,jerrors=jra_profiles(ids,cut,cache,args.basezip,args.deltazip)
    db=sqlite3.connect('file:'+str(cache/'horse_ability.sqlite')+'?mode=ro',uri=True)
    cp=json.loads((cache/'checkpoint.json').read_text());assert cp['date']=='2026-07-20'
    summary=[];out=P/'forecasts';out.mkdir(exist_ok=True)
    for r in sorted(rr,key=lambda x:(x['競馬場'],int(x['レース番号']))):
        k=key(r);venue=r['競馬場'];rn=int(r['レース番号']);sx,sch=schedules[(venue,rn)]
        listed=int(r['頭数']);entries=sorted(by[k],key=lambda x:integer(x['馬番']))
        assert len(entries)==listed==sch['official_list_count'] and int(r['距離'])==sch['distance_m'] and r['発走時刻']==sch['scheduled_off_jst'].replace(':','')
        assert [integer(h['馬番']) for h in entries]==list(range(1,listed+1))
        change=sch.get('change') or '';cancel=[]
        for h in entries:
            if h['着差']=='出走取消' or ('出走取消' in change and h['馬名'] in change):cancel.append(integer(h['馬番']))
        post=iso(DAY)+'T'+sch['scheduled_off_jst']+':00+09:00'
        hs=[];annual=[]
        for h in entries:
            identity=canonical(h);iid=ident(identity)
            combined=sorted(hist.get(identity,[])+jra.get(identity,[]),key=lambda x:x['date'],reverse=True)
            past=[];seen=set()
            for q in combined:
                qkey=(q['date'],q['venue'],q['race'])
                if qkey in seen:continue
                seen.add(qkey);past.append(q)
                if len(past)==5:break
            if not any(p['surface']=='dirt' for p in past):
                # Do not fake a most-recent run: add a clearly labeled older same-surface
                # fact only if it genuinely exists. The displayed five starts stay the latest five.
                older=next((q for q in combined if q['surface']=='dirt'),None)
                if older and (older['date'],older['venue'],older['race']) not in seen:
                    past.append({**older,'older_same_surface_reference':True})
            assert all(p['date']<cut for p in past)
            official=db.execute('select identity_json,verified_official_id from nar_bulk_identity where identity_id=?',(iid,)).fetchone()
            if official:assert tuple(json.loads(official[0]))==identity
            n=integer(h['馬番'])
            horse=dict(number=n,frame=integer(h['枠番']),name=h['馬名'],sex=h['性'],age=integer(h['齢']),birth_date=h['生年月日'],jockey=h['騎手名'],jockey_affiliation=h['騎手所属'],jockey_profile_url=None,trainer=h['調教師'],weight=weight(h['負担重量']),weight_print=h['負担重量'],horse_profile_url=None,pedigree=dict(sire=h['父馬名'],dam=h['母馬名'],damsire=h['母父馬名'],source=src['url']),past_runs=past,official_current_pair_record=record(h['騎手成績']),official_identity_key=iid,verified_nar_id=(official[1] if official else None),identity_note='NAR公式CSV5要素、確認済みIDのみ参照。',status='SCRATCHED' if n in cancel else 'ENTERED')
            if identity in jproof:horse['verified_jra_profile']=jproof[identity]
            for name,label in [('career','全成績'),('course','当競馬場成績'),('distance_record','うち当距離成績')]:horse[name]=record(h[label])
            hs.append(horse);annual.append(dict(number=n,name=h['馬名'],complete_sectional_evidence=prior_sectional(horse,comps),history=[],verified_nar_id=horse['verified_nar_id'],read_only_checkpoint=cp['date']))
        card=dict(race_id=DAY+'-NAR-'+venue+'-'+str(rn),name=r['レース名'],formal_name=sch.get('formal_name',r['レース名']),venue=venue,distance=int(r['距離']),surface='dirt' if r['芝ダート区分']=='ダート' else 'turf',turn=r['回り'],age_condition=r['条件'],race_type='flat',model_family='nar_dirt',stage='NUMBERED_CONFIRMED',expected_count=listed,post_time=post,horses=hs,sources=[src,dict(url=sx['source_url'],observed_at=sx['source_observed_at'])],official_grade=r['競走種類名称'],observed_at=observe,official_cancelled_numbers=cancel,official_cancelled_source=sx['source_url'] if cancel else None,official_change=change,history_cutoff_exclusive=cut,result_fields_excluded=['着順','タイム','着差（取消フラグのみ別参照）','上がり3F','人気','馬体重','馬体重増減','馬場','天候'])
        row=dict(venue=venue,race_no=rn,name=card['name'],post=post,field=listed,active_field=listed-len(cancel),cancelled=cancel,grade=r['競走種類名称'],history_horses=sum(bool(h['past_runs']) for h in hs),history_runs=sum(len(h['past_runs']) for h in hs),dirt_history_horses=sum(any(p['surface']=='dirt' for p in h['past_runs']) for h in hs),agari_evidence_horses=sum(bool(x['complete_sectional_evidence']) for x in annual),jra_identity_matches=sum('verified_jra_profile' in h for h in hs))
        try:
            validate(card);assert datetime.now(JST)<datetime.fromisoformat(post)
            obj,cs=store.get_or_collect(card['race_id']+'/card','preissue_20261230_registry_v2',lambda:(jbytes(card),dict(source=src['url'],observed_at=observe,data_as_of=observe)))
            card_reloaded=json.loads(obj.payload);assert digest(card)==digest(card_reloaded)
            ctx={'entries':annual,'classification':'READONLY_HISTORICAL_CONTEXT_PREPUBLICATION','checkpoint_date':cp['date']}
            res=execute(card_reloaded,ctx)
            dest=out/f'{venue}_{rn:02}';dest.mkdir();save(dest/'card.json',card);save(dest/'active_card.json',active_projection(card));save(dest/'forecast.json',res)
            t=datetime.now(JST);assert t<datetime.fromisoformat(post)
            snap=dict(received=observe,saved_at=t.isoformat(),post=post,card_sha256=sha256((dest/'card.json').read_bytes()).hexdigest(),active_card_sha256=sha256((dest/'active_card.json').read_bytes()).hexdigest(),forecast_sha256=sha256((dest/'forecast.json').read_bytes()).hexdigest(),execution=res['run_id'],engine='PRISM beta v0.6.2 preissue registry v2; v061 rules unchanged',result_fields_excluded=card['result_fields_excluded'],shared_card_status=cs)
            save(dest/'snapshot.json',snap)
            row.update(status='FORECAST_PREOFF' if res['editor_rankings'] else 'HOLD_INSUFFICIENT_COMPARABLE_EVIDENCE',saved_at=t.isoformat(),readers=res['reader_count'],editor_sources=res['editor_sources'],ranking=res['editor_rankings'][:3],nvalue_status=res['readers']['nvalue']['status'],run_id=res['run_id'])
        except Exception as e:
            row.update(status='HOLD_ERROR',error=str(e));traceback.print_exc()
        summary.append(row);print(venue,rn,row['status'],row.get('ranking'),row.get('error'),flush=True)
    result=dict(source=src,official_races=len(rr),official_entries=len(hh),active_entries=len(hh)-sum(len(x['cancelled']) for x in summary),shared_stats=store.stats(),raw_cache_status=[raw_status,hit],network_requests_in_entrypoint=0,history_sources=historical_sources,prior_complete_finishers_observations=num_finishers,jra_profile_errors=jerrors,counts=dict(collections.Counter(x['status'] for x in summary)),races=summary,finished_at=datetime.now(JST).isoformat())
    save(P/'summary.json',result);print('DONE',result['counts'],result['active_entries'],flush=True)
if __name__=='__main__':main()
