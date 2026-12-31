"""Optional private evidence diagram. Draws only reviewed, selected past-run facts.

Positions are relative ranks at recorded points, not velocity, spacing or pace.
Different races never share a chart. Missing complete cited rows skip harmlessly.
"""
import argparse, json, re, tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from render_selected_exchange import checked, read, sha, require, ROOT, Page, C, W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfWriter,PdfReader

# A whole cited card row is needed: do not silently fill uncited fields.
POINTER=re.compile(r'^/horses/(\d+)/past_runs/(\d+)$')
KEY=('venue','date','distance','going','field_size','race')
NEEDED=KEY+('positions','finish','time')
PALETTE=((0,89,78,12),(88,30,0,20),(66,0,89,25),(8,35,100,10),(35,80,0,12),(48,24,12,65))
def groups(card,meeting,selected):
    ev={x['id']:x for x in meeting['evidence']}
    by={}
    for t in selected:
        for claim in t['claims']:
            e=ev[claim['evidence_id']];m=POINTER.fullmatch(e['pointer'])
            if not m:continue
            i,j=map(int,m.groups());h=card['horses'][i];run=h['past_runs'][j]
            require(run==e['payload'],'position evidence mismatched')
            if not all(k in run for k in NEEDED):continue
            if not all(isinstance(run[k],str) and run[k].strip() for k in ('race','venue','going','date','time')):continue
            try:
                if date.fromisoformat(run['date'])>=date.fromisoformat(card['post_time'][:10]):continue
            except ValueError:continue
            n=run['field_size'];rs=run['positions'];finish=run['finish']
            if type(n)!=int or not 2<=n<=24 or type(run['distance'])!=int or run['distance']<=0:continue
            if not isinstance(rs,list) or not 1<=len(rs)<=8 or not all(type(r)==int and 1<=r<=n for r in rs):continue
            if type(finish)!=int or not 1<=finish<=n:continue
            if e['pointer'] not in by:
                by[e['pointer']]={'number':h['number'],'name':h['name'],'run':run,'pointer':e['pointer'],'evidence_id':e['id'],'turn_ids':[]}
            if t['id'] not in by[e['pointer']]['turn_ids']:by[e['pointer']]['turn_ids'].append(t['id'])
    buckets=defaultdict(list)
    for row in by.values():
        q=row['run']; key=tuple(q[k] for k in KEY)
        # Explicit race number/id, if present, must agree as well. Position
        # sequence length must match; do not align different recorded points.
        key+= (q.get('race_id'),q.get('race_no'),len(q['positions']))
        buckets[key].append(row)
    out=[]
    for key,rows in buckets.items():
        # Duplicate horse in identically labelled race indicates ambiguous race key.
        # Avoid overlay in this case even if a card has duplicate rows.
        if len({x['number'] for x in rows})!=len(rows):
            out.extend({'identity':dict(zip(KEY,key)),'rows':[x],'comparison':'SINGLE_RUN_AMBIGUOUS_IDENTITY'} for x in rows)
        else:
            for i in range(0,len(rows),6):
                block=sorted(rows,key=lambda x:x['number'])[i:i+6]
                out.append({'identity':dict(zip(KEY,key)),'rows':block,
                    'comparison':'SAME_RACE_RECORDED_RANK' if len(block)>1 else 'SINGLE_RUN',
                    'eligible_same_race_count':len(rows)})
    # Prefer same-race comparisons. Fill remaining panels in selected-evidence
    # order, ensuring a single run is not overlaid with another race.
    return sorted(out,key=lambda x:(len(x["rows"])>1,x["identity"]["date"]),reverse=True)

def mark(p,x,y,col,style):
    d=p.d;r=13
    if style%3==0:d.ellipse((x-r,y-r,x+r,y+r),fill=col,outline=p.white,width=3)
    elif style%3==1:d.rectangle((x-r,y-r,x+r,y+r),fill=col,outline=p.white,width=3)
    else:d.polygon([(x,y-r-4),(x+r+4,y),(x,y+r+4),(x-r-4,y)],fill=col,outline=p.white)

