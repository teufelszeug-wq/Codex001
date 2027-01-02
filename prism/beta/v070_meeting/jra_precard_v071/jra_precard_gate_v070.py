"""JRA confirmed unnumbered/numbered visible-card gateway (fact-only).
The source document is a captured/transcribed visible table, NOT authenticated
origin bytes. The caller must actually observe the official page. This gate
checks consistency, identity, timestamps and immutability, not authenticity.
No network, no forecasting, no purchases, no publication.
"""
from __future__ import annotations
import argparse,copy,hashlib,json,math,os,re,tempfile
from pathlib import Path
from datetime import datetime,date,timezone,timedelta
from urllib.parse import urlparse,parse_qs
from prism_beta.registration import _official_draw_source,validate_registration
from prism_beta.core import validate
JST=timezone(timedelta(hours=9))
OFFICIAL={'jra.go.jp','www.jra.go.jp','jra.jp','sp.jra.jp','app.jra.jp','own.jra.jp'}
VENUES={'NAKAYAMA':'中山','KYOTO':'京都','TOKYO':'東京','HANSHIN':'阪神','CHUKYO':'中京','KOKURA':'小倉','NIIGATA':'新潟','FUKUSHIMA':'福島','SAPPORO':'札幌','HAKODATE':'函館'}
TARGET={'result','results','winner','finish','finish_order','payout','refund','payoff','post_race','result_time','actual_finish','odds','speed_mean3','speed_last','video_ability','workout_index','agari_index','prediction','forecasts','ledger','tickets'}
STAGE='CONFIRMED_UNNUMBERED'
DRAW='NUMBERED_CONFIRMED'
SCHEMA='prism.jra_visible_precard/v1'
def req(x,msg):
    if not x:raise ValueError(msg)
