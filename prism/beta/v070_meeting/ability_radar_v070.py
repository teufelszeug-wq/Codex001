"""Six-axis observational race-card radar, no forecast, no calibrated ability.
No aggregation across axes; explicitly scoped five-run samples and nulls."""
from datetime import datetime,date
from pathlib import Path
from urllib.parse import urlparse
from statistics import median,mean
from collections import defaultdict
import argparse,hashlib,json,math,re
from render_raceday_v070 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader

AXES=('speed','distance','closing','early','course','consistency')
NAMES=('走破時計','距離実績','末脚時計','先行位置','コース実績','近走安定')
DESCRIPTIONS=(
    '同場・距離・馬場区分別の走破時計、出走馬資料内相対位置',
    '同じ芝ダートで今回距離以上四百メートル以内の着順百分位',
    '同場・距離・馬場区分別の上がり３Ｆ、出走馬資料内相対位置',
    '同場同距離の最初に記録されたコーナー位置百分位',
    '同場同距離同馬場種別の三着以内率',
    '同じ芝ダートの直近五走の上位半数率',
)
OFFICIAL={'www.keiba.go.jp','keiba.go.jp','sp.keiba.go.jp','www.jra.go.jp','jra.go.jp','sp.jra.jp','jra.jp','app.jra.jp','own.jra.jp'}
def require(x,msg):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def official(u):
    p=urlparse(u or '');return p.scheme=='https' and p.hostname in OFFICIAL
def time(s):
    if not isinstance(s,str):return None
    m=re.fullmatch(r'(?:(\d+):)?(\d{1,2}(?:\.\d+)?)',s.strip())
    if not m:return None
    v=int(m[1] or 0)*60+float(m[2]);return v if v>0 and (not m[1] or float(m[2])<60) else None
def frac(p,n):return 100*(n-p)/(n-1)
def groupkey(r):
    return tuple(r.get(k) for k in ('venue','distance','surface','turn','course_variant','course_type','going'))
def samecourse(r,c):
    if not all(r.get(k)==c.get(k) for k in ('venue','distance','surface')):return False
    # Explicit configuration must match; if unavailable, do not infer.
    return all(r.get(k)==c.get(k) for k in ('turn','course_variant','course_type'))
def fact(r):
    return {k:r.get(k) for k in ('date','venue','distance','surface','turn','course_variant','course_type','going','race','finish','field_size','time','agari','positions','source')}
def metric(vals,method,*,min_n=2):
    if len(vals)<min_n:return dict(value=None,n=len(vals),status='INSUFFICIENT_SAMPLE',method=method,evidence=[x[1] for x in vals])
    return dict(value=round(mean(x[0] for x in vals),1),n=len(vals),status='OBSERVED_DESCRIPTOR',method=method,evidence=[x[1] for x in vals])
