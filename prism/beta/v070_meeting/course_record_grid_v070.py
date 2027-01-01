"""Reader-facing condition record infographic from a frozen official card.
No probability or prediction is generated. Zero observations and unknowns are
distinct. Reports official-card aggregates only, not an inferred course layout.
Optional draw_section can be used on a general-race page as an analysis panel.
"""
import argparse, hashlib, json
from pathlib import Path
from datetime import datetime
from render_raceday_v070 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parent.parent
FIELDS=('course','distance_record','official_current_pair_record')
LABELS=('当地成績','当地同距離','今回騎手との成績')
def sha(b):return hashlib.sha256(b).hexdigest()
def require(x,msg):
    if not x:raise ValueError(msg)
def as_record(v,verified):
    if not verified or v is None:return dict(status='UNKNOWN',counts=None,total=None)
    require(type(v)==list and len(v)==4 and all(type(x)==int and x>=0 for x in v),'invalid condition-record counts')
    return dict(status='KNOWN' if sum(v)>0 else 'ZERO',counts=v,total=sum(v))
def card_records(card):
    require(card.get('stage')=='NUMBERED_CONFIRMED' and card.get('result_fields_excluded') in (True,['target results','target post-race fields']),'numbered preoff card required')
    require(not (set(card)&{'results','result','finish_order','payout','winner'}),'result field in card')
    hs=sorted(card['horses'],key=lambda h:h['number'])
    require(2<=len(hs)<=18 and len(hs)==card['expected_count'] and len({h['number'] for h in hs})==len(hs),'invalid field')
    require(not set(card.get('official_cancelled_numbers',[])) & {h['number'] for h in hs},'cancelled runner in record grid')
    out=[]
    for h in hs:
        require(h['name'] and type(h['number'])==int and type(h['frame'])==int and 1<=h['frame']<=8,'invalid runner identity')
        official=h.get('course_record_basis')=='OFFICIAL_CURRENT_CARD'
        records={k:as_record(h.get(k),official) for k in FIELDS}
        # Aggregate distance record must be a subset of the venue record if both known.
        c,d=records['course'],records['distance_record']
        if c['counts'] is not None and d['counts'] is not None:
            require(all(a>=b for a,b in zip(c['counts'],d['counts'])),'distance record exceeds course record')
        out.append(dict(number=h['number'],frame=h['frame'],name=h['name'],jockey=h.get('jockey'),records=records,record_basis=h.get('course_record_basis')))
    return out
def proportions(counts,length):
    require(sum(counts)>0 and length>0,'zero record has no proportions')
    # Cumulative edges avoid gaps; the final edge equals length exactly.
    s=sum(counts);return [round(length*sum(counts[:i])/s) for i in range(5)]
def draw_names(page,rows,xleft,xright,y,h):
    p=page;cw=(xright-xleft)/len(rows);rc=p.cfg['racecard']
    for i,row in enumerate(rows):
        x=xright-(i+.5)*cw;left=x-cw/2;right=x+cw/2;fc=rc['frame_colors'][str(row['frame'])]
        p.box(left,y,right,y+74,fill=C(fc['bg']));p.horizontal(str(row['frame'])+'枠',x,y+8,32,cw-8,57,True,C(fc['fg']),minsize=20)
        p.horizontal(row['number'],x,y+88,46,cw-10,64,True,minsize=24)
        p.vertical(row['name'],x,y+166,60,h-540,cw-15,True,minsize=30,label=f"record_horse_{row['number']}")
        p.line(left+8,y+h-343,right-8,y+h-343,2,p.rule)
        p.vertical(row['jockey'] or '騎手未確認',x,y+h-314,40,285,cw-15,False,p.teal,minsize=24,label=f"record_jockey_{row['number']}")
        p.line(left,y,left,y+h,2,p.rule)
    p.line(xleft,y+h,xright,y+h,5,p.black)
def draw_section(p,rows,field,xleft,xright,top,height,heading=True):
    """Draw a reusable newspaper strip (existing Page; no source inference).
    Column order: right to left, chart shows proportions; numbers give actual counts.
    """
    cw=(xright-xleft)/len(rows);rc=p.cfg['racecard']
    colors=[C([0,67,55,0]),C([75,30,0,0]),C([64,0,63,10]),C([0,0,0,33])]
    # Each block's color is paired with ordered digits and explicit sample size.
    palette=[C(rc['finish_colors'][str(i)]['fg']) for i in (1,2,3)]+[p.black]
    chart_h=height-205;yy=top+20
    require(chart_h>=100 and cw>=100,'record grid too small')
    for i,row in enumerate(rows):
        rec=row['records'][field]; x=xright-(i+.5)*cw;left=x-cw/2;right=x+cw/2
        if heading:p.horizontal(row['number'],x,top+4,32,cw-10,38,True,minsize=20)
        y=yy+35 if heading else yy
        barw=min(72,cw*.42);barleft=x-barw/2;barright=x+barw/2
        if rec['status']=='KNOWN':
            e=proportions(rec['counts'],chart_h-40)
            for k in range(4):
                if e[k+1]>e[k]:p.box(barleft,y+e[k],barright,y+e[k+1]-1,fill=colors[k])
            p.box(barleft,y,barright,y+chart_h-40,outline=p.rule,width=2)
        else:
            p.box(barleft,y,barright,y+chart_h-40,fill=C([0,0,0,4]),outline=p.rule,width=2)
            p.vertical('未経験' if rec['status']=='ZERO' and field!='official_current_pair_record' else '未騎乗' if rec['status']=='ZERO' else '未確認',x,y+20,30,chart_h-75,barw-6,True,minsize=20)
        if rec['counts'] is not None:
            p.horizontal('-'.join(map(str,rec['counts'])),x,top+height-142,34,cw-10,54,True,minsize=18,label=f'{field}_{row["number"]}_counts')
            p.horizontal('n='+str(rec['total']),x,top+height-76,32,cw-8,45,True,minsize=18,label=f'{field}_{row["number"]}_sample')
        else:p.horizontal('—',x,top+height-118,32,cw-8,45,True,minsize=18,label=f'{field}_{row["number"]}_unknown')
        p.line(left,top,left,top+height,2,p.rule)
    p.line(xleft,top+height,xright,top+height,5,p.black)