def dt(s):
    try:t=datetime.fromisoformat(s)
    except (ValueError,TypeError) as e:raise ValueError('invalid timestamp') from e
    req(t.utcoffset() is not None,'timezone required');return t
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(o):return (json.dumps(o,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def read(p):return json.loads(Path(p).read_bytes())
def official(u):
    p=urlparse(u or '');return p.scheme=='https' and p.hostname in OFFICIAL and not p.username and not p.password
def nonempty(v):return isinstance(v,str) and bool(v.strip())
def compact(t):return re.sub(r'[\s　]+','',t)
def current_time():return datetime.now(timezone.utc)
def safe_text(v):return nonempty(v) and '\x00' not in v
def target_free(o,level):
    req(not (set(o)&TARGET),'non-preoff field: '+level)
def race_id_parts(rid):
    m=re.fullmatch(r'(\d{8})-JRA-([A-Z]+)-(\d{1,2})',rid or '')
    req(m and m[2] in VENUES and 1<=int(m[3])<=12,'race id')
    return m[1],m[2],int(m[3])
def valid_horse_id(x):
    return isinstance(x,str) and re.fullmatch(r'JRA:\d{10}',x) is not None
def checked_id(h):
    oid=h.get('official_horse_id')
    u=h.get('official_horse_url')
    if oid is None:
        req(u in (None,''),'ID URL without ID');return None
    req(valid_horse_id(oid) and official(u),'official horse identity URL missing/invalid')
    p=urlparse(u);a=parse_qs(p.query).get('CNAME',[])
    req(p.path=='/JRADB/accessU.html' and len(a)==1 and re.fullmatch(r'(?:pw|sj|sw)\d{2}[du][du][de](?:00|10)'+oid[4:]+r'/[0-9A-Fa-f]{2}',a[0]),'official horse ID locator mismatch')
    return oid
def plan_check(plan,as_of):
    req(plan.get('schema')=='prism.jra_publication_plan/v1' and plan.get('classification') in ('OFFICIAL_VISIBLE_SCHEDULE_TRANSCRIPTION','SYNTHETIC_TEST'),'plan schema')
    req(official(plan.get('calendar_url')) and official(plan.get('release_url')),'official plan sources')
    t=dt(plan['observed_at']);a=dt(plan['unnumbered_release_not_before'])
    b=dt(plan['numbered_release_not_before']) if plan['numbered_release_not_before'] else None
    if b is None:
        req(plan.get('release_basis')=='OBSERVED_UNNUMBERED_ONLY' and a==t,'numbered release unknown: require live unnumbered observation basis')
    else:req(a<b,'plan release order')
    day=date.fromisoformat(plan['race_date']);req(t<=as_of and (b is None or b.astimezone(JST).date()<=day),'plan timeline')
    entries={}
    for r in plan['races']:
        y,v,n=race_id_parts(r['race_id']);req(y==day.strftime('%Y%m%d') and r['venue']==VENUES[v] and r['race_id'] not in entries,'plan race identity')
        post=dt(r['post_time']);req(post.astimezone(JST).date()==day and a<post and (b is None or b<post),'plan post time')
        req(r['race_type'] in ('flat','jump') and r['surface'] in ('turf','dirt') and type(r['distance']) is int and 600<=r['distance']<=5000,'plan race conditions')
        entries[r['race_id']]=r
    req(len(entries)==plan['expected_races'] and entries,'plan race count')
    for v in {race_id_parts(k)[1] for k in entries}:
        req(sorted(race_id_parts(k)[2] for k in entries if race_id_parts(k)[1]==v)==list(range(1,13)),'incomplete 12-race meeting')
    status='WAITING_UNNUMBERED_RELEASE' if as_of<a else 'UNNUMBERED_CAPTURE_WINDOW' if b is not None and as_of<b else 'NUMBERED_RELEASE_UNCONFIRMED' if b is None else 'NUMBERED_CAPTURE_WINDOW' if any(dt(r['post_time'])>as_of for r in entries.values()) else 'ALL_POST_OFF'
    return entries,dict(status=status,race_count=len(entries),forecast_allowed=False,planned_only=True,unnumbered_release=plan['unnumbered_release_not_before'],numbered_release=plan['numbered_release_not_before'])
def validate_capture(o,plan,as_of,*,mode='LIVE_FACT'):
    entries,_=plan_check(plan,as_of)
    req(mode in ('LIVE_FACT','ARCHIVE_PROOF','SYNTHETIC_TEST'),'mode')
    synthetic=mode=='SYNTHETIC_TEST'
    req((plan['classification']=='SYNTHETIC_TEST')==synthetic,'synthetic plan cannot enter live/archive')
    req(o.get('schema')==SCHEMA and o.get('capture_kind')==('SYNTHETIC_TEST' if synthetic else 'OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION'),'capture classification')
    req(o.get('stage') in (STAGE,DRAW),'only confirmed cards, not preliminary nominations')
    target_free(o,'capture');req(not set(o)-{'schema','capture_kind','stage','race_id','name','venue','post_time','surface','distance','race_type','observed_at','source_url','visible_heading','visible_table_text','visible_horse_links','complete_table_observed','result_fields_excluded','observed_count','horses','course_type','course_variant','turn','note'},'unknown capture field');rid=o['race_id'];r=entries.get(rid);req(r is not None,'race not in plan')
    t=dt(o['observed_at']);post=dt(o['post_time']);req(t<=as_of and t<post,'capture outside time window')
    if mode=='LIVE_FACT':req(as_of<post,'postoff forbidden live')
    if mode=='ARCHIVE_PROOF':req(as_of>=post,'archive proof only past')
    gate_value=plan['unnumbered_release_not_before'] if o['stage']==STAGE else plan['numbered_release_not_before'];req(gate_value is not None,'numbered release unconfirmed');gate=dt(gate_value)
    req(t>=gate,'capture earlier than announced release')
    # Planned programme can change. Record changed conditions rather than
    # fabricate scheduling data; route changed track/distance for review.
    y,v,n=race_id_parts(rid);req(post.astimezone(JST).date().strftime('%Y%m%d')==y and o['venue']==VENUES[v],'header venue/date')
    req(o['surface'] in ('turf','dirt') and o['race_type'] in ('flat','jump') and type(o['distance']) is int and 600<=o['distance']<=5000,'race conditions')
    req(nonempty(o['name']) and safe_text(o['visible_heading']),'visible heading missing')
    title=compact(o['visible_heading'])
    local=post.astimezone(JST);timeforms={local.strftime('%H:%M'),local.strftime('%H:%M').lstrip('0'),f'{local.hour}時{local.minute:02d}分'}
    dateforms={local.strftime('%Y/%m/%d'),local.strftime('%Y-%m-%d'),f'{local.year}年{local.month}月{local.day}日'}
    req(compact(o['venue']) in title and (f'{n}R' in title or f'{n}レース' in title or f'{n}競走' in title) and any(x in title for x in timeforms) and any(x in title for x in dateforms),'heading venue/race/date/post not corroborated')
    req(compact(o['name']) in title,'race name missing in heading')
    req(str(o['distance']) in title.replace(',','') and ('芝' if o['surface']=='turf' else 'ダ') in title,'heading condition not corroborated')
    src=o['source_url'];req(_official_draw_source({'authority':'JRA','url':src},rid),'official exact card locator')
    req(o.get('complete_table_observed') is True and o.get('result_fields_excluded') is True,'full visible table and result exclusion required')
    visible=o.get('visible_table_text');req(safe_text(visible) and compact(o['visible_heading']) in compact(visible),'full visible table text missing or heading mismatch')
    links=o.get('visible_horse_links',{});req(isinstance(links,dict),'visible link map invalid')
    rows=o['horses'];req(isinstance(rows,list) and type(o['observed_count']) is int and len(rows)==o['observed_count'] and 2<=len(rows)<=18,'observed field count')
    names=set();ids=set();nums=[];active=0;out=[]
    for h in rows:
        target_free(h,'runner');req(not set(h)-{'name','status','number','frame','jockey','weight','sex','age','trainer','color','official_horse_id','official_horse_url','visible_row_text','visible_draw_cells','pedigree','past_runs','history_capture_note'},'unknown runner field');name=h.get('name');req(safe_text(name) and name not in names,'runner name repeated/missing');names.add(name)
        oid=checked_id(h);req(not oid or oid not in ids,'horse ID duplicated')
        if oid:
            req(links.get(name)==h['official_horse_url'],'horse-link mapping not observed for row');ids.add(oid)
        s=h.get('visible_row_text');req(safe_text(s) and compact(name) in compact(s) and compact(s) in compact(visible),'visible row text missing/mismatch')
        state=h.get('status');req(state in ('DECLARED','CANCELLED'),'status')
        if o['stage']==STAGE:req(h.get('number') is None and h.get('frame') is None and not h.get('visible_draw_cells') and state=='DECLARED','unnumbered contains draw/cancellation')
        else:
            num,frame=h.get('number'),h.get('frame')
            req(type(num) is int and 1<=num<=18 and type(frame) is int and 1<=frame<=8,'invalid number/frame')
            cells=h.get('visible_draw_cells');req(isinstance(cells,dict) and cells.get('frame')==str(frame) and cells.get('number')==str(num),'number and frame cells mismatch')
            req(re.search(r'(?<!\d)'+str(num)+r'(?!\d)',s) and re.search(r'(?<!\d)'+str(frame)+r'(?!\d)',s),'visible frame/number missing')
            nums.append(num)
            if state=='CANCELLED':req(any(x in s for x in ('取消','除外')),'explicit cancellation missing')
        # Numberless registered jockey may be absent. Numbered active horses
        # require source-observed jockey and burden.
        jockey,weight=h.get('jockey'),h.get('weight')
        if state=='DECLARED':
            active+=1
            if o['stage']==DRAW:req(nonempty(jockey) and type(weight) in (int,float),'numbered rider/weight missing')
        if jockey is not None:req(nonempty(jockey) and compact(jockey) in compact(s),'visible jockey mismatch')
        if weight is not None:
            req(type(weight) in (int,float) and math.isfinite(weight) and 35<=weight<=80,'weight range')
            req(any(re.search(r'(?<![\d.])'+re.escape(a)+r'(?![\d.])',s) for a in {str(weight),str(float(weight))}),'visible weight mismatch')
        for k in ('sex','age','trainer','color'):
            v0=h.get(k)
            if v0 is not None:req(compact(str(v0)) in compact(s),'visible '+k+' mismatch')
        ped=h.get('pedigree') or {}
        req(not set(ped)-{'sire','dam','damsire'},'invalid pedigree keys')
        for k,v0 in ped.items():
            if v0 is not None:req(safe_text(v0) and compact(v0) in compact(s),'visible pedigree mismatch')
        history=[];seen=set()
        for z in h.get('past_runs',[]):
            req(not (TARGET-{'finish'})&set(z),'unsupported prior field')
            req(not set(z)-{'date','venue','race','race_type','distance','surface','field_size','finish','status','time','agari','going','visible_history_text','source'},'unverified extra prior field')
            zd=date.fromisoformat(z['date']);req(zd<post.astimezone(JST).date() and zd<=t.astimezone(JST).date(),'future/target history')
            key=(z['date'],z.get('venue'),z.get('race'));req(key not in seen,'duplicate prior');seen.add(key)
            # No unsourced supplemental history. Prior lines must be visible in
            # the current card, not inferred from a later result/profile.
            line=z.get('visible_history_text')
            req(safe_text(line) and (z['date'] in line or z['date'].replace('-','/') in line or zd.strftime('%y.%m.%d') in line or f'{zd.year}年{zd.month}月{zd.day}日' in line),'prior date not corroborated')
            req(compact(line) in compact(s),'prior line absent from observed runner')
            for k in ('venue','race','distance','finish','field_size','time','agari'):
                a=z.get(k)
                if a is not None:req(compact(str(a)) in compact(line),'prior field not corroborated: '+k)
            if z.get('surface') is not None:req(z['surface'] in ('turf','dirt') and ('芝' if z['surface']=='turf' else 'ダ') in line,'prior surface mismatch')
            for k in ('going','status'):
                if z.get(k) is not None:req(str(z[k]) in line or (z[k]=='DNF' and '中止' in line),'prior condition/status mismatch')
            if z.get('race_type')=='jump':req('障害' in line,'prior jump not observed')
            f=z.get('finish');cnt=z.get('field_size');req(f is None or (type(f) is int and type(cnt) is int and 1<=f<=cnt),'invalid prior rank')
            q={k:copy.deepcopy(v) for k,v in z.items() if k not in ('visible_history_text','source','source_observed_at','source_sha256')}
            q['source']=src;history.append(q)
        req(len(history)<=5,'capture only visible five prior rows')
        row={k:copy.deepcopy(h[k]) for k in ('name','number','frame','jockey','weight','sex','age','trainer','color','official_horse_id','official_horse_url') if k in h}
        row.update(status=state,past_runs=history,history_capture_note=h.get('history_capture_note') or ('可視範囲の記録、追加履歴の有無は未確認' if history else '近走資料未確認・未出走と断定しない'))
        if all(nonempty(ped.get(k)) for k in ('sire','dam','damsire')):row['pedigree']={**ped,'source':src}
        elif ped:row['observed_partial_pedigree']={**ped,'source':src}
        out.append(row)
    if o['stage']==DRAW:
        req(sorted(nums)==list(range(1,len(rows)+1)),'gap/duplicate in full numbered card')
        frames=[r['frame'] for r in sorted(out,key=lambda h:h['number'])]
        req(frames==sorted(frames) and max(frames)<=8 and set(frames)==set(range(1,max(frames)+1)),'frame groups out of order or missing')
    req(set(links)<=names,'orphan horse link')
    req(active>=2,'no valid active field')
    differences={k:{'plan':r.get(k),'observed':o[k]} for k in ('post_time','distance','surface','race_type') if r.get(k)!=o[k]}
    return out,differences
def normalize(o,plan,as_of,capture_sha,*,mode='LIVE_FACT'):
    rows,diff=validate_capture(o,plan,as_of,mode=mode);source=dict(authority='JRA',url=o['source_url'],observed_at=o['observed_at'],capture_sha256=capture_sha,sha256=capture_sha,scope='VISIBLE_TABLE_TRANSCRIPTION_NOT_RAW_ORIGIN_BYTES')
    base={k:o[k] for k in ('race_id','name','venue','post_time','surface','distance','race_type','observed_at')}
    for k in ('course_type','course_variant','turn'):
        if o.get(k) is not None:
            req(safe_text(o[k]) and compact(o[k]) in compact(o['visible_heading']),'course condition not observed: '+k);base[k]=o[k]
    base.update(stage='REGISTRATION_UNNUMBERED' if o['stage']==STAGE else DRAW,sources=[source],result_fields_excluded=True,prediction_eligible=False,model_family='jra_'+o['surface'],history_basis='VISIBLE_CURRENT_CARD_RECENT_RUNS',capture_stage=o['stage'],capture_sha256=capture_sha,official_source_kind=o['capture_kind'],classification='FACT_ONLY_NOT_FORECAST')
    hs=[]
    for r in rows:
        if r['status']!='DECLARED':continue
        h={k:v for k,v in r.items() if k!='status'}
        if o['stage']==STAGE:h.update(number=None,frame=None)
        hs.append(h)
    base['horses']=hs;base['expected_count']=len(hs)
    if o['stage']==STAGE:
        base.update(date_observed=o['observed_at'],registered_count=len(hs),max_field_size=18)
        validate_registration(base)
    else:
        base['official_cancelled_numbers']=[r['number'] for r in rows if r['status']=='CANCELLED']
        base['official_cancelled_source']=source if base['official_cancelled_numbers'] else None
        base['official_cancelled_rows']=[{k:r.get(k) for k in ('number','frame','name','official_horse_id')} for r in rows if r['status']=='CANCELLED']
        validate(base)
    return base,diff
def compare_stage(staged,draw):
    """Compare independently observed identities. Never merge based on a name.
    Even an exact ID match attaches references only; the draw's own past rows
    remain authoritative. Optional history enhancement is a different stage.
    """
    if staged is None:return dict(status='NO_UNNUMBERED_CAPTURE',matched_id=[],name_only=[],unknown=[],absent=[],changes=[],history_transferred=0)
    req(staged['stage']=='REGISTRATION_UNNUMBERED' and staged['race_id']==draw['race_id'],'stage race mismatch')
    req(dt(staged['observed_at'])<=dt(draw['observed_at']),'stage captured after draw')
    a={h['name']:h for h in staged['horses']};b={h['name']:h for h in draw['horses']};matched=[];names=[];bad=[];changes=[]
    for name,h in b.items():
        old=a.get(name)
        if old is None:bad.append(dict(name=name,reason='NEW_NAME_IN_DRAW'));continue
        oldid,oid=old.get('official_horse_id'),h.get('official_horse_id')
        if oldid and oid:
            if oldid==oid:matched.append(name)
            else:bad.append(dict(name=name,reason='OFFICIAL_ID_CONFLICT'))
        else:names.append(name)
        for k in ('jockey','weight','sex','age','trainer'):
            if old.get(k)!=h.get(k):changes.append(dict(name=name,field=k,unnumbered=old.get(k),numbered=h.get(k)))
    return dict(status='IDENTITY_REVIEW_REQUIRED_FACT_ONLY' if bad else 'COMPARED_NO_HISTORY_TRANSFER',matched_id=matched,name_only=names,unknown=bad,absent=sorted(set(a)-set(b)),changes=changes,history_transferred=0)
def build(plan_path,capture_path,output,*,stage_capture_path=None,mode='LIVE_FACT',as_of=None):
    as_of=as_of or current_time();paths=list(map(Path,(plan_path,capture_path)));p,c=map(read,paths)
    input_paths={'plan':paths[0],'capture':paths[1]};inputs={k:sha(v.read_bytes()) for k,v in input_paths.items()}
    card,diff=normalize(c,p,as_of,inputs['capture'],mode=mode)
    staged=None
    if stage_capture_path is not None:
        sp=Path(stage_capture_path);input_paths['stage_capture']=sp;inputs['stage_capture']=sha(sp.read_bytes())
        staged,_=normalize(read(sp),p,as_of,inputs['stage_capture'],mode=mode)
        req(card['stage']==DRAW,'stage compare only for draw')
    compare=compare_stage(staged,card) if card['stage']==DRAW else None
    card['registration_binding_reference']=compare
    eligible=mode=='LIVE_FACT' and card['stage']==DRAW
    if mode=='SYNTHETIC_TEST' and card['stage']==DRAW:card['stage']='NUMBERED_SYNTHETIC_TEST'
    receipt=dict(schema='prism.jra_precard_gate/v1',classification='READY_FOR_FACT_ONLY_EDITORIAL_REVIEW' if eligible else ('UNNUMBERED_FACTS_ONLY' if mode=='LIVE_FACT' else mode+'_NOT_LIVE'),card_sha256=sha(raw(card)),input_sha256=inputs,changes_from_planned_programme=diff,stage_comparison=compare,active_count=len(card['horses']),cancelled_count=len(card.get('official_cancelled_numbers',[])),history_count=sum(len(h['past_runs']) for h in card['horses']),prediction_eligible=False,virtual_tickets_created=0,publication_authorized=False,live_fact_handoff_allowed=eligible)
    dest=Path(output).resolve()
    req(all(dest!=v.resolve() and dest not in v.resolve().parents and v.resolve().parent not in dest.parents for v in input_paths.values()),'disjoint input/output required')
    expected={'card.json':raw(card),'gate_receipt.json':raw(receipt)}
    if dest.exists():
        req(set(x.name for x in dest.iterdir())==set(expected) and all((dest/k).read_bytes()==v for k,v in expected.items()),'immutable output mismatch')
    else:
        dest.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as td:
            q=Path(td)/'stage';q.mkdir()
            for k,v in expected.items():(q/k).write_bytes(v)
            q.rename(dest)
    req(all(sha(input_paths[k].read_bytes())==v for k,v in inputs.items()),'source modified')
    return receipt
def run_fact(plan_path,capture_path,gate_output,fact_output,config,roster,*,stage_capture_path=None):
    receipt=build(plan_path,capture_path,gate_output,stage_capture_path=stage_capture_path)
    req(receipt['live_fact_handoff_allowed'],'numbered live capture required')
    from jra_fact_paper_v070 import run_live
    result=run_live(Path(gate_output)/'card.json',fact_output,config,roster)
    req(result['card_sha256']==receipt['card_sha256'] and not result['publication_authorized'] and result['predictions_created']==result['virtual_tickets_created']==0,'fact handoff mismatch')
    return result
def inventory(plan_path,unnumbered_dir=None,numbered_dir=None,*,as_of=None,mode='LIVE_FACT'):
    """Read-only batch progress. No missing race is silently dropped, and
    conflicting archives remain explicit rather than auto-selecting a version."""
    as_of=as_of or current_time();p=read(plan_path);entries,window=plan_check(p,as_of);found={k:{} for k in entries};errors=[]
    for folder,stage in ((unnumbered_dir,STAGE),(numbered_dir,DRAW)):
        if folder is None:continue
        for f in sorted(Path(folder).glob('*.json')):
            try:
                b=f.read_bytes();o=json.loads(b);req(o.get('stage')==stage,'wrong stage directory')
                card,diff=normalize(o,p,as_of,sha(b),mode=mode)
                rid=card['race_id'];found[rid].setdefault(stage,[]).append(dict(file=f.name,sha256=sha(b),active=len(card['horses']),cancelled=len(card.get('official_cancelled_numbers',[])),history_count=sum(len(h['past_runs']) for h in card['horses']),programme_changes=diff))
            except Exception as e:errors.append(dict(file=f.name,stage=stage,reason=f'{type(e).__name__}: {e}'))
    records=[]
    for k,r in entries.items():
        states={}
        for stage,gate in ((STAGE,p['unnumbered_release_not_before']),(DRAW,p['numbered_release_not_before'])):
            a=found[k].get(stage,[])
            states[stage]=dict(status='CONFLICT_SELECT_EXPLICITLY' if len(a)>1 else 'VALIDATED_CAPTURE' if len(a)==1 else 'WAITING_RELEASE_CONFIRMATION' if gate is None else 'WAITING_RELEASE' if as_of<dt(gate) else 'MISSING_CAPTURE',candidates=a)
        records.append(dict(race_id=k,venue=r['venue'],post_time=r['post_time'],stages=states))
    return dict(schema='prism.jra_capture_inventory/v1',plan_sha256=sha(Path(plan_path).read_bytes()),as_of=as_of.isoformat(),window=window,
                planned_count=len(entries),valid_unnumbered=sum(r['stages'][STAGE]['status']=='VALIDATED_CAPTURE' for r in records),
                valid_numbered=sum(r['stages'][DRAW]['status']=='VALIDATED_CAPTURE' for r in records),errors=errors,races=records,publication_authorized=False)
def template(plan_path,race_id,stage):
    """Unobserved template only. Filling actual source evidence is required."""
    p=read(plan_path);r=next((x for x in p['races'] if x['race_id']==race_id),None)
    req(r is not None and stage in (STAGE,DRAW),'race/stage template')
    return dict(schema=SCHEMA,capture_kind='UNOBSERVED_TEMPLATE',stage=stage,
                **{k:r[k] for k in ('race_id','name','venue','post_time','distance','surface','race_type')},
                observed_at=None,source_url=None,visible_heading=None,visible_table_text=None,visible_horse_links={},
                complete_table_observed=False,result_fields_excluded=False,observed_count=None,horses=[],
                note='予定表の値は下書き。公式出馬表を新たに観測し、全頭・日時・条件・原表示を転記、分類を確定。番号なしでは馬番・枠番を空欄のまま。')
def audit_legacy(reg_path,draw_path,as_of=None):
    """Archived legacy card had metadata not raw capture. Never upgrade it
    to live proof, and never use its user-image history to infer identity.
    """
    as_of=as_of or current_time();rp,dp=map(Path,(reg_path,draw_path));a,b=map(read,(rp,dp));validate_registration(a);validate(b)
    req(a['race_id']==b['race_id'] and dt(a['date_observed'])<=dt(b['observed_at'])<dt(b['post_time'])<=as_of,'archive timeline')
    req(any(_official_draw_source(s,b['race_id']) and re.fullmatch(r'[a-f0-9]{64}',s.get('sha256_html','')) for s in b['sources']),'archived draw metadata')
    names={h['name'] for h in a['horses']};draw={h['name'] for h in b['horses']}
    req(draw<=names and sorted(names-draw)==b['registration_binding']['excluded_registration_names'],'legacy roster mismatch')
    return dict(classification='LEGACY_ARCHIVE_METADATA_ONLY_NOT_NEW_LIVE',registered_count=len(names),numbered_count=len(draw),excluded=sorted(names-draw),source_metadata_only=True,registry_sha256=sha(rp.read_bytes()),draw_sha256=sha(dp.read_bytes()),identity_crosswalk_verified=False,forecast_or_ledger_created=False,publication_authorized=False)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',required=True);p.add_argument('--capture');p.add_argument('--stage-capture');p.add_argument('--output');p.add_argument('--fact-output');p.add_argument('--config');p.add_argument('--roster')
    p.add_argument('--inventory',action='store_true');p.add_argument('--unnumbered-dir');p.add_argument('--numbered-dir');p.add_argument('--template-race');p.add_argument('--template-stage',choices=(STAGE,DRAW))
    a=p.parse_args()
    if a.inventory:
        req(not a.capture and not a.template_race,'one mode');r=inventory(a.plan,a.unnumbered_dir,a.numbered_dir)
    elif a.template_race:
        req(a.template_stage is not None and not a.capture,'template stage required');r=template(a.plan,a.template_race,a.template_stage)
    elif not a.capture:
        _,r=plan_check(read(a.plan),current_time())
    elif a.fact_output:
        req(a.output and a.config and a.roster,'fact mode requires gate output, config, roster')
        z=run_fact(a.plan,a.capture,a.output,a.fact_output,a.config,a.roster,stage_capture_path=a.stage_capture);r={k:z[k] for k in ('classification','card_sha256','pdf_sha256','pages','publication_authorized')}
    else:req(a.output,'gate root required');r=build(a.plan,a.capture,a.output,stage_capture_path=a.stage_capture)
    print(json.dumps(r,ensure_ascii=False,indent=2))
