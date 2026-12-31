"""Render a validated, independently reviewed exchange as a private A3 CMYK proof.

Uses original text without numeric normalization, summarization or truncation.
Revalidates the queue-export receipt and evidence chain before rendering.
"""
import argparse, hashlib, json, sys, tempfile
from pathlib import Path
from math import ceil
from actual_exchange_gate import validate_exchange,timestamp
ROOT=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT/'v069_daily'),str(ROOT/'PRISM_BETA_v0.6.5')]
from render_visible_lossless_v069r5 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader, PdfWriter

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_bytes())
def require(v,m):
    if not v: raise ValueError(m)

def checked(card_path, meeting, receipts, handoff, review, observation_path=None, review_path=None):
    raw=Path(card_path).read_bytes(); card=json.loads(raw)
    result=validate_exchange(meeting,receipts,raw); ch=result['card_sha256']
    ids=review['selected_turn_ids']
    turns={t['id']:t for t in meeting['turns']}; recs={r['id']:r for r in receipts['receipts']}
    snap=sha(Path(card_path).with_name('snapshot.json'))
    require(review.get('editor')=='篠宮律' and review.get('publication_authorized') is False
            and review.get('predictions_or_tickets_added') is False,'independent review scope invalid')
    if review.get('schema')=='prism.editor_semantic_review/v2':
        require(handoff.get('schema')=='prism.prepublication_handoff/v1' and
                handoff.get('publication')=='NOT_ISSUED_BY_WRAPPER' and
                handoff.get('automatic_publication') is False and handoff.get('forecast_or_ledger_changed') is False and
                handoff.get('meeting_blocks_paper') is False,'wrapper scope mismatch')
        frozen=handoff['base']['frozen_files'];require(frozen['card.json']==ch and frozen['snapshot.json']==snap and
            review.get('card_sha256')==ch and review.get('snapshot_sha256')==snap,'wrapper frozen binding mismatch')
        for k,v in frozen.items():
            require(k in ('card.json','snapshot.json','forecast.json','ledger.json') and
                    sha(Path(card_path).with_name(k))==v,'frozen file mismatch')
        require(observation_path is not None and review_path is not None,'v2 requires observed editor receipt')
        handoff=handoff['optional_meeting']; binding=handoff['editor_review']; obs=read(observation_path)
        require(binding['status']=='INDEPENDENT_REVIEW_RECEIPT_BOUND_NOT_AUTOPUBLICATION' and
                binding['selected_turn_ids']==ids and binding['review_sha256']==sha(review_path)==obs.get('review_sha256')
                and binding['observer_receipt_sha256']==sha(observation_path),'observer/editor hash mismatch')
        require(obs.get('schema')=='prism.editor_observation/v1' and obs.get('actor')=='篠宮律' and
                obs.get('origin') in ('CHATGPT_AGENT','WORK_AGENT') and isinstance(obs.get('session_id'),str)
                and obs['session_id'].strip() and obs['session_id'] not in {t['session_id'] for t in turns.values()}
                and all(t['actor']!='篠宮律' for t in turns.values()),'independent observer identity mismatch')
        from datetime import datetime,timezone
        when=timestamp(obs['observed_at'])
        require(max(timestamp(r['observed_at']) for r in recs.values())<=when<=datetime.now(timezone.utc) and
                when<timestamp(card['post_time']),'editor observation outside preoff window')
        require(review.get('status')=='REVIEWED_INTERNAL_ONLY' and isinstance(review.get('note'),str) and
                review['note'].strip(),'editor review missing')
        hashes=review['reviewed_answer_sha256']
        require(set(hashes)==set(turns) and all(hashes[k]==recs[turns[k]['receipt_id']]['answer_sha256'] for k in hashes),
                'v2 reviewed answer mismatch')
        reviews={k:{'actor':turns[k]['actor'],'answer_sha256':h} for k,h in hashes.items()}
    else:
        require(review.get('schema')=='prism.editor_semantic_review/v1' and review.get('card_hash_verified')
                and review.get('snapshot_hash_verified') and review['frozen_snapshot_sha256']==snap
                and review.get('status')=='INTERNAL_REVIEW_COMPLETE_NO_PUBLICATION','v1 review mismatch')
        reviews={t['id']:t for t in review['turns_reviewed'].values()}
    require(ch==review['card_sha256']==handoff['card_sha256'],'editor/card mismatch')
    require(not handoff['paper_blocked'] and not handoff['automatic_publication'] and not handoff['forecast_or_ledger_changed']
            and handoff['validation']==result,'handoff mismatch')
    require(ids==result['editorial_selection']==handoff['editorial_selection'] and ids,'selection mismatch/empty')
    jobs={j['job_id']:j for j in handoff['jobs']}
    for i in ids:
        t=turns[i]; r=recs[t['receipt_id']]
        require(jobs[i]['status']=='COMPLETE' and reviews[i]['actor']==t['actor'] and
                reviews[i]['answer_sha256']==r['answer_sha256'],'reviewed answer mismatch')
        require(t['reply_to'] is None or t['reply_to'] in ids[:ids.index(i)],'selected response lacks preceding selected question')
    return card,[turns[i] for i in ids],reviews,result

