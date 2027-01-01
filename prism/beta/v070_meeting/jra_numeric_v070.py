"""Independent JRA numerical *reference* baseline; no market/odds, bets or probability.
Does not change or authorize an edition. The current card gate remains fact-only.
A retrospective entry reconstructed from results is not a pre-off forecast.
"""
from __future__ import annotations
from pathlib import Path
from datetime import date,datetime,timezone,timedelta
from fractions import Fraction
from hashlib import sha256
import re,json,argparse,tempfile
from urllib.parse import urlparse,parse_qs

JST=timezone(timedelta(hours=9))
VENUES={'NAKAYAMA':'中山','KYOTO':'京都','TOKYO':'東京','HANSHIN':'阪神','CHUKYO':'中京','KOKURA':'小倉','NIIGATA':'新潟','FUKUSHIMA':'福島','SAPPORO':'札幌','HAKODATE':'函館'}
VERSION='JRA_FORM_REFERENCE_v1'
ARCHIVE='RESULT_DERIVED_FIELD_HISTORICAL_PROFILE_REPLAY_ONLY'
TARGET_FIELDS={'result','results','finish','winner','odds','popularity','actual_finish','time','agari','video_ability','workout_index','rating','pre_rating','speed_mean3','speed_last','prediction','forecast','ledger','bets','tickets','payout','refund'}
PAST_KEYS={'date','venue','race','distance','surface','race_type','field_size','finish','status','time','going','grade','positions','agari','jockey','weight','source'}
HORSE_KEYS={'name','number','frame','age','sex','official_horse_id','official_horse_url','source_profile','past_runs','jockey','weight','trainer','color','history_capture_note','pedigree','observed_partial_pedigree'}
ARCHIVE_KEYS={'race_id','name','venue','post_time','distance','surface','stage','race_type','sources','observed_at','source_classification','horses','replay_exclusions','expected_count'}
MODEL_FIELDS={'race_id','name','venue','post_time','distance','surface','stage','race_type','sources','observed_at','horses','expected_count','course_type','course_variant','turn','result_fields_excluded','prediction_eligible','model_family','history_basis','capture_stage','capture_sha256','official_source_kind','classification','official_cancelled_numbers','official_cancelled_source','official_cancelled_rows','registration_binding_reference'}

def req(v,msg):
    if not v:raise ValueError(msg)
def raw(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False).encode()
def digest(v):return sha256(raw(v)).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def dt(v):
    d=datetime.fromisoformat(v);req(d.utcoffset() is not None,'timezone absent');return d
def valid_hash(v):return isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) is not None
def official(u):
    p=urlparse(u or '');return p.scheme=='https' and p.hostname in ('jra.go.jp','www.jra.go.jp','jra.jp','sp.jra.jp','app.jra.jp','own.jra.jp')
def official_horse(u,oid):
    if not official(u) or not re.fullmatch(r'JRA:\d{10}',oid or ''):return False
    p=urlparse(u);a=parse_qs(p.query).get('CNAME',[])
    return p.path=='/JRADB/accessU.html' and len(a)==1 and re.fullmatch(r'(?:pw|sj|sw)\d{2}[du][du][de](?:00|10)'+oid[4:]+r'/[0-9A-Fa-f]{2}',a[0]) is not None
def key_period(r):return (r['date'],r.get('venue'),r.get('race'))
def rank_quantile(r):return Fraction(r['field_size']-r['finish'],r['field_size']-1)

