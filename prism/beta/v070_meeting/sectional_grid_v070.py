"""Last-600m observed-time chart for a frozen official card, not a prediction.
Only comparable venue/distance/surface are plotted; going and dates are explicit.
Different conditions and missing clocks are not filled or ranked.
"""
import argparse,hashlib,json,math
from datetime import date,datetime
from pathlib import Path
from render_raceday_v070 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader
from course_record_grid_v070 import draw_names
def require(x,msg):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def build(card):
    require(card.get('stage')=='NUMBERED_CONFIRMED' and card.get('result_fields_excluded'),'numbered frozen card required')
    require(not (set(card)&{'results','result','finish_order','payout','winner'}),'target result field')
    day=date.fromisoformat(card['post_time'][:10]);hs=sorted(card['horses'],key=lambda q:q['number'])
    require(2<=len(hs)<=18 and len(hs)==card['expected_count'] and len({h['number'] for h in hs})==len(hs),'field mismatch')
    require(not set(card.get('official_cancelled_numbers',[]))&{h['number'] for h in hs},'cancelled')
    rows=[]
    for h in hs:
        require(h['name'] and type(h['frame'])==int and 1<=h['frame']<=8,'identity')
        prior=h.get('past_runs',[]);seen=set();eligible=[]
        for x in prior:
            dt=date.fromisoformat(x['date']);require(dt<day,'future or target date')
            key=(x['date'],x.get('venue'),x.get('distance'),x.get('race'))
            require(key not in seen,'duplicate past race');seen.add(key)
            if x.get('race_type','flat')=='flat':eligible.append(x)
        selected=sorted(eligible,key=lambda x:x['date'],reverse=True)[:5];data=[]
        for x in selected:
            same=all(x.get(k)==card.get(k) for k in ('venue','distance','surface'))
            v=x.get('agari');valid=type(v) in (float,int) and math.isfinite(v) and 25<=v<=70
            if not same:status='OTHER_CONDITION'
            elif not x.get('finish') or not valid:status='UNAVAILABLE'
            else:status='OBSERVED'
            data.append(dict(date=x['date'],venue=x.get('venue'),distance=x.get('distance'),surface=x.get('surface'),going=x.get('going'),race=x.get('race'),agari=round(v,1) if status=='OBSERVED' else None,status=status,source=x.get('source')))
            require(status!='OBSERVED' or bool(x.get('source')),'clock missing source')
        rows.append(dict(number=h['number'],frame=h['frame'],name=h['name'],jockey=h.get('jockey'),runs=data))
    allv=[z['agari'] for h in rows for z in h['runs'] if z['status']=='OBSERVED']
    # Chart common rounded absolute time scale; not relative rating.
    lo=max(0,math.floor(min(allv))-1) if allv else None
    hi=math.ceil(max(allv))+1 if allv else None
    return rows,dict(min_seconds=lo,max_seconds=hi,observed=len(allv),other=sum(z['status']=='OTHER_CONDITION' for r in rows for z in r['runs']),unknown=sum(z['status']=='UNAVAILABLE' for r in rows for z in r['runs']))
def draw_section(p,rows,scale,xleft,xright,top,bottom):
    cw=(xright-xleft)/len(rows);rh=(bottom-top)/5
    require(rh>=350 and cw>=130,'chart too small')
    for j,r in enumerate(rows):
        x=xright-(j+.5)*cw;left=x-cw/2
        for i in range(5):
            y=top+rh*i; q=r['runs'][i] if i<len(r['runs']) else None
            p.line(left,y,left+cw,y,2,p.rule)
            if q is None:
                p.vertical('資料なし',x,y+60,31,rh-65,cw-12,minsize=20)
                continue
            p.horizontal(q['date'].replace('-','/'),x,y+12,29,cw-8,42,True,minsize=18,label=f"date_{r['number']}_{i}")
            if q['status']=='OBSERVED':
                p.horizontal(f"{q['agari']:.1f}秒",x,y+60,40,cw-8,50,True,minsize=20,label=f"clock_{r['number']}_{i}")
                p.vertical(q['going'] or '馬場未確認',x,y+118,31,135,cw-10,minsize=20,label=f"going_{r['number']}_{i}")
                # A dot on a uniform absolute seconds axis (fast at top).
                yt=y+270;yb=y+rh-28
                pos=yt+(yb-yt)*(q['agari']-scale['min_seconds'])/(scale['max_seconds']-scale['min_seconds'])
                p.line(x,yt,x,yb,4,p.rule)
                p.d.ellipse((int(x-14),int(pos-14),int(x+14),int(pos+14)),fill=p.teal)
            elif q['status']=='OTHER_CONDITION':
                p.vertical('条件違い',x,y+73,34,150,cw-12,True,p.rule,minsize=22)
                p.vertical(q['venue'] or '場未確認',x,y+250,29,144,cw-12,minsize=20)
                p.horizontal(str(q['distance'] or '—')+'m',x,y+rh-70,26,cw-10,42,minsize=18)
            else:p.vertical('時計未確認',x,y+80,35,rh-100,cw-10,True,p.rule,minsize=22)
        p.line(left,top,left,bottom,2,p.rule)
    p.line(xleft,bottom,xright,bottom,5,p.black)