FONT=74; PITCH=106; RAIL=228; BAND=2080; TEXT_H=1940
PUNCT='、。）」』】！？”・'
def columns(p,text):
    """Segment exact code points; newline forces a new column, retained in audit."""
    out=[]; start=0
    f=p.font(FONT,serif=True)
    while start<len(text):
        j=start+1
        while j<len(text) and '\n' not in text[start:j] and '\n'!=text[j]:
            bb=p.d.textbbox((0,0),text[start:j+1],font=f,direction='ttb')
            if bb[3]-bb[1]>TEXT_H: break
            j+=1
        if j<len(text) and text[j]=='\n': j+=1
        elif j<len(text) and text[j] in PUNCT and j>start+1: j-=1
        out.append(text[start:j]); start=j
    require(''.join(out)==text,'segmentation changed source')
    return out

def page_plan(cfg,turns):
    p=Page(cfg); bands=[]; current=[]; used=0
    max_cols=(R-L-RAIL-44)//PITCH
    for t in turns:
        cols=columns(p,t['text'])
        for i in range(0,len(cols),max_cols):
            subset=cols[i:i+max_cols]; width=RAIL+PITCH*len(subset)+44
            if used+width>R-L and current: bands.append(current); current=[];used=0
            current.append((t,subset,i>0,width));used+=width
    if current:bands.append(current)
    return [bands[i:i+2] for i in range(0,len(bands),2)]

def avatar(p,x,y,actor,col):
    d=p.d; h=hashlib.sha256(actor.encode()).digest();hair=C([25+h[0]%20,35+h[1]%15,30+h[2]%20,55+h[3]%25]);skin=C([0,18,25,0])
    d.ellipse((x-83,y,x+83,y+166),fill=C([4,2,0,3]),outline=col,width=5)
    d.ellipse((x-41,y+28,x+41,y+116),fill=skin,outline=p.black,width=2)
    d.pieslice((x-54,y+12,x+54,y+86),180,360,fill=hair)
    if h[4]%2: d.line((x-51,y+55,x-51,y+115),fill=hair,width=14);d.line((x+51,y+55,x+51,y+115),fill=hair,width=14)
    d.ellipse((x-21,y+66,x-11,y+76),fill=p.black); d.ellipse((x+11,y+66,x+21,y+76),fill=p.black)
    d.arc((x-15,y+79,x+15,y+104),0,180,fill=p.black,width=3)
    d.polygon([(x-59,y+142),(x-35,y+119),(x+35,y+119),(x+59,y+142)],fill=col)