def draw(card,rows,cfg):
    p=Page(cfg);xleft=L+8;xright=R-360
    p.box(R-410,54,R,180,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('紙面試作',L+38,56,24,125,48,minsize=22)
    p.vertical('戦績資料',L+85,56,23,125,44,minsize=21)
    p.line(L,208,R,208,8,p.black)
    p.vertical('戦績をひと目で比較',R-96,248,82,1010,133,True,p.red,True)
    p.vertical(card['venue']+str(int(card['race_id'].split('-')[-1]))+'Ｒ',R-235,248,50,750,105,True,p.teal)
    p.vertical(str(card['distance'])+'ｍ'+('ダート' if card['surface']=='dirt' else '芝'),R-235,720,40,650,98,True)
    p.vertical(card['post_time'][:10].replace('-','／'),R-235,1170,34,280,85,minsize=22)
    p.vertical(card['name'],R-310,255,34,1150,60,True,minsize=23,label='official_race_name')
    draw_names(p,rows,xleft,xright,245,1230)
    tops=[1530,2480,3430]
    for field,label,top in zip(FIELDS,LABELS,tops):
        p.line(L,top,R,top,6,p.black)
        p.vertical(label,R-70,top+36,58,790,112,True,p.teal,True)
        p.vertical('着順別割合と実数',R-195,top+35,36,760,80,minsize=27)
        draw_section(p,rows,field,xleft,xright,top+8,870,heading=False)
    p.line(L,4360,R,4360,7,p.black)
    for i,(lab,col) in enumerate(zip(('一着','二着','三着','着外'),([0,67,55,0],[75,30,0,0],[64,0,63,10],[0,0,0,33]))):
        x=L+270+i*420;p.box(x-65,4425,x+65,4555,fill=C(col),outline=p.rule,width=2);p.vertical(lab,x,4570,47,220,100,True,minsize=30)
    p.article('色は上から一着、二着、三着、着外。数字は同じ順番の実数、ｎは出走・騎乗の回数。未経験や未確認は割合を表示しない。小標本の割合は慎重に読む。公式出馬表の集計値で、当日のＡ・Ｂコースや内外回りまで区分した成績とは限らない。予想確率ではない。',R-30,1780,4395,H-160,43,minsize=32)
    p.horizontal('公式出馬表の凍結済み記録・発行前原本の追加保存試作・予想／買い目の変更なし',W/2,H-79,30,W-130,65,minsize=20)
    return p
def render(card_path,snapshot_path,output,config):
    card_path,snapshot_path,output,config=map(Path,(card_path,snapshot_path,output,config))
    receipt=output.with_suffix('.receipt.json')
    require(not output.exists() and not receipt.exists(),'new output required')
    raw=card_path.read_bytes();sr=snapshot_path.read_bytes();cr=config.read_bytes()
    card=json.loads(raw);snap=json.loads(sr);cfg=json.loads(cr)
    require(snap.get('card_sha256')==sha(raw) and snap.get('post')==card['post_time'],'frozen snapshot mismatch')
    require(datetime.fromisoformat(snap['saved_at'])<datetime.fromisoformat(card['post_time']),'not preoff')
    rows=card_records(card);p=draw(card,rows,cfg)
    require(all(0<=b['bbox'][0]<b['bbox'][2]<=W and 0<=b['bbox'][1]<b['bbox'][3]<=H for b in p.audit),'label out of page')
    save_cmyk_pdf(p.im,output)
    pages=PdfReader(output).pages;im=pages[0]['/Resources']['/XObject']['/Im0']
    require(len(pages)==1 and str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H),'CMYK proof mismatch')
    require(raw==card_path.read_bytes() and sr==snapshot_path.read_bytes() and cr==config.read_bytes(),'source mutated')
    o=dict(schema='prism.course_record_grid/v1',classification='PRIVATE_PROOF_NOT_PUBLISHED',card_sha256=sha(raw),snapshot_sha256=sha(sr),config_sha256=sha(cr),pdf_sha256=sha(output.read_bytes()),rows=rows,text_bounds=p.audit,pages=1,dpi=300,forecast_or_ledger_changed=False)
    receipt.write_text(json.dumps(o,ensure_ascii=False,indent=2)+'\n');return o
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for a in ('card','snapshot','output','config'):p.add_argument('--'+a,required=True)
    a=p.parse_args();r=render(a.card,a.snapshot,a.output,a.config);print(r['pdf_sha256'],len(r['rows']),len(r['text_bounds']))