def draw(card,rows,scale,cfg):
    p=Page(cfg);xl=L+8;xr=R-365
    p.box(R-410,54,R,180,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('紙面試作',L+40,54,25,140,50,minsize=22)
    p.line(L,208,R,208,8,p.black)
    p.vertical('末脚の六百メートル',R-90,248,80,1150,140,True,p.red,True)
    p.vertical(card['venue']+str(int(card['race_id'].split('-')[-1]))+'Ｒ',R-230,250,51,600,100,True,p.teal)
    p.vertical(str(card['distance'])+'ｍ'+('ダート' if card['surface']=='dirt' else '芝'),R-230,710,40,500,100,True)
    p.vertical(card['name'],R-310,250,36,950,60,True,minsize=22)
    p.horizontal(card['post_time'][:10].replace('-','/'),R-205,1305,34,320,50,True,minsize=22)
    draw_names(p,rows,xl,xr,245,1120)
    p.line(L,1390,R,1390,6,p.black)
    t,b=1410,4130
    draw_section(p,rows,scale,xl,xr,t,b)
    for i in range(5):
        y=t+i*(b-t)/5
        p.vertical(('前走','二走前','三走前','四走前','五走前')[i],R-91,y+20,44,235,90,True,p.teal)
        if scale['observed']:
            p.horizontal(str(scale['min_seconds'])+'秒',R-220,y+270,33,175,40,True,minsize=24)
            p.horizontal(str(scale['max_seconds'])+'秒',R-220,y+(b-t)/5-55,33,175,40,True,minsize=24)
    p.line(L,4160,R,4160,6,p.black)
    p.vertical('読み方',R-70,4210,66,500,105,True,p.teal,True)
    guide=f'直近の平地五走のうち、今回と同じ競馬場・距離・芝ダートで記録された、最後の六百メートルの時計を共通目盛りに表示。上ほど短い時計だが、馬場、展開、斤量、走破距離や相手が異なれば単純に能力差とは言えない。異条件・欠損は点を置かず、日時と馬場を明記した。実測{scale["observed"]}件。予想や個別区間ラップではない。'
    p.article(guide,R-180,L+35,4210,H-160,45,minsize=32)
    p.horizontal('出典：凍結済み公式出馬表の過去走・上がり３Ｆ。発行済み予想は変更しない。',W/2,H-80,31,W-140,62,minsize=22)
    return p
def render(card_path,snapshot_path,output,config):
    card_path,snapshot_path,output,config=map(Path,(card_path,snapshot_path,output,config))
    receipt=output.with_suffix('.receipt.json');require(not output.exists() and not receipt.exists(),'new output required')
    raw,sr,cr=map(Path.read_bytes,(card_path,snapshot_path,config));card,snap,cfg=map(json.loads,(raw,sr,cr))
    require(snap['card_sha256']==sha(raw) and snap['post']==card['post_time'] and datetime.fromisoformat(snap['saved_at'])<datetime.fromisoformat(card['post_time']),'frozen mismatch')
    rows,scale=build(card);p=draw(card,rows,scale,cfg)
    require(all(0<=q['bbox'][0]<q['bbox'][2]<=W and 0<=q['bbox'][1]<q['bbox'][3]<=H for q in p.audit),'out of page')
    save_cmyk_pdf(p.im,output);pages=PdfReader(output).pages;im=pages[0]['/Resources']['/XObject']['/Im0']
    require(len(pages)==1 and str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H),'CMYK mismatch')
    require(raw==card_path.read_bytes() and sr==snapshot_path.read_bytes() and cr==config.read_bytes(),'source changed')
    o=dict(schema='prism.sectional_grid/v1',classification='PRIVATE_PROOF_NOT_PUBLISHED',card_sha256=sha(raw),snapshot_sha256=sha(sr),config_sha256=sha(cr),pdf_sha256=sha(output.read_bytes()),rows=rows,scale=scale,text_bounds=p.audit,pages=1,dpi=300,forecast_or_ledger_changed=False)
    receipt.write_text(json.dumps(o,ensure_ascii=False,indent=2)+'\n');return o
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for a in ('card','snapshot','output','config'):p.add_argument('--'+a,required=True)
    a=p.parse_args();r=render(a.card,a.snapshot,a.output,a.config);print(r['pdf_sha256'],r['scale'],len(r['text_bounds']))
