"""JRA unsupported-model paper fallback: source-bound all-runner fact pages.
Historical proof never creates a preoff prediction. Live mode requires the
existing v070 prepublication unsupported-model handoff and still-open race.
It does not authorize publication or place any real or simulated wager.
"""
import argparse,hashlib,json,math
from pathlib import Path
from datetime import date,datetime,timezone
from urllib.parse import urlparse
from render_raceday_v070 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader,PdfWriter
from prism_beta.registration import _official_draw_source
from prism_beta.core import validate
from prepublication_v070 import verify_base, prepare as prepare_wrapper
from course_record_grid_v070 import draw_names

RESULT={'result','results','winner','finish','finish_order','payout','refund','payoff','post_race','result_time'}
def ensure(x,msg):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def dt(s):
    t=datetime.fromisoformat(s);ensure(t.utcoffset() is not None,'naive time');return t
def valid_sha(v):
    return isinstance(v,str) and len(v)==64 and all(z in '0123456789abcdef' for z in v)
def source_check(card,observed):
    rows=[]
    for s in card['sources']:
        # Recognize the specific JRA numbered-card locator, not generic registration page.
        candidate=dict(s,authority=s.get('authority','JRA'))
        if _official_draw_source(candidate,card['race_id']):
            hs=next((s.get(k) for k in ('sha256_html','capture_sha256','sha256') if valid_sha(s.get(k))),None)
            if hs and s.get('observed_at'):
                t=dt(s['observed_at']);ensure(t<=observed,'draw capture later than card')
                scope=s.get('scope','ARCHIVED_DRAW_SOURCE_METADATA')
                ensure(scope in ('ARCHIVED_DRAW_SOURCE_METADATA','VISIBLE_TABLE_TRANSCRIPTION_NOT_RAW_ORIGIN_BYTES'),'unknown source scope')
                rows.append(dict(url=s['url'],observed_at=s['observed_at'],sha256=hs,scope=scope))
    ensure(rows,'exact numbered official JRA draw source and SHA required')
    return rows
def prepare(card,mode='ARCHIVE_PROOF',now=None):
    ensure(mode in ('ARCHIVE_PROOF','LIVE_FACT_PROOF'),'mode')
    validate(card)
    ensure(card['stage']=='NUMBERED_CONFIRMED' and card['race_type'] in ('flat','jump'),'numbered confirmed flat/jump card')
    ensure(not (set(card)&RESULT),'target result in card')
    post=dt(card['post_time']);current=now or datetime.now(timezone.utc)
    if mode=='LIVE_FACT_PROOF':
        ensure(card.get('result_fields_excluded') is True and current<post,'live requires result-excluded source and preoff')
    else:ensure(current>=post,'archive proof applies only to past race')
    observed=dt(card.get('observed_at') or max((s['observed_at'] for s in card['sources'] if s.get('observed_at')),default=''))
    ensure(observed<post and observed<=current,'invalid capture time')
    sources=source_check(card,observed)
    rows=[]
    for h in sorted(card['horses'],key=lambda h:h['number']):
        ensure(not set(h)&RESULT,'target result in runner')
        ensure(h.get('jockey') and type(h.get('weight')) in (int,float) and math.isfinite(h['weight']),'missing rider/weight')
        ensure(h.get('name') and 1<=h['frame']<=8,'identity')
        histories=[];seen=set()
        for z in h.get('past_runs',[]):
            d=date.fromisoformat(z['date']);ensure(d<post.date() and d<=observed.astimezone(post.tzinfo).date(),'future or target history')
            key=(z['date'],z.get('venue'),z.get('race'))
            ensure(key not in seen,'duplicate prior history');seen.add(key)
            u=urlparse(z.get('source',''));official=u.scheme=='https' and u.hostname in {'jra.go.jp','www.jra.go.jp','sp.jra.jp','jra.jp','app.jra.jp','own.jra.jp'}
            if not official:continue
            # Select only documented ordinary factual fields, not odds, rating, or inferred ability.
            f=z.get('finish');cnt=z.get('field_size')
            ensure(f is None or (type(f)==int and type(cnt)==int and 1<=f<=cnt),'invalid past finish')
            ag=z.get('agari')
            histories.append(dict(date=z['date'],venue=z.get('venue'),race=z.get('race'),surface=z.get('surface'),distance=z.get('distance'),going=z.get('going'),finish=f,field_size=cnt,agari=ag if type(ag) in (int,float) and math.isfinite(ag) and 25<=ag<=70 else None,clock=z.get('time'),status=z.get('status'),source=z['source']))
        histories=sorted(histories,key=lambda z:z['date'],reverse=True)[:5]
        ped=h.get('pedigree') or {}
        partial=h.get('observed_partial_pedigree')
        if partial is not None:
            ensure(not ped and isinstance(partial,dict) and card.get('official_source_kind')=='OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION','partial pedigree source classification')
            ensure(partial.get('source') in {s['url'] for s in sources} and not set(partial)-{'sire','dam','damsire','source'},'partial pedigree exact card source required')
            ensure(all(v is None or isinstance(v,str) and v.strip() for k,v in partial.items() if k!='source'),'partial pedigree malformed')
            ped=partial
        rows.append(dict(number=h['number'],frame=h['frame'],name=h['name'],jockey=h['jockey'],weight=h['weight'],sex=h.get('sex'),age=h.get('age'),trainer=h.get('trainer'),color=h.get('coat') or h.get('color'),pedigree={k:ped.get(k) for k in ('sire','dam','damsire')},past_runs=histories))
    return dict(race_id=card['race_id'],venue=card['venue'],name=card['name'],post_time=card['post_time'],distance=card['distance'],surface=card['surface'],race_type=card['race_type'],observed_at=observed.isoformat(),draw_sources=sources,mode=mode,rows=rows,history_count=sum(len(r['past_runs']) for r in rows),cancelled=card.get('official_cancelled_numbers',[]))