def _validate(card,mode,at):
    req(mode in ('ARCHIVE','LIVE_GATE','SYNTHETIC_TEST'),'mode')
    arc=mode=='ARCHIVE'
    req(not set(card)-(ARCHIVE_KEYS if arc else MODEL_FIELDS),'unsupported card data')
    req(not(set(card)&TARGET_FIELDS),'target outcome field')
    if arc:
        req(card.get('source_classification')==ARCHIVE and card.get('stage')=='NUMBERED_CONFIRMED','retrospective classification')
    else:
        req(card.get('classification')=='FACT_ONLY_NOT_FORECAST' and card.get('prediction_eligible') is False and card.get('result_fields_excluded') is True,'fact-only gateway')
        req(card.get('stage')=='NUMBERED_CONFIRMED','numbered confirmed card only')
        req(card.get('official_source_kind')==('SYNTHETIC_TEST' if mode=='SYNTHETIC_TEST' else 'OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION'),'official captured stage only')
        req(valid_hash(card.get('capture_sha256')),'capture SHA absent')
    post=dt(card['post_time']);observed=dt(card['observed_at']);day=post.astimezone(JST).date()
    req(observed<=at,'future observation')
    req((observed>=post and at>=post) if arc else (observed<=at<post),'archive/live chronology')
    m=re.fullmatch(r'(\d{8})-JRA-([A-Z]+)-(\d{2})',card['race_id'])
    req(m and m[1]==day.strftime('%Y%m%d') and VENUES.get(m[2])==card['venue'] and 1<=int(m[3])<=12,'JRA event identity')
    req(card['race_type']=='flat' and card['surface'] in ('turf','dirt') and type(card['distance']) is int and 600<=card['distance']<=5000,'flat JRA only')
    srcs=card.get('sources',[]);req(srcs and all(official(s.get('url')) and valid_hash(s.get('sha256')) and dt(s['observed_at'])<=at for s in srcs),'official evidence references')
    if not arc:
        req(all(dt(s['observed_at'])<post for s in srcs),'post-off source')
    urls={s['url']:s for s in srcs}
    if arc:
        p=urlparse(srcs[0]['url']);q=parse_qs(p.query).get('CNAME',[])
        req(p.path=='/JRADB/accessS.html' and len(q)==1 and m[1] in q[0],'archive result locator')
    hs=card['horses']
    req(type(card['expected_count']) is int and isinstance(hs,list) and 2<=len(hs)<=18 and len(hs)==card['expected_count'],'field count')
    nums=[h.get('number') for h in hs];cancel=card.get('official_cancelled_numbers',[])
    req(all(type(n) is int for n in nums+cancel) and len(set(nums+cancel))==len(nums+cancel) and sorted(nums+cancel)==list(range(1,len(nums)+len(cancel)+1)),'complete declared/cancelled number coverage')
    req(len({h.get('name') for h in hs})==len(hs) and all(isinstance(h.get('name'),str) and h['name'].strip() for h in hs),'unique names')
    ids=[h.get('official_horse_id') for h in hs if h.get('official_horse_id') is not None]
    req(len(set(ids))==len(ids),'duplicate ID')
    for h in hs:
        req(not set(h)-HORSE_KEYS and not set(h)&TARGET_FIELDS,'unsupported runner data')
        req(type(h['frame']) is int and 1<=h['frame']<=8,'frame')
        oid=h.get('official_horse_id')
        if oid:
            u=h.get('source_profile') if arc else h.get('official_horse_url')
            req(official_horse(u,oid),'ID/official URL mismatch')
            if arc:req(u in urls,'missing official profile evidence')
        else:req(not arc,'archive identity required')
        seen=set()
        for r in h.get('past_runs',[]):
            req(not set(r)-PAST_KEYS,'unsupported prior data')
            d=date.fromisoformat(r['date'])
            req(d<day and (arc or d<=observed.astimezone(JST).date()),'future/target-day history')
            k=key_period(r);req(k not in seen,'duplicate prior');seen.add(k)
            req(r.get('source') in urls and (not arc or r['source']==h['source_profile']),'unbound history source')
            f,n=r.get('finish'),r.get('field_size')
            req(f is None or (type(f) is int and type(n) is int and 1<=f<=n<=30),'invalid rank')
            req(r.get('distance') is None or type(r.get('distance')) is int and 400<=r['distance']<=8000,'invalid distance')
    return day

def _eligible(r,surface,dist,near):
    # Host identity and surface are independent. NAR records visible on a JRA
    # profile are not silently pooled with JRA track results. International and
    # jump histories are also excluded. DNFs and missing ranks are not wins.
    return (r.get('venue') in VENUES.values() and r.get('surface')==surface and
            r.get('race_type','flat')=='flat' and r.get('status') not in ('DNF','中止','取消','除外','失格') and
            type(r.get('field_size')) is int and r['field_size']>=2 and
            type(r.get('finish')) is int and type(r.get('distance')) is int and
            (not near or abs(r['distance']-dist)<=200))

