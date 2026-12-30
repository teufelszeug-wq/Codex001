"""BETA-only vertical newspaper renderer. Historical development proofs, not publication receipts."""
import hashlib, json, os, re, shutil
from pathlib import Path
from datetime import datetime, timezone
from .core import digest, validate
from .discipline import discipline

W,H=1800,2400
INK='#17232a'; RED='#a52428'; PALE='#edf1ee'; WHITE='#fffdf6'

def format_history_cell(h,index):
    runs=sorted(h.get('past_runs',[]),key=lambda x:x['date'],reverse=True)
    if index>=len(runs): return '未取得'
    r=runs[index]
    # Compact but complete acquired cell; no invented finish or split.
    surface='障' if discipline(r)=='jump' else {'turf':'芝','dirt':'ダ'}.get(r.get('surface'),'')
    day=r['date'][2:].replace('-','.')
    outcome=f"{r['finish']}/{r['field_size']}着" if r.get("finish") is not None else r.get("status","未取得")
    return f"{day} {r['venue']}\n{r['race']}\n{outcome} {surface}{r['distance']}"

def render_paper(report,card,out,*,font_path=None,bold_path=None):
    from PIL import Image, ImageDraw, ImageFont, features
    if not features.check('raqm'): raise RuntimeError('Pillow RAQM is required for vertical Japanese layout')
    validate(card)
    if report['race']['race_id']!=card['race_id'] or report['analysis']['input_hash']!=digest(card): raise ValueError('report/card identity mismatch')
    if report['classification']!='DEVELOPMENT_TEST': raise ValueError('unsupported publication class')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',report['run_id']): raise ValueError('invalid run id')
    rows=report['analysis']['rows']; horses=card['horses']; fs=report['forecasts']; n=len(horses)
    if n>18 or {r['number']:r['name'] for r in rows}!={h['number']:h['name'] for h in horses}: raise ValueError('invalid runner identity')
    font_path=font_path or os.environ.get('PRISM_BETA_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    bold_path=bold_path or os.environ.get('PRISM_BETA_BOLD_FONT','/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc')
    Path(out).parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(Path(out).parent).free<40_000_000: raise RuntimeError('DEFERRED_INSUFFICIENT_STORAGE')
    out=Path(out); out.mkdir(exist_ok=False)
    fonts={}; pages=[]
    def f(size,bold=False):
        key=(size,bold)
        if key not in fonts: fonts[key]=ImageFont.truetype(bold_path if bold else font_path,size,index=0,layout_engine=ImageFont.Layout.RAQM)
        return fonts[key]
    def txt(draw,box,s,size=30,bold=False,color=INK):
        # Fit complete text, never truncate. Each vertical line flows down, right to left.
        s=str(s or '未取得'); x,y,w,h=box; font=f(size,bold)
        while size>=18:
            lines=[]; line=''
            for c in s:
                if c=='\n': lines.append(line);line='';continue
                if line and draw.textlength(line+c,font=font,direction='ttb')>h-14: lines.append(line);line=c
                else: line+=c
            if line:lines.append(line)
            step=int(size*1.23)
            if len(lines)*step<=w-10: break
            size-=2;font=f(size,bold)
        else: raise ValueError('vertical text overflow: '+s[:40])
        for i,line in enumerate(lines):
            if not line: continue
            px=x+w-6-i*step-max(0,(w-12-len(lines)*step)//2); py=y+6
            bb=draw.textbbox((px,py),line,font=font,direction='ttb',anchor='rt')
            if bb[0]<x or bb[1]<y or bb[2]>x+w or bb[3]>y+h: raise ValueError('vertical bbox overflow: '+line[:40])
            draw.text((px,py),line,font=font,direction='ttb',anchor='rt',fill=color)
    script=report.get('discussion',{}).get('script')
    nar=card.get('model_family')=='nar_dirt'
    count=5 if script else 4
    pre=report.get('edition')=='PRE_START_BETA' and datetime.fromisoformat(report['created_at'])<datetime.fromisoformat(card['post_time'])
    stamp='発走前・ベータ版' if pre else '再現・開発版'
    market=report['analysis']['market_snapshot']
    banner=stamp+'　'+card['name']+'　'+card.get('venue','')+str(card['distance'])+'米'
    if market['status']=='COMPLETE':
        from datetime import timedelta
        banner+='　単勝 '+datetime.fromisoformat(market['observed_at']).astimezone(timezone(timedelta(hours=9))).strftime('%m月%d日 %H時%M分')
    def page(title,num):
        im=Image.new('RGB',(W,H),WHITE); d=ImageDraw.Draw(im)
        d.rectangle((30,30,W-30,130),fill=INK)
        d.text((55,43),'PRISM BETA   /   M-PAPER',font=f(48,True),fill='white')
        d.text((W-420,58),f'{stamp}  {num:02d} / {count:02d}',font=f(29),fill='white')
        d.rectangle((30,145,W-30,218),fill=RED)
        d.text((55,155),banner,font=f(38,True),fill='white')
        d.rectangle((W-160,235,W-30,H-70),fill=PALE,outline=INK,width=3)
        txt(d,(W-155,250,120,H-350),title,68,True)
        d.text((45,H-54),f"{card['race_id']}  /  {report['run_id'][:12]}  /  性能未検証",font=f(24),fill=INK)
        return im,d
    def band(d,box,s,size=32,bold=False,color=INK,fill=None):
        x,y,w,h=box; d.rectangle((x,y,x+w,y+h),fill=fill,outline=INK,width=2);txt(d,box,s,size,bold,color)
    def table(d,top,bottom,fields):
        right=W-175; left=45; label=95; width=(right-left-label)//n; x0=right-label
        y=top
        for label_text,height,get in fields:
            band(d,(x0,y,label,height),label_text,28,True,fill=PALE)
            for i,h in enumerate(sorted(horses,key=lambda h:h['number'])):
                x=x0-(i+1)*width; value=get(h)
                band(d,(x,y,width,height),value,30 if height>200 else 26, label_text=='馬名',color=RED if (label_text=='順位' and value=='1') or (label_text=='上がり秒' and value==fastest) else INK,fill=(['#ffffff','#d2d2d2','#ffbebc','#bddbff','#fff6a6','#b8e2bf','#ffd29a','#ffcee4'][h['frame']-1] if label_text=='枠番' else WHITE if i%2==0 else '#f4f2e9'))
            y+=height
        if y>bottom: raise ValueError('table overflow')
    editor=next(x for x in fs if x['id']=='editor'); ranking=editor.get('ranking',[]); ranks={v['number']:str(i+1) for i,v in enumerate(ranking)}
    by={r['number']:r for r in rows}
    def finish(im,num): pages.append(im); im.save(out/f'page-{num:02}.png')
    im,d=page('第一面　本紙・レース展望',1)
    band(d,(1000,235,610,680),(ranking[0]['name']+'\n本紙の軸に推す\n'+card['name'] if ranking else card['name']),58,True,RED,PALE)
    top='\n'.join('第'+str(i+1)+'位　'+x['name'] for i,x in enumerate(ranking[:4])) or '順位未出力'
    band(d,(440,235,545,680),'本紙暫定順位\n'+top,48,True)
    band(d,(45,235,380,680),(script[0][1]+'映像は評価外。' if script else '近走資料による比較。映像・確率校正は未完。'),40,False,fill=PALE)
    table(d,940,2290,[('枠番',95,lambda h:str(h['frame'])),('馬番',95,lambda h:str(h['number'])),('馬名',440,lambda h:h['name']),('騎手',280,lambda h:h.get('jockey') or '未取得'),('順位',120,lambda h:ranks.get(h['number'],'未取得')),('斤量',120,lambda h:str(h.get('weight','未取得'))),('単勝',180,lambda h:str(h.get('odds','未取得'))) if market['status']=='COMPLETE' else ('通算勝数',180,lambda h:str(h['career'][0])) if nar else ('近三走指数',180,lambda h:str(h.get('speed_mean3','未取得')))])
    finish(im,1)
    im,d=page('第二面　馬柱・血統・近走',2)
    table(d,235,2300,[('枠番',75,lambda h:str(h['frame'])),('馬番',75,lambda h:str(h['number'])),('馬名',290,lambda h:h['name']),('父',200,lambda h:h.get('pedigree',{}).get('sire','未取得')),('母',200,lambda h:h.get('pedigree',{}).get('dam','未取得')),('母父',200,lambda h:h.get('pedigree',{}).get('damsire','未取得'))]+[
        ('近走'+label,250,lambda h,i=i:format_history_cell(h,i)) for i,label in enumerate('一二三四')]);finish(im,2)
    im,d=page('第三面　専門家の判断',3)
    for i,x in enumerate(fs):
        c=i%4; r=i//4; box=(45+(3-c)*390,235+r*1010,375,985)
        picks=x.get('ranking',x.get('picks',[]))[:3]
        label={'PARTIAL_RULE':'部分比較','RULE_BASELINE':'暫定計算','WAITING_DATA':'資料不足・順位なし','EXPERIMENTAL_ENTERTAINMENT':'娯楽仮説・本紙不採用','MODEL_UNCALIBRATED':'能力試算・未校正','CALIBRATED_MODEL':'校正済試作','WAITING_COMPARABLE_ABILITY':'比較尺度不足'}.get(x['status'],x['status'])
        band(d,box,x['name']+'\n'+label+'\n'+('、'.join(v['name'] for v in picks) or '順位なし')+'\n'+x.get('reason','')+'\n'+x.get('decision',''),40,False,fill=WHITE if i%2 else PALE)
    finish(im,3)
    if script:
        im,d=page('第四面　展開と全頭比較',4)
        def last(h):
            return sorted(h['past_runs'],key=lambda p:p['date'])[-1] if h.get('past_runs') else {}
        fastest=str(min((last(h)['agari'] for h in horses if last(h).get('agari') is not None), default=None))
        def pace(h):
            p=last(h)
            if not p.get('positions'): return '不明'
            v=p['positions'][0]/p['field_size']
            return '先団' if v<=.33 else '中団' if v<=.67 else '後方'
        for i,group in enumerate(['先団','中団','後方','不明']):
            names='・'.join(h['name'] for h in horses if pace(h)==group)
            band(d,(1215-i*390,235,380,625),group+'\n'+(names or '該当なし'),44,True,RED,PALE)
        band(d,(45,880,1560,115),'前走初通過順で分類　赤字は前走上がり最短　競走条件は各馬で異なる',22,True)
        table(d,1020,2300,[('馬番',85,lambda h:str(h['number'])),('馬名',330,lambda h:h['name']),
            ('前走着順',150,lambda h:str(last(h).get('finish') or '不明')),
            ('上がり秒',165,lambda h:str(last(h).get('agari') or '不明')),
            ('当場三着内',185,lambda h:str(sum(h['course'][:3]))+'回') if nar else ('評価中央値',185,lambda h:str(by[h['number']]['recent_rating_median'] or '不明')),
            ('本紙順位',150,lambda h:ranks.get(h['number'],'不明')),
            ('距離三着内',180,lambda h:str(sum(h['distance_record'][:3]))+'回') if nar else ('調教後体重',180,lambda h:str(h.get('training_body_weight',{}).get('kg','不明')) if isinstance(h.get('training_body_weight'),dict) else str(h.get('training_body_weight') or '不明'))])
        finish(im,4)
        im,d=page('第五面　予想座談会',5)
        for i,(title,body) in enumerate(script):
            row=i//3
            w=520 if not row else 780
            band(d,(1605-(i%3+1)*w,235+row*995,w-8,975),title+'\n'+body,49,False,fill=PALE if i%2==0 else WHITE)
        band(d,(45,2230,1560,100),'予想計算に基づく模擬対話。仮想検証のみ。',22,True,RED)
        finish(im,5)
    else:
        im,d=page('第四面　座談会資料・検証',4)
        topics=report['discussion']['topics']
        for i,t in enumerate(topics):
            box=(45+(4-i)*310,235,295,1680)
            lines=[t['title'],t['question']]
            for p in t['positions']:
                lines.append(p['speaker']+'：'+('、'.join(v['name'] for v in p['selection']) or '順位なし'))
            band(d,box,'\n'.join(lines),40,fill=PALE if i%2 else WHITE)
        band(d,(820,1930,785,350),'編集整理資料。独立人工知能の実発言ではない。',40,True,RED)
        band(d,(45,1930,760,350),'映像未確認・確率未校正。過去走取得'+str(report['analysis']['history_runs'])+'件。実購入なし。',40,True,RED)
        finish(im,4)
    pdf=out/'M-PAPER.pdf'; pages[0].save(pdf,save_all=True,append_images=pages[1:],resolution=150)
    artifacts=[{'name':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(out.iterdir())]
    receipt={'classification':'DEVELOPMENT_RENDER_ONLY','status':'RENDERED_NOT_PUBLISHED','race_id':card['race_id'],'run_id':report['run_id'],'input_hash':digest(card),'rendered_at':datetime.now(timezone.utc).isoformat(),'page_count':count,'history_slots_per_horse':4,'artifacts':artifacts,'visual_qa':'PENDING','actual_purchase':0}
    with (out/'render-receipt.json').open('x',encoding='utf8') as fobj: json.dump(receipt,fobj,ensure_ascii=False,indent=2)
    return receipt