def heading(p,m,page,title):
    p.box(R-410,54,R,179,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
    p.vertical('保存原本再現' if m['mode']=='ARCHIVE_PROOF' else '資料版試作',L+30,55,24,145,42,minsize=20)
    p.vertical(f'第{page}面',L+90,55,25,145,50,minsize=20)
    p.line(L,209,R,209,8,p.black)
    p.vertical(title,R-90,248,80,1150,140,True,p.red,True)
    p.vertical(m['venue']+str(int(m['race_id'].split('-')[-1]))+'Ｒ',R-230,250,48,580,100,True,p.teal)
    p.vertical(m['name'],R-230,755 if page==1 else 665,40,780 if page==1 else 405,90,True,minsize=20,label='official_race_name')
    p.vertical(('芝' if m['surface']=='turf' else 'ダート' if m['surface']=='dirt' else '馬場未確認')+str(m['distance'])+'ｍ',R-305,250,37,670,68,True,minsize=22)
    p.horizontal(m['post_time'][:10].replace('-','/'),R-200,1575 if page==1 else 1110,34,325,42,True,minsize=21)
    p.horizontal(m['post_time'][11:16]+'発走',R-200,1625 if page==1 else 1160,35,320,44,True,minsize=21)
def draw_first(m,cfg):
    p=Page(cfg);heading(p,m,1,'中央競馬　出走資料')
    xl=L+8;xr=R-365;rows=m['rows'];cw=(xr-xl)/len(rows);rc=cfg['racecard']
    for i,r in enumerate(rows):
        x=xr-(i+.5)*cw;left=x-cw/2;maxw=cw-14;n=r['number']
        frame=rc['frame_colors'][str(r['frame'])]
        p.box(left,245,left+cw,300,fill=C(frame['bg']))
        p.horizontal(str(r['frame'])+'枠',x,250,34,maxw,50,True,C(frame['fg']),minsize=20)
        p.horizontal(n,x,315,48,maxw,60,True,minsize=25,label=f'number_{n}')
        p.vertical(r['name'],x,410,57,750,maxw,True,minsize=28,label=f'horse_{n}')
        p.line(left+6,1185,left+cw-6,1185,3,p.rule)
        p.vertical(r['jockey'],x,1200,40,365,maxw,True,p.teal,minsize=23,label=f'jockey_{n}')
        p.horizontal(str(r['weight'])+'kg',x,1580,35,maxw,45,True,minsize=20,label=f'weight_{n}')
        age=(r['sex'] or '')+(str(r['age']) if r['age'] is not None else '')
        p.horizontal(age or '未確認',x,1640,31,maxw,49,minsize=20)
        p.vertical(r['trainer'] or '調教師未確認',x,1725,37,390,maxw,minsize=22,label=f'trainer_{n}')
        for part,label,y,h in [('sire','父',2180,470),('dam','母',2670,470),('damsire','母父',3160,470)]:
            p.line(left+5,y-18,left+cw-5,y-18,3,p.rule)
            p.horizontal(label,x,y+10,30,maxw,41,True,p.teal,minsize=20)
            p.vertical(r['pedigree'][part] or '未確認',x,y+68,36,h-62,maxw,minsize=21,label=f'{part}_{n}')
        p.line(left+5,3650,left+cw-5,3650,3,p.rule)
        p.horizontal('前走',x,3660,30,maxw,42,True,p.teal,minsize=20)
        z=r['past_runs'][0] if r['past_runs'] else None
        if z:
            p.horizontal(z['date'].replace('-','/'),x,3710,26,maxw,42,True,minsize=17,label=f'last_date_{n}')
            f=z['finish']
            txt=f'{f}/{z["field_size"]}着' if f is not None else '着順未確認'
            ccol=C(cfg['racecard']['finish_colors'][str(f)]['fg']) if f in (1,2,3) else p.black
            p.horizontal(txt,x,3770,36,maxw,48,True,ccol,minsize=20,label=f'last_finish_{n}')
            p.vertical(z.get('race') or '競走名未確認',x,3840,38,490,maxw,True,minsize=22,label=f'last_race_{n}')
        else:p.vertical('資料なし',x,3730,35,550,maxw,minsize=22)
        p.line(left,245,left,4385,2,p.rule)
    p.line(xl,4385,xr,4385,5,p.black)
    p.vertical('予想・買い目は掲載しない',R-90,1870,60,990,125,True,p.teal,True)
    p.article('競走条件や全出走馬を正確に掲載するための資料版。中央競馬の比較モデルが未接続でも馬柱を止めない。保存した出馬表の情報で、変更や当日の馬場、取消は別途確認が必要。',R-55,R-340,3000,4350,42,minsize=30)
    p.line(L,4410,R,4410,7,p.black)
    note='予想印なし・仮想買い目なし。出馬表観測：'+dt(m['observed_at']).astimezone(dt(m['post_time']).tzinfo).strftime('%Y年%m月%d日%H時%M分')+'。'+('開催前の保存資料から再現した紙面試作。実際の発行・結果検証ではありません。' if m['mode']=='ARCHIVE_PROOF' else '公式出馬表の可視記録に基づく校閲前の資料版。発行は別工程。')
    if m['cancelled']:note+='保存時点取消馬番：'+ '、'.join(map(str,m['cancelled']))+'。'
    p.article(note,R-50,L+80,4450,H-140,41,minsize=30)
    note='出典：公式ＪＲＡ番号付き出馬表の可視記録。' if any(s['scope']=='VISIBLE_TABLE_TRANSCRIPTION_NOT_RAW_ORIGIN_BYTES' for s in m['draw_sources']) else '出典：保存されたＪＲＡ番号付き出馬表。'
    p.horizontal(note+'記載内容は観測時点に限る。',W/2,H-80,30,W-140,60,minsize=20)
    return p
def draw_history(m,cfg):
    p=Page(cfg);heading(p,m,2,'全頭の近走成績')
    xl=L+8;xr=R-365;rows=m['rows'];cw=(xr-xl)/len(rows)
    draw_names(p,rows,xl,xr,245,1010)
    top,bottom=1300,4350;rh=(bottom-top)/5
    for j,r in enumerate(rows):
        x=xr-(j+.5)*cw;left=x-cw/2;maxw=cw-12;n=r['number']
        for i in range(5):
            y=top+rh*i;p.line(left,y,left+cw,y,2,p.rule)
            q=r['past_runs'][i] if i<len(r['past_runs']) else None
            if not q:p.vertical('資料なし',x,y+60,32,rh-100,maxw,minsize=20);continue
            p.horizontal(q['date'].replace('-','/'),x,y+10,26,maxw,40,True,minsize=17)
            f=q['finish'];cnt=q['field_size']
            txt=f'{f}/{cnt}着' if f is not None else '着順未確認'
            color=C(cfg['racecard']['finish_colors'][str(f)]['fg']) if f in (1,2,3) else p.black
            p.horizontal(txt,x,y+62,37,maxw,48,True,color,minsize=20,label=f'finish_{n}_{i}')
            p.vertical(q.get('race') or '競走名未確認',x,y+120,34,240,maxw,True,minsize=19,label=f'prior_race_{n}_{i}')
            meta=(q.get('venue') or '場不明')+' '+ ('芝' if q['surface']=='turf' else 'ダ' if q['surface']=='dirt' else '他')+str(q.get('distance') or '不明')+'m'
            p.vertical(meta,x,y+370,26,190,maxw,minsize=19,label=f'prior_conditions_{n}_{i}')
        p.line(left,top,left,bottom,2,p.rule)
    p.line(xl,bottom,xr,bottom,5,p.black)
    for i in range(5):
        p.vertical(('前走','二走前','三走前','四走前','五走前')[i],R-100,top+i*rh+60,52,320,100,True,p.teal,minsize=30)
    p.line(L,4380,R,4380,7,p.black)
    p.article(f'保存出馬表と結び付いた公式出典の近走{m["history_count"]}件を全頭分掲載。５／１８着は１８頭中５着。資料なしは未出走と断定しない。保存された出典情報に基づく過去の成績であり、原文の全項目再取得・今回の結果・勝率・能力評価ではない。',R-50,L+80,4420,H-140,40,minsize=30)
    p.horizontal('出典：保存された公式ＪＲＡ出馬表に結び付いた過去走記録。',W/2,H-80,31,W-130,62,minsize=22)
    return p
def render(card_path,config,output,mode='ARCHIVE_PROOF',wrapper_root=None):
    card_path,config,output=map(Path,(card_path,config,output));receipt=output.with_suffix('.receipt.json')
    ensure(not output.exists() and not receipt.exists(),'new outputs required')
    raw=card_path.read_bytes();cr=config.read_bytes();c=json.loads(raw);cfg=json.loads(cr)
    ensure(cfg['page']['writing_mode']=='vertical-rl' and cfg['color_space']['model']=='CMYK','layout')
    if mode=='LIVE_FACT_PROOF':
        ensure(wrapper_root,'live wrapper root required');root=Path(wrapper_root).resolve();base,event=verify_base(root)
        spec=json.loads((root/'prepare_spec.json').read_bytes())
        ensure(base['status']=='FACT_ONLY_UNSUPPORTED_MODEL' and spec['card_sha256']==sha(raw),'not a matching fact-only handoff')
        wrapper=dict(root_receipt_sha256=sha((root/'base_receipt.json').read_bytes()),fact_only_sha256=base['fact_only_sha256'])
    else:wrapper=None
    m=prepare(c,mode);p1=draw_first(m,cfg);p2=draw_history(m,cfg)
    for p in (p1,p2):
        ensure(all(0<=x['bbox'][0]<x['bbox'][2]<=W and 0<=x['bbox'][1]<x['bbox'][3]<=H for x in p.audit),'out of page')
        for j,a in enumerate(p.audit):
            for b in p.audit[j+1:]:
                x1,y1,x2,y2=a['bbox'];u1,v1,u2,v2=b['bbox']
                ensure(min(x2,u2)<=max(x1,u1) or min(y2,v2)<=max(y1,v1),'text overlap: '+a['text']+' / '+b['text'])
    import tempfile
    with tempfile.TemporaryDirectory(dir=output.parent) as d:
        paths=[Path(d)/'p1.pdf',Path(d)/'p2.pdf']
        for p,path in zip((p1,p2),paths):save_cmyk_pdf(p.im,path)
        writer=PdfWriter()
        for path in paths:writer.append(path)
        with output.open('xb') as f:writer.write(f)
    pdf=PdfReader(output);ensure(len(pdf.pages)==2,'page count')
    for p in pdf.pages:
        im=p['/Resources']['/XObject']['/Im0'];ensure(str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H),'CMYK mismatch')
    ensure(raw==card_path.read_bytes() and cr==config.read_bytes(),'source mutated')
    o=dict(schema='prism.jra_fact_paper/v1',classification='PRIVATE_ARCHIVE_PROOF' if mode=='ARCHIVE_PROOF' else 'READY_FOR_FACT_ONLY_EDITORIAL_REVIEW',card_sha256=sha(raw),config_sha256=sha(cr),pdf_sha256=sha(output.read_bytes()),facts=m,wrapper=wrapper,text_bounds=[p1.audit,p2.audit],pages=2,dpi=300,predictions_created=0,virtual_tickets_created=0,publication_authorized=False)
    receipt.write_text(json.dumps(o,ensure_ascii=False,indent=2)+'\n');return o