def model(card,mode,at):
    """Call the actual live entry point run_live; do not pass made-up live cards.
    This pure evaluator is also used for retrospective proof and contract tests.
    """
    day=_validate(card,mode,at)
    views={}
    for name,near in (('same_surface_form',False),('same_surface_near_distance_form',True)):
        rows=[];exact={}
        for h in sorted(card['horses'],key=lambda x:x['number']):
            # Restrict all modes to the same last-five visible historical
            # opportunity set, before condition filtering, then max three.
            hist=sorted(h.get('past_runs',[]),key=key_period,reverse=True)[:5]
            chosen=[r for r in hist if _eligible(r,card['surface'],card['distance'],near)][:3] if h.get('official_horse_id') else []
            base=dict(number=h['number'],name=h['name'],official_horse_id=h.get('official_horse_id'),history_window_count=len(hist),sample_count=len(chosen),score=None,evidence=[],support='NONE',reason=None)
            if not chosen:
                base['reason']='IDENTITY_UNVERIFIED' if not h.get('official_horse_id') else 'NO_COMPARABLE_PRIOR_RESULT'
            else:
                w=[3,2,1][:len(chosen)];value=sum((rank_quantile(r)*a for r,a in zip(chosen,w)),Fraction())/sum(w)
                exact[h['number']]=value
                base.update(score=round(float(value)*100,4),score_fraction=str(value),support='ONE_RUN_LOW_SUPPORT' if len(chosen)==1 else 'TWO_OR_THREE_RUNS',reason='OBSERVED_FINISH_PERCENTILE_NOT_SPEED_OR_WIN_PROBABILITY',evidence=[dict(date=r['date'],venue=r['venue'],race=r['race'],surface=r['surface'],distance=r['distance'],field_size=r['field_size'],finish=r['finish'],recency_weight=a,source=r['source']) for r,a in zip(chosen,w)])
            rows.append(base)
        if len(exact)<len(rows):
            status='PARTIAL_FORM_ONLY' if exact else 'HOLD_NO_COMPARABLE_FORM'
            ranking=[]
        elif len(set(exact.values()))<2:
            status='HOLD_ALL_TIED';ranking=[]
        else:
            status='COMPLETE_UNCALIBRATED_REFERENCE'
            # Exact fractions maintain honest ties; tie group order never
            # depends on their saddlecloth. rank ranges are explicit.
            ranking=[]
            for score in sorted(set(exact.values()),reverse=True):
                ns=sorted(n for n,x in exact.items() if x==score)
                rank_from=1+sum(len(r['numbers']) for r in ranking)
                ranking.append(dict(rank_from=rank_from,rank_to=rank_from+len(ns)-1,numbers=ns,score=round(float(score)*100,4)))
        views[name]=dict(status=status,rows=rows,covered=len(exact),field=len(rows),ranking_tie_groups=ranking,low_support=sum(r['support']=='ONE_RUN_LOW_SUPPORT' for r in rows))
    # More specific view first; no manufactured cross-model aggregate.
    preferred=next((k for k in ('same_surface_near_distance_form','same_surface_form') if views[k]['status']=='COMPLETE_UNCALIBRATED_REFERENCE'),None)
    return dict(schema='prism.jra_numeric_reference/v1',version=VERSION,race_id=card['race_id'],classification={'ARCHIVE':'RETROSPECTIVE_RESULT_DERIVED_REFERENCE_ONLY','LIVE_GATE':'LIVE_UNCALIBRATED_REFERENCE_EDITORIAL_REVIEW_ONLY','SYNTHETIC_TEST':'SYNTHETIC_REFERENCE_TEST_ONLY'}[mode],card_digest=digest(card),race_date=day.isoformat(),surface=card['surface'],distance=card['distance'],views=views,preferred_view=preferred,calibration='NOT_CALIBRATED',win_probability=None,expected_value=None,tickets=[],actual_purchase=False,publication_authorized=False,formal_forecast=False,limitations=['近5走の枠内、JRA平地同芝/ダートの近3走着順百分位を3:2:1で比較','距離別は±200mの観測のみ、適性の保証ではない','格・馬場差・コース設定・斤量・騎手・調教・映像・速度を未補正','全頭比較可能でない時は順位なし、同点を同順位群で保持','結果由来アーカイブは真の発走前予想ではない'] if mode=='ARCHIVE' else ['近5走の枠内、JRA平地の同芝/ダート近3走着順百分位','距離別は±200m観測のみ','格・馬場差・コース設定・斤量・騎手・調教・映像・速度未補正','全頭比較不可なら順位なし。未校正の参考、勝率・期待値・買い目なし'])

def write_once(out,report):
    p=Path(out);data=raw(report)
    if p.exists():req(p.read_bytes()==data,'immutable reference differs')
    else:
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:f.write(data)
    return report
def run_live(plan_path,capture_path,output,*,stage_capture_path=None):
    """Independently run candidate14 gate on visible source; reference only."""
    from jra_precard_gate_v070 import normalize,compare_stage,DRAW,current_time
    at=current_time();plan=read(plan_path);p=Path(capture_path);a=p.read_bytes();c=read(p)
    card,diff=normalize(c,plan,at,sha256(a).hexdigest(),mode='LIVE_FACT')
    req(card['stage']==DRAW,'numberless card cannot produce numerical reference')
    old=None
    if stage_capture_path:
        q=Path(stage_capture_path);old,_=normalize(read(q),plan,at,sha256(q.read_bytes()).hexdigest(),mode='LIVE_FACT')
    b=compare_stage(old,card);card['registration_binding_reference']=b
    req(b['status']!='IDENTITY_REVIEW_REQUIRED_FACT_ONLY','identity conflict: fact paper remains available')
    r=model(card,'LIVE_GATE',at)
    r['capture_sha256']=sha256(a).hexdigest();r['plan_sha256']=sha256(Path(plan_path).read_bytes()).hexdigest();r['conditions_change']=diff
    req(p.read_bytes()==a,'capture changed')
    for q in [plan_path,capture_path,stage_capture_path]:
        if q:req(Path(output).resolve()!=Path(q).resolve(),'refuse input overwrite')
    return write_once(output,r)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--plan',required=True,type=Path);p.add_argument('--capture',required=True,type=Path);p.add_argument('--stage-capture',type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    print(json.dumps({k:v for k,v in run_live(a.plan,a.capture,a.output,stage_capture_path=a.stage_capture).items() if k!='views'},ensure_ascii=False))