def build(card):
    require(card.get('stage')=='NUMBERED_CONFIRMED' and card.get('result_fields_excluded'),'numbered frozen card required')
    forbidden={'results','result','finish_order','payout','winner','finish','result_time','actual_finish'}
    require(not set(card)&forbidden,'target results forbidden')
    post=datetime.fromisoformat(card['post_time']);require(post.utcoffset() is not None,'timezone')
    hs=sorted(card['horses'],key=lambda h:h['number'])
    require(2<=len(hs)<=18 and len(hs)==card['expected_count'] and len({h['number'] for h in hs})==len(hs) and len({h['name'] for h in hs})==len(hs),'field mismatch')
    require(card.get('race_type')=='flat' and card['surface'] in ('turf','dirt') and type(card['distance']) is int,'flat only')
    require(not set(card.get('official_cancelled_numbers',[]))&{h['number'] for h in hs},'cancelled')
    require(all(type(h['number'])==int and 1<=h['number']<=18 and type(h['frame'])==int and 1<=h['frame']<=8 and h['name'] for h in hs),'horse identity')
    provider='NAR' if '-NAR-' in card['race_id'] else 'JRA' if '-JRA-' in card['race_id'] else None
    require(provider,'unsupported provider')
    histories={};excluded=defaultdict(int);raw_groups={k:defaultdict(lambda:defaultdict(list)) for k in ('speed','closing')}
    for h in hs:
        require(not set(h)&forbidden,'target runner result')
        seen=set();prior=[]
        for r in h.get('past_runs',[]):
            dt=date.fromisoformat(r['date']);require(dt<post.date(),'future or target race')
            key=(r['date'],r.get('venue'),r.get('race'),r.get('distance'))
            require(key not in seen,'duplicate history');seen.add(key);prior.append(r)
        eligible=[]
        for r in sorted(prior,key=lambda z:z['date'],reverse=True)[:5]:
            if not official(r.get('source')):excluded['unverified_source']+=1;continue
            if r.get('race_type','flat')!='flat' or r.get('surface')!=card['surface']:excluded['other_surface_or_discipline']+=1;continue
            # If provider explicitly present, never mix JRA and NAR. For
            # otherwise official rows, JRA source domain is enough only for JRA.
            pr=r.get('provider')
            jra_venues={'札幌','函館','福島','新潟','東京','中山','中京','京都','阪神','小倉'}
            inferred_jra=pr is None and provider=='JRA' and r.get('venue') in jra_venues and urlparse(r['source']).hostname in (OFFICIAL-{'www.keiba.go.jp','keiba.go.jp','sp.keiba.go.jp'})
            if pr!=provider and not inferred_jra:
                excluded['other_or_unverified_provider']+=1;continue
            fs,fin=r.get('field_size'),r.get('finish')
            if type(fs)!=int or fs<2 or type(fin)!=int or not 1<=fin<=fs:
                excluded['nonfinish_or_missing_rank']+=1;continue
            if type(r.get('distance'))!=int or r['distance']<=0:excluded['missing_distance']+=1;continue
            eligible.append(r)
            if samecourse(r,card) and r.get('going') in ('良','稍重','重','不良'):
                for k,v in (('speed',time(r.get('time'))),('closing',r.get('agari'))):
                    valid=(type(v) in (int,float) and math.isfinite(v) and (8<=r['distance']/v<=24 if k=='speed' and v>0 else 25<=v<=70 if k=='closing' else False))
                    if valid:raw_groups[k][groupkey(r)][h['number']].append((v,fact(r)))
        histories[h['number']]=eligible
    scores={k:defaultdict(list) for k in raw_groups};group_meta=[]
    for k,groups in raw_groups.items():
        for g,by_horse in sorted(groups.items(),key=lambda q:str(q[0])):
            if len(by_horse)<3:
                group_meta.append(dict(axis=k,condition=list(g),horse_count=len(by_horse),status='INSUFFICIENT_COMPARISON_HORSES'));continue
            med={n:median(v[0] for v in rows) for n,rows in by_horse.items()}
            for n,v in med.items():
                others=[m for i,m in med.items() if i!=n]
                p=100*(sum(m>v for m in others)+.5*sum(m==v for m in others))/len(others)
                # Each underlying observation is retained, rating is group
                # median percentile repeated per underlying run (sample weight).
                for raw,ev in by_horse[n]:
                    scores[k][n].append((p,dict(**ev,raw_seconds=raw,group_median_seconds=v,comparison_horses=len(med),group_percentile=round(p,1))))
            group_meta.append(dict(axis=k,condition=list(g),horse_count=len(med),status='OBSERVED_GROUP',medians_seconds=med))
    rows=[]
    for h in hs:
        n=h['number'];rs=histories[n];dist=[];early=[];course=[];stable=[]
        for r in rs:
            f=frac(r['finish'],r['field_size']);e=fact(r)
            if card['distance']<=r['distance']<=card['distance']+400:dist.append((f,e))
            if samecourse(r,card):
                course.append((100 if r['finish']<=3 else 0,e))
                pos=r.get('positions') or []
                if pos and type(pos[0])==int and 1<=pos[0]<=r['field_size']:early.append((frac(pos[0],r['field_size']),e))
            stable.append((100 if r['finish']<=r['field_size']//2 else 0,e))
        values=dict(speed=metric(scores['speed'][n],DESCRIPTIONS[0]),distance=metric(dist,DESCRIPTIONS[1]),closing=metric(scores['closing'][n],DESCRIPTIONS[2]),early=metric(early,DESCRIPTIONS[3]),course=metric(course,DESCRIPTIONS[4]),consistency=metric(stable,DESCRIPTIONS[5]))
        rows.append(dict(number=n,name=h['name'],frame=h['frame'],raw_prior_count=len(h.get('past_runs',[])),eligible_prior_count=len(rs),axes=values))
    coverage={k:sum(r['axes'][k]['value'] is not None for r in rows) for k in AXES}
    return dict(schema='PRISM_OBSERVED_RADAR_v1',race_id=card['race_id'],classification='DESCRIPTIVE_NOT_ABILITY_OR_FORECAST',rows=rows,axis_names=dict(zip(AXES,NAMES)),coverage=coverage,group_meta=group_meta,excluded=dict(excluded),minimum_runs=2,minimum_comparison_horses=3,forecast_or_ledger_changed=False,limitations=['同条件時計は各馬の馬場別中央値を現出走馬資料内で相対化。別レース・クラス・時期・斤量の調整なし。','不明のＡＢコース・内外回りは補完しない。今回も同じ馬場になるとは仮定しない。','距離実績は適性・持久力の測定ではない。先行位置は加速力ではない。','別軸は異なる指標で、合計・面積・勝率を算出しない。欠損はゼロ値でない。'])
def draw_panel(p,row,x,y,w,h):
    # No filled polygon when even one axis is missing. Missing is never
    # plotted at centre. Adjacent observed spokes may be connected.
    cfg=p.cfg;frame=cfg['racecard']['frame_colors'][str(row['frame'])]
    p.box(x+w-95,y,x+w-11,y+58,fill=C(frame['bg']),outline=p.rule,width=2)
    p.horizontal(row['number'],x+w-53,y+8,37,74,48,True,C(frame['fg']),minsize=25)
    p.vertical(row['name'],x+w-53,y+78,42,h-95,73,True,minsize=27,label=f'horse_{row["number"]}')
    cx=x+(w-100)/2;cy=y+h/2;rad=min((w-100)*.28,(h-120)*.32)
    angle=[-math.pi/2+2*math.pi*i/6 for i in range(6)]
    def pt(i,v):return (cx+rad*v/100*math.cos(angle[i]),cy+rad*v/100*math.sin(angle[i]))
    for sc in (25,50,75,100):
        polygon=[pt(i,sc) for i in range(6)]
        for i in range(6):p.line(*polygon[i],*polygon[(i+1)%6],2,p.rule)
    for i in range(6):p.line(cx,cy,*pt(i,100),2,p.rule)
    vals=[row['axes'][k]['value'] for k in AXES]
    for i in range(6):
        nxt=(i+1)%6
        if vals[i] is not None and vals[nxt] is not None:p.line(*pt(i,vals[i]),*pt(nxt,vals[nxt]),9,p.teal)
    for i,k in enumerate(AXES):
        z=row['axes'][k];v=z['value']
        if v is not None:
            a,b=pt(i,v);p.d.ellipse((int(a-10),int(b-10),int(a+10),int(b+10)),fill=p.teal)
        a,b=pt(i,140)
        label=('時計','距離','末脚','先行','コース','安定')[i]+' '+('—' if v is None else f'{v:.0f}')+f'({z["n"]})'
        p.horizontal(label,a,b-16,34,218,44,True,p.rule if v is None else p.black,minsize=21,label=f'axis_{row["number"]}_{k}')
    p.line(x,y+h,x+w-5,y+h,2,p.rule)
def draw(card,report,cfg,part,rows,total_pages):
    p=Page(cfg);p.box(R-410,54,R,179,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('資料図解',L+35,55,26,140,50,minsize=20)
    p.vertical(f'第{part}面',L+110,55,24,140,52,minsize=20)
    p.line(L,210,R,210,7,p.black)
    p.vertical('六角形で見る近走',R-85,248,72,1170,135,True,p.red,True)
    p.vertical(card['venue']+str(int(card['race_id'].split('-')[-1]))+'Ｒ',R-235,248,46,480,90,True,p.teal,minsize=27)
    p.vertical(card['name'],R-235,760,36,1030,90,True,minsize=22)
    p.horizontal(card['post_time'][:10].replace('-','/'),R-230,1860,34,350,60,True,minsize=22)
    p.vertical('参考指標・能力値ではない',R-100,1900,48,1140,95,True,p.teal,True,minsize=32)
    p.vertical('図の見方',R-90,3050,53,420,95,True,p.black)
    p.article('時計・末脚は観測時計の相対位置。距離・先行は順位の百分位。コース・安定は実績の割合。括弧は根拠走数。横棒は未評価。',R-155,R-355,3480,4350,36,minsize=26)
    xl=L+10;xr=R-375;cols=2 if len(rows)<=6 else 3;cw=(xr-xl)/cols;top=280;rh=min(1380,4050/math.ceil(len(rows)/cols))
    for j,row in enumerate(rows):
        col=j%cols;rr=j//cols;x=xr-(col+1)*cw;y=top+rr*rh
        draw_panel(p,row,x+12,y,cw-24,rh-36)
    p.line(L,4400,R,4400,6,p.black)
    p.article('五走以内の確認済み平地実戦を使用。時計は同場、同距離、馬場区分別に今の出走馬資料内で比較。別級や斤量は未補正。距離とコースの数字は過去の実績であり、スタミナ測定ではない。二走未満は未評価、時計は比較馬三頭以上。合算や勝率ではない。',R-30,L+25,4440,H-125,39,minsize=30)
    p.horizontal('出典：凍結済み公式出馬表の近走記録。発行済み予想を変更しない。',W/2,H-70,29,W-150,50,minsize=20)
    return p
def check_frozen(raw,sr):
    card,snap=map(json.loads,(raw,sr))
    saved=datetime.fromisoformat(snap['saved_at']);post=datetime.fromisoformat(card['post_time'])
    require(saved.utcoffset() is not None and post.utcoffset() is not None and snap['card_sha256']==sha(raw) and snap['post']==card['post_time'] and saved<post,'frozen mismatch')
    sources=[z for z in card.get('sources',[]) if official(z.get('url')) and isinstance(z.get('sha256'),str) and re.fullmatch(r'[0-9a-f]{64}',z['sha256']) and z.get('observed_at')]
    require(sources,'official source capture metadata missing')
    for z in sources:
        observed=datetime.fromisoformat(z['observed_at'])
        require(observed.utcoffset() is not None and observed<=saved,'official source later than freeze')
    return card,snap
def render(card_path,snapshot_path,config,output):
    card_path,snapshot_path,config,output=map(Path,(card_path,snapshot_path,config,output))
    receipt=output.with_suffix('.receipt.json');require(not output.exists() and not receipt.exists(),'new output required')
    raw,sr,cr=map(Path.read_bytes,(card_path,snapshot_path,config));card,snap=check_frozen(raw,sr);cfg=json.loads(cr)
    require(cfg['page']['writing_mode']=='vertical-rl' and cfg['color_space']['model']=='CMYK','layout')
    report=build(card);rows=report['rows'];chunks=[rows[i:i+12] for i in range(0,len(rows),12)]
    from pypdf import PdfWriter
    writer=PdfWriter();audit=[]
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for i,rs in enumerate(chunks,1):
            p=draw(card,report,cfg,i,rs,len(chunks))
            require(all(0<=q['bbox'][0]<q['bbox'][2]<=W and 0<=q['bbox'][1]<q['bbox'][3]<=H for q in p.audit),'out of page')
            for j,a in enumerate(p.audit):
                for b in p.audit[j+1:]:
                    x1,y1,x2,y2=a['bbox'];u1,v1,u2,v2=b['bbox']
                    require(min(x2,u2)<=max(x1,u1) or min(y2,v2)<=max(y1,v1),'text overlap '+a['text']+' / '+b['text'])
            path=Path(d)/f'{i}.pdf';save_cmyk_pdf(p.im,path);writer.append(path);audit.extend(dict(page=i,**q) for q in p.audit)
        with output.open('xb') as f:writer.write(f)
    pages=PdfReader(output).pages;require(len(pages)==len(chunks),'page count')
    for pg in pages:
        im=pg['/Resources']['/XObject']['/Im0'];require(str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H),'CMYK mismatch')
    require((raw,sr,cr)==tuple(map(Path.read_bytes,(card_path,snapshot_path,config))),'source changed')
    report.update(classification='PRIVATE_DESCRIPTIVE_PROOF_NOT_PUBLISHED',card_sha256=sha(raw),snapshot_sha256=sha(sr),config_sha256=sha(cr),pdf_sha256=sha(output.read_bytes()),pages=len(pages),dpi=300,text_bounds=audit)
    with receipt.open('x') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for a in ('card','snapshot','config','output'):p.add_argument('--'+a,required=True)
    a=p.parse_args();r=render(a.card,a.snapshot,a.config,a.output);print(r['pdf_sha256'],r['coverage'],r['pages'],len(r['text_bounds']))