def render_page(cfg,card,bands,num,total):
    p=Page(cfg); p.box(R-410,48,R,180,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('座談会・校正刷',L+65,45,20,153,40,minsize=18)
    p.line(L,204,R,204,8,p.black)
    p.vertical('座談会',R-96,231,96,320,180,True,p.red,True)
    p.vertical('資料を読む',R-265,235,52,320,90,True,p.black,True)
    p.vertical(card['post_time'][:10].replace('-','／'),R-375,235,29,320,48,True,p.teal)
    # Long race labels split into intact vertical columns.
    label=card['venue']+str(int(card['race_id'].split('-')[-1]))+'Ｒ '+card['name']
    size=34; n=max(1,300//size); f=p.font(size,True)
    for i in range(0,len(label),n):
        p.vertical(label[i:i+n],R-455-60*(i//n),235,size,320,54,True,minsize=28)
    p.vertical('発走前資料を使用',L+150,235,30,320,55,minsize=22)
    p.vertical('非公開の校正刷',L+75,235,30,320,55,minsize=22)
    p.line(L,570,R,570,7,p.black)
    for n,band in enumerate(bands):
        top=590+n*BAND; x=R; extra=R-L-sum(q[3] for q in band)
        for idx,(t,cols,continuing,width) in enumerate(band):
            # Width not artificially equal: amount of prose controls editorial space.
            width+=extra//len(band) if len(band)>1 else extra
            col=p.red if t['kind']=='reply' else p.teal
            ax=x-114; avatar(p,ax,top+12,t['actor'],col)
            p.vertical(t['actor'],ax,top+220,55,540,110,True,col,minsize=25)
            p.vertical(('続き' if continuing else '質問への補足' if t['kind']=='reply' else '資料発表・質問'),ax,top+820,29,540,60,minsize=20)
            for j,s in enumerate(cols):
                tx=x-RAIL-12-PITCH*(j+.5)
                if s.rstrip('\n'):
                    p.vertical(s.rstrip('\n'),tx,top+8,FONT,TEXT_H,PITCH-8,serif=True,minsize=FONT,label='turn:'+t['id'])
                # Preserve raw newline metadata distinct from glyph content.
                if s.endswith('\n'): p.audit.append({'label':'turn:'+t['id'],'text':'\n','dir':'line_break'})
            x-=width
            if idx<len(band)-1:p.line(x,top,x,top+BAND-45,4,p.rule)
        p.line(L,top+BAND-18,R,top+BAND-18,5,p.black)
    p.horizontal('公式出馬表の凍結資料・当日更新未確認・顔は紙面用仮イラスト・非公開校正刷',W/2,H-112,30,W-180,85,minsize=23)
    p.horizontal(f'{num} / {total}',R-100,H-52,24,180,50)
    return p

def render(card_path,meeting_path,receipt_path,handoff_path,review_path,output,cfg_path=None,observation_path=None):
    output=Path(output); receipt=output.with_suffix('.receipt.json')
    require(not output.exists() and not receipt.exists(),'output exists; use new proof path')
    inputs=[card_path,meeting_path,receipt_path,handoff_path,review_path]
    card,turns,reviews,result=checked(card_path,*map(read,inputs[1:]),observation_path,review_path)
    if observation_path: inputs.append(observation_path)
    orig=[sha(p) for p in inputs]
    cfg=read(cfg_path or ROOT/'PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json')
    plans=page_plan(cfg,turns); all_audit=[]; writer=PdfWriter()
    with tempfile.TemporaryDirectory() as tmp:
        for i,bands in enumerate(plans):
            p=render_page(cfg,card,bands,i+1,len(plans)); all_audit.extend(p.audit)
            file=Path(tmp)/f'{i}.pdf';save_cmyk_pdf(p.im,file);writer.append(file)
        for t in turns:
            require(''.join(a['text'] for a in all_audit if a.get('label')=='turn:'+t['id'])==t['text'],'render audit text mismatch')
        require([sha(p) for p in inputs]==orig,'inputs changed')
        with output.open('xb') as f:writer.write(f)
    pages=PdfReader(output).pages
    require(len(pages)==len(plans),'missing pages')
    for pg in pages:
        im=pg['/Resources']['/XObject']['/Im0']
        require(str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H)
                and abs(float(pg.mediabox.width)-W*72/300)<.001 and abs(float(pg.mediabox.height)-H*72/300)<.001,'CMYK/DPI mismatch')
    receipt.write_text(json.dumps({'classification':'PRIVATE_PROOF_NOT_PUBLISHED','card_sha256':orig[0],'source_sha256':dict(zip(map(str,inputs),orig)),
            'pdf_sha256':sha(output),'pages':len(pages),'selected_turn_ids':[t['id'] for t in turns],
            'answer_sha256':{t['id']:reviews[t['id']]['answer_sha256'] for t in turns},
            'exact_text_trace_verified':True,'font_audit':all_audit,'dpi':300,'color_space':'DeviceCMYK',
            'forecast_or_ledger_changed':False},ensure_ascii=False,indent=2))
    return receipt

if __name__=='__main__':
    a=argparse.ArgumentParser()
    for x in ['card','meeting','receipts','handoff','review','output','config','editor-observation']:
        a.add_argument('--'+x,type=Path,required=x not in ('config','editor-observation'))
    q=a.parse_args();print(render(q.card,q.meeting,q.receipts,q.handoff,q.review,q.output,q.config,q.editor_observation))