def run_live(card_path,root,config,roster,actors=('篠宮律','りお')):
    """One entry point from a new normalized JRA card to an optional fact-only proof.
    Resumable by exact source/receipt hashes; publication requires separate editor action."""
    card_path,root,config,roster=map(lambda x:Path(x).resolve(),(card_path,root,config,roster))
    ensure(all(root not in x.parents and x.parent not in root.parents and root!=x for x in (card_path,config,roster)),'input/output must be disjoint')
    raw=card_path.read_bytes();cr=config.read_bytes();c=json.loads(raw)
    prepare(c,'LIVE_FACT_PROOF')
    root.mkdir(parents=True,exist_ok=True)
    w=root/'wrapper';r=prepare_wrapper(card_path,w,config,roster,list(actors),mode='LIVE')
    ensure(r['base']['status']=='FACT_ONLY_UNSUPPORTED_MODEL','not a fact-only JRA branch')
    paper=root/'paper';paper.mkdir(exist_ok=True);out=paper/'JRA_FACT_PROOF.pdf';rec=out.with_suffix('.receipt.json')
    if out.exists() or rec.exists():
        ensure(out.is_file() and rec.is_file(),'incomplete proof; preserve and use new root')
        o=json.loads(rec.read_bytes())
        ensure(o['pdf_sha256']==sha(out.read_bytes()) and o['card_sha256']==sha(raw) and o['config_sha256']==sha(cr) and o['wrapper']['root_receipt_sha256']==sha((w/'base_receipt.json').read_bytes()) and o['wrapper']['fact_only_sha256']==r['base']['fact_only_sha256'] and o['classification']=='READY_FOR_FACT_ONLY_EDITORIAL_REVIEW' and o['predictions_created']==o['virtual_tickets_created']==0 and not o['publication_authorized'],'proof/manifest mismatch')
        return o
    return render(card_path,config,out,'LIVE_FACT_PROOF',w)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    for x in ('card','config'):a.add_argument('--'+x,required=True)
    a.add_argument('--output');a.add_argument('--mode',choices=('ARCHIVE_PROOF','LIVE_FACT_PROOF'),default='ARCHIVE_PROOF');a.add_argument('--wrapper-root');a.add_argument('--run-live');a.add_argument('--roster')
    q=a.parse_args()
    if q.run_live:
        ensure(q.roster and not q.output and not q.wrapper_root,'one entry mode required')
        o=run_live(q.card,q.run_live,q.config,q.roster)
    else:
        ensure(q.output,'output required')
        o=render(q.card,q.config,q.output,q.mode,q.wrapper_root)
    print(o['pdf_sha256'],len(o['facts']['rows']),o['facts']['history_count'],[len(z) for z in o['text_bounds']])