def panel(p,g,top,height):
    ident=g['identity']; rows=g['rows']; xs0=R-880; xs1=L+145
    p.line(L,top,R,top,7,p.black)
    group_label='同一競走の通過順位' if len(rows)>1 else '別競走・個別の記録'
    p.vertical(group_label,R-74,top+45,54,height-80,106,True,p.teal,True,minsize=34)
    # Numeric/date header vertical. Actual date, condition, field and race.
    label=ident['date'].replace('-','／')+' '+ident['venue']+str(ident['distance'])+'ｍ '+ident['going']+' '+str(ident['field_size'])+'頭'
    p.vertical(label,R-210,top+45,37,height-100,80,True,minsize=20)
    p.vertical(ident['race'],R-312,top+45,41,height-100,85,True,minsize=20)
    n=ident['field_size']; m=len(rows[0]['run']['positions'])
    # Graph time direction is right-to-left. All ranking values are direct.
    xs=[round(xs0+(xs1-xs0)*k/m) for k in range(m+1)]
    chart_top=top+180; chart_bottom=top+height-120
    dy=(chart_bottom-chart_top)/(n-1)
    for i,x in enumerate(xs):
        p.horizontal('着順' if i==m else f'記録点{i+1}',x,top+55,34,min(210,abs(xs1-xs0)/m-8),75,minsize=20)
    for rank in range(1,n+1):
        y=round(chart_top+(rank-1)*dy)
        p.line(xs1-12,y,xs0+15,y,2,p.rule)
        p.horizontal(str(rank),L+66,y-18,32,78,50,minsize=19)
    p.line(xs[-1],chart_top-25,xs[-1],chart_bottom+25,4,p.rule)
    # Legend columns flow right-to-left. First full column is number, name,
    # weight-free finishing time and place; no implied speed or time correction.
    for k,row in enumerate(rows):
        q=row['run']; col=C(PALETTE[k]);coords=[(x,round(chart_top+(rank-1)*dy)) for x,rank in zip(xs,q['positions']+[q['finish']])]
        for (x,y),(xx,yy) in zip(coords,coords[1:]):p.line(x,y,xx,yy,10,col)
        for x,y in coords:mark(p,x,y,col,k)
        lx=R-425-(k%3)*120; ly=top+60+(k//3)*(height//2)
        # Distinct rank-line colors are not frame colors; label them directly.
        p.vertical('今回'+str(row['number'])+'番 '+row['name'],lx,ly,37,height//2-545,100,True,col,minsize=18)
        p.vertical('-'.join(map(str,q['positions']))+'／'+str(q['finish'])+'着',lx,ly+height//2-525,32,280,100,True,col,minsize=18)
        p.vertical(q['time'],lx,ly+height//2-230,34,205,90,False,col,minsize=20)
    p.line(L,top+height,R,top+height,5,p.black)

def draw(cfg,card,sections,num,total):
    p=Page(cfg); p.box(R-410,48,R,180,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('資料図・校正刷',L+70,45,20,150,45,minsize=18); p.line(L,204,R,204,8,p.black)
    p.vertical('通過順位を読む',R-90,235,62,490,130,True,p.red,True)
    p.vertical(card['post_time'][:10].replace('-','／'),R-250,235,34,470,78,True,p.teal)
    label=card['venue']+str(int(card['race_id'].split('-')[-1]))+'Ｒ '+card['name']
    for i in range(0,len(label),12):p.vertical(label[i:i+12],R-350-70*(i//12),235,34,470,64,True,minsize=26)
    p.vertical('順位は馬間距離・速度・ラップではない',L+85,235,25,470,55,True,minsize=21)
    p.vertical('右から左へ読む・別競走は別図',L+172,235,26,470,55,minsize=21)
    p.line(L,750,R,750,7,p.black)
    # Two panels per page; single panel gets whole graph area.
    heights=1940 if len(sections)==2 else 3800
    for j,g in enumerate(sections):panel(p,g,780+j*(heights+20),heights)
    p.horizontal('地方競馬公式出馬表の凍結転記・記録点は時刻や区間時計ではない・映像／当日馬場未確認・新規予想なし',W/2,H-115,28,W-180,75,minsize=20)
    p.horizontal(f'{num} / {total}',R-100,H-52,24,180,48)
    return p

def render(card_path,meeting_path,receipts_path,handoff_path,review_path,observation_path,output,max_panels=4,config=None):
    output=Path(output); receipt=output.with_suffix('.receipt.json')
    require(1<=max_panels<=20,'max_panels must be 1..20')
    require(not output.exists() and not receipt.exists(),'new isolated output required')
    inputs=[card_path,meeting_path,receipts_path,handoff_path,review_path]
    if observation_path:inputs.append(observation_path)
    hashes={str(x):sha(x) for x in inputs}
    meeting=read(meeting_path);review=read(review_path)
    card,turns,_,validation=checked(card_path,meeting,read(receipts_path),read(handoff_path),review,observation_path,review_path)
    all_groups=groups(card,meeting,turns);chosen=all_groups[:max_panels]
    out={'schema':'prism.evidence_graph_proof/v1','classification':'PRIVATE_PROOF_NOT_PUBLISHED','card_sha256':validation['card_sha256'],
         'source_sha256':hashes,'selected_turn_ids':[t['id'] for t in turns],'eligible_panels':len(all_groups),
         'rendered_panels':len(chosen),'omitted_panels':len(all_groups)-len(chosen),'panels':chosen,'forecast_or_ledger_changed':False}
    if not chosen:
        out.update(status='SKIPPED_OPTIONAL_NO_COMPLETE_SELECTED_PAST_RUNS',pages=0,pdf_sha256=None)
    else:
        cfg=read(config or ROOT/'PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json')
        sections=[chosen[i:i+2] for i in range(0,len(chosen),2)]; writer=PdfWriter()
        with tempfile.TemporaryDirectory() as tmp:
            for i,g in enumerate(sections):
                p=draw(cfg,card,g,i+1,len(sections))
                f=Path(tmp)/f'{i}.pdf';save_cmyk_pdf(p.im,f);writer.append(f)
            require(all(sha(k)==v for k,v in hashes.items()),'source changed')
            with output.open('xb') as f:writer.write(f)
        pages=PdfReader(output).pages
        require(len(pages)==len(sections),'missing graph pages')
        for page in pages:
            im=page['/Resources']['/XObject']['/Im0']
            require(str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H)
                    and abs(float(page.mediabox.width)-W*72/300)<.001 and abs(float(page.mediabox.height)-H*72/300)<.001,'graph CMYK/DPI mismatch')
        out.update(status='RENDERED_INTERNAL_ONLY',pages=len(pages),pdf_sha256=sha(output),dpi=300,color_space='DeviceCMYK')
    receipt.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('card','meeting','receipts','handoff','review','editor-observation','output','config'):
        p.add_argument('--'+k,type=Path,required=k not in ('config','editor-observation'))
    p.add_argument('--max-panels',type=int,default=4)
    a=p.parse_args();print(render(a.card,a.meeting,a.receipts,a.handoff,a.review,a.editor_observation,a.output,a.max_panels,a.config))
