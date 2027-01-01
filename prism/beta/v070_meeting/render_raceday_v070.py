"""PRISM v0.6.1 generic newspaper proof, using an immutable saved beta forecast.
CMYK print image PDF, no synthetic horses/photos, no new or overwritten predictions.
"""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from pathlib import Path
import argparse, hashlib, json, re
from PIL import Image, ImageDraw, ImageFont, features
from prism_beta.core import digest, validate
from lossless_cmyk import save_cmyk_pdf

W,H=3508,4961
L,R=66,3442
DPI=300
FONTROOT=Path('/usr/share/fonts/opentype/noto')
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def C(c):return tuple(round(x*255/100) for x in c)
def fullwidth_num(n):
    trans=str.maketrans('0123456789','０１２３４５６７８９')
    return str(n).translate(trans)
def circ(n):return chr(0x2460+n-1) if 1<=n<=20 else fullwidth_num(n)
def time_label(value):
    if value is None or not str(value).strip():return '—'
    v=str(value)
    if re.fullmatch(r'\d{3,5}',v) and 0<=int(v[-3:-1])<60:
        return f'{int(v[:-3] or '0')}:{v[-3:-1]}.{v[-1]}'
    return v
def sj(x):return '—' if x is None or x=='' else str(x)
def race_number(card):
    s=card['race_id'].split('-')[-1]
    if not s.isdigit():raise ValueError('レース番号の根拠なし')
    return int(s)
def mark_map(ranking):
    scores=[];out={}
    for h in ranking:
        if h['score'] is None:continue
        if h['score'] not in scores:scores.append(h['score'])
        i=scores.index(h['score'])
        if i<3:out[h['number']]='◎○▲'[i]
    return out
def preflight(card,report,snapshot,cfile,rfile,cfg):
    assert cfg['schema_version']=='1.4'
    assert cfg['page']['writing_mode']=='vertical-rl' and cfg['racecard']['front_recent_runs']==1
    assert cfg['racecard']['pedigree_layout']['right']=='sire' and cfg['racecard']['pedigree_layout']['left']=='dam_then_parenthesized_damsire'
    assert cfg['color_space']['model']=='CMYK' and not cfg['editorial_composition']['uniform_equal_article_cards']
    assert report['race_id']==card['race_id'] and report['common_card_hash']==digest(card)
    assert snapshot['card_sha256']==sha(cfile) and snapshot['forecast_sha256']==sha(rfile)
    assert snapshot['post']==card['post_time'] and snapshot['execution']==report['run_id']
    assert datetime.fromisoformat(snapshot['saved_at'])<datetime.fromisoformat(card['post_time'])
    hs=sorted(card['horses'],key=lambda h:h['number'])
    assert 2<=len(hs)<=18 and len(hs)==card['expected_count']==report['field_size']
    validate(card)
    for h in hs:
        assert 1<=h['frame']<=8 and all(h['pedigree'].get(x) for x in ('sire','dam'))
        assert all(p['date']<card['post_time'][:10] for p in h['past_runs'])
    assert len({h['name'] for h in hs})==len(hs)
    assert not report.get('tickets'), '買い目付き原本では未対応'
    return hs
def data_records(h,n=5):
    return sorted([r for r in h['past_runs'] if r.get('finish') and r.get('surface')=='dirt' and r.get('race_type','flat')=='flat'],key=lambda x:x['date'],reverse=True)[:n]
def japanese(n):
    if isinstance(n,int) and 0<=n<100:
        a='〇一二三四五六七八九'
        return a[n] if n<10 else (('' if n//10==1 else a[n//10])+'十'+('' if n%10==0 else a[n%10]))
    return fullwidth_num(n)
def stats(h):
    rr=data_records(h); return len(rr),sum(r['finish']<=3 for r in rr)
def name_with_no(h):
    return circ(h['number'])+h['name']
def race_label(p):
    s=p['race'].replace('　',' ').strip()
    return s
def article(h,card,report=None):
    n,good=stats(h)
    d=h.get('distance_record') or [0,0,0,0]
    c=h.get('course') or [0,0,0,0]
    # Distinct evidence; no implication of causal weights or actual chance of winning.
    texts=[f'本紙が注目するのは{name_with_no(h)}。']
    if (report or {}).get('draft_marks_only'):
        mixed=bool((report or {}).get('archive_coverage',{}).get('mixed_JRA_NAR_runner_numbers'))
        basis=card.get('history_basis')
        notes=[f'確認した近{n}走のダート戦で三着以内{good}回。']
        run=data_records(h)[0] if n else None
        if run:notes.append(f'確認できた直近のダート完走は{run["venue"]}の{run["distance"]}メートル、{run["field_size"]}頭中{run["finish"]}着。')
        if isinstance(h.get('career'),list):
            rec=h['career'];notes.append(f'公式出馬表に記載された通算成績は{sum(rec)}戦{rec[0]}勝。')
        if isinstance(h.get('distance_record'),list) and sum(h['distance_record']):
            rec=h['distance_record'];notes.append(f'公式の同場同距離実績は{sum(rec)}戦で三着以内{sum(rec[:3])}回。')
        elif isinstance(h.get('distance_record'),list):notes.append('同場同距離は未経験。')
        if run:
            for oth in card['horses']:
                if oth['number']==h['number']:continue
                matches=[q for q in oth.get('past_runs',[]) if all(q.get(k)==run.get(k) for k in ['date','venue','race','distance','going']) and q.get('finish') is not None]
                if matches:
                    q=matches[0];notes.append(f'その同一レースでは{circ(oth["number"])}{oth["name"]}が{q["finish"]}着。');break
        latest=sorted(h['past_runs'],key=lambda p:p['date'],reverse=True)[:1]
        if latest and latest[0].get('finish') is None:notes.append('前走は'+latest[0].get('status','結果未確認')+'、時計・原因は未確認。')
        notes.append('中央地方の級別比較は未校正のため仮想券は見送り。' if mixed else ('公式出馬表の近走から比較した仮想試験。' if basis=='VISIBLE_CURRENT_CARD_RECENT_RUNS' else '取得済み公式履歴による仮想試験。'))
        if card.get('race_day_revision'):
            going=card.get('going')
            cancel='、'.join(circ(n) for n in card.get('official_cancelled_numbers',[]))
            notes.append(f'公式馬場は{going}。補正・調教・状態は未評価。' if going else '馬場・調教・状態は未確認。')
            if cancel:notes.append(f'取消{cancel}。追加仮想券なし。')
        else:notes.append('当日の馬場や状態、調教映像は未確認。')
        return ''.join(notes)
    if n:texts.append(f'確認した直近のダート{n}走で三着以内は{good}回。')
    rr=sorted(h['past_runs'],key=lambda t:t['date'],reverse=True)
    if rr:
        q=rr[0];texts.append(f'前走は{q["venue"]}の{race_label(q)}で{q["field_size"]}頭中{q["finish"]}着。')
    if sum(c):texts.append(f'{card["venue"]}では{sum(c)}戦して{c[0]}勝、二着{c[1]}回、三着{c[2]}回。')
    else:texts.append(f'{card["venue"]}での出走実績はまだ確認できない。')
    if sum(d):texts.append(f'この競馬場の当該距離では{sum(d)}戦、三着以内は{sum(d[:3])}回。')
    else:texts.append('距離実績は未知数だ。')
    texts.append('近走の着順や安定感、コースと距離での成績を合わせて見た。')
    extra=(report or {}).get('extra_evidence',{})
    obs=next((x for x in extra.get('observations',{}).get('entries',[]) if x['number']==h['number']),{})
    workout=obs.get('workout')
    if workout and workout.get('splits',{}).get('3F') is not None:
        sec=workout['splits']['3F']
        texts.append(f'地方競馬公式サイト掲載の{workout["course"]}の{workout["date"][5:7]}月{workout["date"][8:10]}日の調教は上がり三ハロン{sec:.1f}秒。時計の事実を参考とし、他馬との単純比較はしない。')
        texts.append('馬場や当日の馬の状態はこれから確認したい。')
    else:texts.append('馬場や調教、当日の馬の状態は別に確認したい。')
    return ''.join(texts)
def brief(h,card,kind):
    n,g=stats(h);r=sorted(h['past_runs'],key=lambda p:p['date'],reverse=True)
    if kind=='rio':
        if r:
            last=r[0]; outcome=(str(last['finish'])+'着') if last.get('finish') is not None else last.get('status','結果未確認')
            return f'{name_with_no(h)}に注目。確認した最近の走りは{last["venue"]}で{outcome}、直近のダート{n}走では三着以内{g}回。近況から比較した。'
        return f'{name_with_no(h)}に関する過去走資料は未確認。'
    if kind=='ability':
        if r:return f'{name_with_no(h)}は近走のレースの格と頭数に対する着順を比較。確認した{n}走で三着以内は{g}回。'
        return f'{name_with_no(h)}の走りを示す資料が不足している。'
class Page:
    def __init__(self,cfg):
        self.cfg=cfg;self.pal=cfg['color_space']['palette'];self.black=C(self.pal['black']);self.white=C(self.pal['white'])
        self.red=C(self.pal['red']);self.teal=C(self.pal['teal']);self.rule=C(self.pal['rule'])
        self.im=Image.new('CMYK',(W,H),self.white);self.d=ImageDraw.Draw(self.im);self.fonts={};self.audit=[]
        if not features.check_feature('raqm'):raise RuntimeError('本来の縦組みにはRAQM必須')
    def font(self,s,bold=False,serif=False):
        key=(s,bold,serif)
        if key not in self.fonts:
            f=('NotoSerifCJK' if serif else 'NotoSansCJK')+('-Bold' if bold else '-Regular')+'.ttc'
            self.fonts[key]=ImageFont.truetype(str(FONTROOT/f),int(s),index=0)
        return self.fonts[key]
    def box(self,x1,y1,x2,y2,fill=None,outline=None,width=1):
        self.d.rectangle((int(x1),int(y1),int(x2),int(y2)),fill=fill,outline=outline,width=width)
    def line(self,x1,y1,x2,y2,w=3,col=None):
        self.d.line((int(x1),int(y1),int(x2),int(y2)),fill=col or self.rule,width=w)
    def vertical(self,t,cx,y,s,maxh,maxw,bold=False,col=None,serif=False,minsize=24,label=''):
        t=str(t);s=int(s);col=col or self.black
        while True:
            f=self.font(s,bold,serif);bb=self.d.textbbox((0,0),t,font=f,direction='ttb')
            ww=bb[2]-bb[0];hh=bb[3]-bb[1]
            if ww<=maxw and hh<=maxh:break
            s-=1
            if s<minsize:raise ValueError(f'文字が収まらない {label} {t}')
        x=cx-(bb[0]+bb[2])/2;yy=y-bb[1]
        assert cx-ww/2>=0 and cx+ww/2<=W and y>=0 and y+hh<=H
        self.d.text((x,yy),t,font=f,fill=col,direction='ttb')
        self.audit.append(dict(label=label,text=t,dir='ttb',size=s,bbox=[round(cx-ww/2),round(y),round(cx+ww/2),round(y+hh)]))
    def horizontal(self,t,cx,y,s,maxw,maxh,bold=False,col=None,minsize=23,label=''):
        t=str(t);col=col or self.black
        while True:
            f=self.font(s,bold);bb=self.d.textbbox((0,0),t,font=f)
            ww=bb[2]-bb[0];hh=bb[3]-bb[1]
            if ww<=maxw and hh<=maxh:break
            s-=1
            if s<minsize:raise ValueError(f'横組みが収まらない {label} {t}')
        self.d.text((cx-(bb[0]+bb[2])/2,y-bb[1]),t,font=f,fill=col)
        self.audit.append(dict(label=label,text=t,dir='ltr',size=s,bbox=[round(cx-ww/2),round(y),round(cx+ww/2),round(y+hh)]))
    def article(self,t,right,left,top,bottom,s=62,minsize=40,col=None):
        # Vertical Japanese columns; avoid punctuation as the first character of next column.
        t=fullwidth_num(t);s=int(s);col=col or self.black
        assert not any(bad in t for bad in self.cfg['reader_style']['internal_terms_prohibited'])
        while s>=minsize:
            f=self.font(s,serif=True);n=max(1,(bottom-top-10)//s);lines=[];i=0
            while i<len(t):
                j=min(len(t),i+n)
                if j<len(t) and t[j] in '、。）」』】！？”・':j-=1
                if j<=i:j=i+1
                lines.append(t[i:j]);i=j
            pitch=round(s*1.36);width=len(lines)*pitch
            if width<=right-left:break
            s-=1
        else:raise ValueError('記事本文が段組に収まらない')
        for j,l in enumerate(lines):
            self.vertical(l,right-pitch/2-j*pitch,top,s,bottom-top,pitch-7,serif=True,col=col,minsize=s-2,label='article')
        return width
def draw_front(page,cfg,card,report,snapshot,hs,created):
    p=page;rc=cfg['racecard'];pal=p.pal;n=len(hs)
    railw=352;edge=R-railw; vr=report.get('_paper_virtual_refs',[]); cardleft=L+(310 if vr else 0);cw=(edge-cardleft)/n
    # Top right masthead, no duplicated race-name headline.
    mw=410; p.box(R-mw,54,R,179,fill=C(cfg['masthead']['background']))
    p.horizontal(cfg['masthead']['text'],R-mw/2,71,75,mw-30,95,True,C(cfg['masthead']['foreground']),label='masthead')
    # Paper date is vertical; 2 digit time exceptions remain compact.
    p.vertical(fullwidth_num(int(card['post_time'][5:7]))+'月'+fullwidth_num(int(card['post_time'][8:10]))+'日',R-mw-32,52,25,158,43,minsize=20,label='date')
    p.vertical('当日差分' if card.get('race_day_revision') else '紙面試作',L+18,65,26,125,34,minsize=22,label='edition')
    p.vertical('参考比較' if report.get('draft_marks_only') else '予想試算',L+65,65,26,125,34,minsize=22,label='edition')
    if created>=datetime.fromisoformat(card['post_time']):
        p.vertical('発走前原本再現',L+104,50,21,151,28,minsize=19,label='edition')
    p.line(L,204,R,204,9,p.black)
    top=222;frame_end=294;number_end=363;id_end=1114;info_end=1265;mark_end=1451;end=1954
    # Right race info rail, adjacent #1.
    p.box(edge,top,R,end,fill=C([3,0,8,0]),outline=p.black,width=5)
    p.vertical(card['venue'],R-72,top+35,62,220,103,True,label='venue')
    p.horizontal(str(race_number(card))+'R',edge+110,top+35,82,170,104,True,label='race_no')
    p.horizontal(card['post_time'][11:16],edge+110,top+145,47,164,78,True,label='post')
    p.vertical('発走',edge+110,top+226,34,100,78,True,label='post_label')
    p.line(edge+20,top+335,R-20,top+335,6,p.black)
    try:
        p.vertical(card['name'],R-112,top+365,55,670,132,True,p.red,True,minsize=34,label='race_name')
    except ValueError:
        # Long official race names get two right-to-left columns, never truncate.
        title=card['name'].replace(' ','').replace('　','')
        boundary=re.search(r'[０-９0-9]+(?:歳|上)',title)
        split=boundary.start() if boundary and 5<boundary.start()<len(title)-3 else (len(title)+1)//2
        p.vertical(title[:split],R-78,top+365,51,670,82,True,p.red,True,minsize=32,label='race_name')
        p.vertical(title[split:],R-168,top+365,51,670,82,True,p.red,True,minsize=32,label='race_name_continued')
    p.vertical(('ダート' if card['surface']=='dirt' else '芝')+fullwidth_num(card['distance'])+'メートル',edge+65,top+365,34,600,70,True,label='distance')
    p.vertical(card.get('official_grade') or ('重賞' if '重賞' in card['name'] else '条件資料未確認'),edge+65,top+985,36,250,70,True,label='race_class')
    for i,t in enumerate(['本紙','りお','能力']):
        p.horizontal(t,edge+railw/2,info_end+5+i*61,33,railw-22,49,True,label='mark_label')
    p.line(edge,mark_end,R,mark_end,5,p.black)
    p.vertical('確認済近走' if card.get('history_basis') in ('DECEMBER_CSV_PARTIAL_WINDOW','ANNUAL_OFFICIAL_ARCHIVE_PARTIAL') else '前走',R-62,mark_end+25,52,210,90,True,label='last_run_label')
    p.vertical('開催・着順・時計',R-151,mark_end+25,31,430,75,label='last_run_label')
    p.vertical('騎手・馬体重・上がり',R-232,mark_end+25,31,460,75,label='last_run_label')
    maps=[mark_map(report['editor_rankings']),mark_map(report['readers'].get('rio',{}).get('ranking',[])),mark_map(report['readers'].get('ability',{}).get('ranking',[]))]
    if 'HOLD' in report.get('classification',''): maps=[{}, {}, {}]
    for pos,h in enumerate(hs):
        k=h['number'];a=edge-(pos+1)*cw;b=edge-pos*cw;x=(a+b)/2
        fcol=rc['frame_colors'][str(h['frame'])]
        p.box(a,top,b,frame_end,fill=C(fcol['bg']))
        p.horizontal(h['frame'],x,top+8,45,cw-10,54,True,C(fcol['fg']),label=f'frame_{k}')
        p.horizontal(k,x,frame_end+8,44,cw-8,53,True,label=f'num_{k}')
        ped=h['pedigree'];subw=cw*.29;midw=cw*.36
        p.vertical(ped['sire'],b-subw/2,number_end+18,42,id_end-number_end-30,subw-7,label=f'sire_{k}',minsize=30)
        p.vertical(h['name'],x,number_end+12,67,id_end-number_end-25,midw-7,True,label=f'horse_{k}',minsize=37)
        try:
            p.vertical(ped['dam']+'（'+(ped.get('damsire') or '母父未確認')+'）',a+subw/2,number_end+18,40,id_end-number_end-30,subw-7,label=f'dam_{k}',minsize=24)
        except ValueError:
            p.vertical(ped['dam'],a+subw*.75,number_end+18,32,id_end-number_end-30,subw*.5-3,label=f'dam_{k}',minsize=23)
            p.vertical('（'+(ped.get('damsire') or '母父未確認')+'）',a+subw*.25,number_end+18,30,id_end-number_end-30,subw*.5-3,label=f'damsire_{k}',minsize=22)
        p.horizontal(h['sex']+str(h['age'])+'　'+(f"{h['weight']:g}kg" if h.get('weight') is not None else '—'),x,id_end+9,31,cw-8,52,True,label=f'info_{k}')
        p.horizontal(h['jockey'],x,id_end+78,35,cw-9,63,True,label=f'jockey_{k}')
        for j,mm in enumerate(maps):
            mark=mm.get(k,'・');p.horizontal(mark,x,info_end+4+j*61,47,cw-20,55,True,p.red if mark=='◎' else p.black,label=f'mark_{k}')
        r=sorted(h['past_runs'],key=lambda a:a['date'],reverse=True)
        if r:
            q=r[0];co=rc['finish_colors'].get(str(q['finish']),rc['finish_colors']['other']);sz=45;yy=mark_end+5
            p.horizontal(q['date'][5:].replace('-','/')+' '+q['venue'],x,yy,29,cw-12,43,True,label=f'past_date_{k}')
            yy+=54;bl=a+9;br=bl+47
            if q['finish'] in (1,2,3):
                p.box(bl,yy,br,yy+43,fill=C(co['bg']),outline=C(co['fg']),width=4 if q['finish']==1 else 2)
                if q['finish']==2:p.box(bl+5,yy+5,br-5,yy+38,outline=C(co['fg']),width=1)
            finish_label=str(q['finish']) if q.get('finish') is not None else {'DNF':'中止','中止':'中止','失格':'失格'}.get(q.get('status'),'—')
            p.horizontal(finish_label,(bl+br)/2,yy+6,31,44,36,True,C(co['fg']),minsize=18,label=f'finish_{k}')
            # Full title only when it fits; compact race label is explicitly shortened with ellipsis, not clipped.
            title=race_label(q);maxw=cw-67
            if p.d.textlength(title,font=p.font(27,True))>maxw:
                while title and p.d.textlength(title+'…',font=p.font(27,True))>maxw:title=title[:-1]
                title=title+'…'
            p.horizontal(title,(br+b-7)/2,yy+5,27,maxw,42,True,minsize=23,label=f'past_race_{k}')
            yy+=56
            surf='障' if q.get('race_type')=='jump' else 'ダ' if q.get('surface')=='dirt' else '芝' if q.get('surface')=='turf' else '—'
            p.horizontal(surf+str(q['distance'])+' '+sj(q.get('going')),x,yy,30,cw-10,47,True,label=f'past_distance_{k}')
            yy+=52;p.horizontal(time_label(q.get('time')),x,yy,33,cw-10,44,True,label=f'past_time_{k}')
            yy+=53;p.horizontal(sj(q.get('jockey')),x,yy,30,cw-10,44,label=f'past_jockey_{k}')
            yy+=51;p.horizontal((f"{q['weight']:g}kg" if q.get('weight') is not None else '斤—')+' '+(str(q['bodyweight']) if q.get('bodyweight') is not None else '馬—'),x,yy,28,cw-10,41,label=f'past_weights_{k}')
            yy+=51;p.horizontal(f"{q['field_size']}頭 "+(str(q['popularity'])+'人気' if q.get('popularity') is not None else '人気—'),x,yy,27,cw-10,40,label=f'past_field_{k}')
            yy+=51;p.horizontal('上 '+(f"{q['agari']:.1f}" if q.get('agari') is not None else '—'),x,yy,34,cw-10,45,True,label=f'past_agari_{k}')
            yy+=48;p.horizontal('-'.join(map(str,q.get('positions',[]))) or '通過—',x,yy,24,cw-10,40,label=f'past_position_{k}')
        else:p.vertical('初出走' if card.get('ability_trial_facts') and h.get('career')==[0,0,0,0] else '前走資料未収集',x,mark_end+22,36,end-mark_end-38,cw-15,label=f'past_missing_{k}')
        p.line(a,top,a,end,5 if pos==n-1 or hs[pos+1]['frame']!=h['frame'] else 2,p.rule)
    for yy in [top,frame_end,number_end,id_end,info_end,info_end+61,info_end+122,mark_end,end]:
        p.line(cardleft,yy,edge,yy,6 if yy in (top,number_end,id_end,mark_end,end) else 2,p.black if yy in (top,end) else p.rule)
    if vr:
        p.box(L,top,cardleft,end,fill=C([0,0,2,0]),outline=p.black,width=5)
        p.horizontal('記者の仮想買い目',L+155,top+15,28,285,55,True,label='virtual_edge_heading')
        for j,item in enumerate(vr):
            yy=top+86+j*int((end-top-100)/len(vr))
            p.line(L,yy,cardleft,yy,2,p.rule)
            for i,part in enumerate(item['text'].split('／')):
                p.vertical(part,cardleft-45-i*60,yy+6,30,225,55,True,minsize=19,label='virtual_edge_'+item['submission_id'])
            # Internal ID retained in receipt, never printed in reader paper.
    # Editorial typographic hierarchy: one large main story, one real visual, short independent comments.
    ranks=report['editor_rankings'];by={h['number']:h for h in hs};y=end+44;footer=H-122
    if not ranks and card.get('ability_trial_facts'):
        t=card['ability_trial_facts'];p.vertical('新馬七頭の試験時計',R-105,y+32,108,1990,210,True,p.red,True)
        p.article('全頭が初出走。実戦成績はまだない。公式試験の馬名・年齢・厩舎が一致する資料を十三件確認。検査と実戦は別物のため印・仮想買い目は見送る。',R-265,2500,y+45,footer-140,63,minsize=49)
        p.line(2430,y,2430,footer-75,5,p.rule)
        p.vertical('確認した最新の時計',2350,y+25,72,950,115,True,p.teal,True)
        p.article('距離、場所、馬場、時期、試験区分が異なる時計を順位にはしない。馬名・年齢・厩舎一致。試験欄の個体ＩＤなし。映像未視聴。',2225,1850,y+30,footer-130,49,minsize=38)
        # Compact seven-column individual evidence, horse-number order, not a ranking.
        xright=1800;left=L+35;cw=(xright-left)/7
        for i,h in enumerate(hs):
            x=xright-(i+.5)*cw;rs=sorted([q for q in t if q['number']==h['number']],key=lambda q:q['date'],reverse=True);q=rs[0]
            p.line(x+cw/2,y+15,x+cw/2,y+1220,3,p.rule)
            p.vertical(name_with_no(h),x,y+25,44,660,cw-16,True,minsize=32)
            p.horizontal(q['date'][5:].replace('-','/'),x,y+720,34,cw-9,52,True)
            p.vertical(q['venue']+'・'+(q['going'] or '馬場不明'),x,y+790,36,260,cw-12,minsize=30)
            p.horizontal(str(q['distance'])+'m',x,y+1080,34,cw-9,52,True)
            p.horizontal(f"{q['time_seconds']:.1f}秒",x,y+1150,35,cw-7,48,True)
            p.vertical(q['category'],x,y+1220,34,230,cw-13,minsize=26)
            p.vertical(q['pass_status'] or '合否なし',x,y+1480,29,220,cw-10,minsize=23)
        p.line(left,y+1760,xright,y+1760,5,p.black)
        p.vertical('同日の二頭',xright-66,y+1790,52,430,105,True,p.red,True)
        p.article('十二月二十二日、園田千四百メートル稍重の能力検査で⑤クリコロバスト一分三十七秒五、⑦テクノセンリ一分三十七秒六。ともに合格。差は〇・一秒だが、実戦の優劣は断定しない。',xright-190,left,y+1795,footer-70,53,minsize=36)
        p.line(L,footer,R,footer,7,p.black)
        p.vertical('当日情報',L+80,footer+8,23,100,35,minsize=20);p.vertical('未反映',L+45,footer+8,23,100,35,minsize=20)
        p.horizontal(datetime.fromisoformat(snapshot['saved_at']).astimezone(timezone(timedelta(hours=9))).strftime('%H:%M'),R-100,footer+18,29,180,60,True)
        return
    if not ranks:
        p.vertical('比較資料が不足',R-145,y+50,123,1400,260,True,p.red,True)
        missing=report.get('archive_coverage',{}).get('missing',[])
        names='、'.join(circ(m['number'])+m['name'] for m in missing)
        body=(f'{names}の直近比較資料が不足している。' if names else '全頭を同じ条件で評価する資料がそろっていない。')+'確認できない項目は推測せず、全頭の予想印と仮想買い目を見送る。'
        p.article(body,R-330,1850,y+80,y+1400,s=65,minsize=46)
        p.line(1740,y,1740,footer-20,4,p.rule)
        p.vertical('確認できた近走データ',1660,y+30,65,1200,115,True,p.teal,True)
        # Illustration of available evidence, in horse-number order, not a ranking.
        selected=[h for h in hs if data_records(h)][:3]
        for j,h in enumerate(selected):
            x=1450-j*430;n3=sum(q['finish']<=3 for q in data_records(h));n=len(data_records(h))
            p.vertical(name_with_no(h),x,y+55,48,900,120,True,minsize=34)
            p.box(x-55,y+1700-n*105,x+55,y+1700,fill=C([8,2,0,4]),outline=p.rule,width=3)
            if n3:p.box(x-55,y+1700-n3*105,x+55,y+1700,fill=p.teal)
            p.horizontal(f'{n3}/{n}',x,y+1720,45,180,68,True)
        p.article(('確認できた馬番順の三頭を例示。直近ダート走で三着以内／確認走の回数。全馬比較や予想印ではない。' if selected else '比較に使える実走資料なし。追加資料を確認するまで評価を見送る。'),1680,L+30,y+1900,footer-80,54,minsize=36)
        p.line(L,footer,R,footer,7,p.black)
        p.vertical('当日情報',L+80,footer+8,23,100,35,minsize=20);p.vertical('未反映',L+45,footer+8,23,100,35,minsize=20)
        p.horizontal(datetime.fromisoformat(snapshot['saved_at']).astimezone(timezone(timedelta(hours=9))).strftime('%H:%M'),R-100,footer+18,29,180,60,True)
        return
    lead=by[ranks[0]['number']];rr=stats(lead);main_left=1360;main_right=R
    p.line(main_left,y,main_left,footer-20,4,p.rule)
    p.vertical('本紙',R-70,y+20,60,300,122,True,p.teal,True)
    lead_run=sorted(lead['past_runs'],key=lambda p:p['date'],reverse=True)
    if rr[1]>=3:
        claim='近'+japanese(rr[0])+'走で'+japanese(rr[1])+'度好走'
    elif lead_run and lead_run[0]['finish']==1:
        claim='確認走で勝利' if report.get('draft_marks_only') else '前走勝ちの勢い'
    elif lead_run and lead_run[0].get('finish') is not None and lead_run[0]['finish']<=3:
        claim=('確認走' if report.get('draft_marks_only') else '前走')+japanese(lead_run[0]['finish'])+'着に注目'
    elif lead_run and lead_run[0].get('finish') is None:claim='前走中止、資料を確認' if lead_run[0].get('status') in ('DNF','中止') else '前走結果を確認'
    else:claim='条件適性に注目'
    p.vertical(claim,R-70,y+285,91,1160,122,True,p.red,True,label='headline_sub')
    p.vertical(name_with_no(lead),R-247,y+25,150,2030,215,True,p.black,True,label='headline')
    p.article(article(lead,card,report),R-400,main_left+36,y+25,y+1450,88,minsize=60)
    # Under the main story, a compact other candidate's article, positioned by editorial hierarchy.
    sub_y=y+1530;p.line(main_left+26,sub_y,R-28,sub_y,5,p.rule)
    if len(ranks)>1:
        other=by[ranks[1]['number']];p.vertical('本紙のもう一頭' if ranks[1]['score']==ranks[0]['score'] else '相手候補',R-83,sub_y+30,68,600,135,True,p.teal,True)
        o_n,o_good=stats(other)
        o_run=sorted(other['past_runs'],key=lambda p:p['date'],reverse=True)
        c=other.get('course') or [0,0,0,0];dr=other.get('distance_record') or [0,0,0,0];pair=other.get('official_current_pair_record') or [0,0,0,0]
        txt=f'{name_with_no(other)}も比較する。'
        if o_run:
            q=o_run[0];label=str(q['finish'])+'着' if q.get('finish') is not None else q.get('status','結果未確認')
            txt+=f'前走は{q["venue"]}の{race_label(q)}で{label}。' 
        txt+=f'近{japanese(o_n)}走のダート成績は三着以内{japanese(o_good)}回。'
        if sum(dr):txt+=f'確認期間中の{card["venue"]}同距離では{japanese(sum(dr))}戦して三着以内{japanese(sum(dr[:3]))}回。'
        else:txt+='同距離は未経験。' if isinstance(other.get('distance_record'),list) else '同距離の実績は未確認。'
        if sum(pair):txt+=f'今回の{other["jockey"]}騎手との組み合わせでは{japanese(sum(pair))}戦して{japanese(sum(pair[:3]))}度、三着以内に入っている。'
        else:txt+='今回の騎手とは未騎乗。' if isinstance(other.get('official_current_pair_record'),list) else '今回の騎手との組み合わせ実績は未確認。'
        p.article(txt,R-160,main_left+850,sub_y+37,footer-70,69,minsize=43)
        # Actual same-pair records in the unused strip, written as a vertical newspaper sidebar.
        pair_right=main_left+790;pair_left=main_left+44
        p.line(pair_right+18,sub_y+27,pair_right+18,footer-70,3,p.rule)
        p.vertical('騎手とのコンビ実績',pair_right-38,sub_y+35,50,720,76,True,p.red,True,label='pair_title')
        for j,trial in enumerate(ranks[:3]):
            ph=by[trial['number']];cx=pair_right-145-j*188
            pp=ph.get('official_current_pair_record')
            p.vertical(name_with_no(ph),cx,sub_y+38,39,585,155,True,label='pair_horse')
            p.vertical(ph['jockey'],cx,sub_y+575,37,200,140,label='pair_jockey')
            p.horizontal((f'{sum(pp[:3])}/{sum(pp)}' if pp and sum(pp) else '未騎乗' if pp is not None else '—'),cx,sub_y+790,42,170,75,True,label='pair_stat')
        pair_counts=[(by[t['number']],by[t['number']].get('official_current_pair_record')) for t in ranks[:3]]
        known=[(h,pp) for h,pp in pair_counts if pp and sum(pp)]
        pair_text='三着以内／騎乗数。'
        if known:
            mh,mr=max(known,key=lambda x:sum(x[1]));pair_text+=f'この三頭では{name_with_no(mh)}の{japanese(sum(mr))}戦が最多。'
        if any(pp is not None and not sum(pp) for _,pp in pair_counts):pair_text+='未騎乗は割合なし。'
        if any(pp is None for _,pp in pair_counts):pair_text+='騎乗歴未確認は未知数。'
        p.article(pair_text,pair_right-110,pair_left,sub_y+910,footer-24,33,minsize=29)
    # A chart with observed numerator/denominator, not projected probability.
    use_distance=bool(report.get('extra_evidence')) and any(sum(by[q['number']].get('distance_record') or []) for q in ranks[:3])
    chart_title='同場同距離の三着内' if use_distance else '近走の三着以内'
    p.vertical(chart_title,main_left-72,y+30,76,900,120,True,p.red,True,label='chart_title')
    chartleft=L+35;chartend=main_left-180;charttop=y+70;chartbottom=y+850
    chart=[(by[r['number']],*stats(by[r['number']])) for r in ranks[:3]]
    if use_distance:
        chart=[(h,sum(h.get('distance_record') or []),sum((h.get('distance_record') or [])[:3])) for h,_,_ in chart]
    graphw=(chartend-chartleft)/len(chart);baseline=chartbottom
    p.line(chartleft,baseline,chartend,baseline,4,p.black)
    for idx,(h,total,good) in enumerate(chart):
        # Read from right to left, align with horsecard. Scale in actual observed runs.
        cx=chartend-(idx+.5)*graphw;barw=min(104,graphw*.42)
        unit=115 if not use_distance else (575/max(total,1))
        if total:
            p.box(cx-barw/2,baseline-total*unit,cx+barw/2,baseline,fill=C([8,2,0,4]),outline=p.rule,width=3)
            if good:p.box(cx-barw/2,baseline-good*unit,cx+barw/2,baseline,fill=p.teal)
        p.horizontal(f'{good}/{total}' if total else '—',cx,baseline-total*unit-55,45,graphw-10,50,True,label='chart_value')
        p.vertical(name_with_no(h),cx,baseline+32,48,610,graphw-20,True,label='chart_name')
    note='同場同距離の三着内実績。棒の濃い部分は割合、数字は三着内／出走。少数例で適性は断定しない。' if use_distance else '確認したダート直近五走の成績。濃い部分は三着以内、薄い部分はその他。勝率の予測ではない。出走回数も合わせて読みたい。'
    incidents=[e for e in report.get('extra_evidence',{}).get('incidents',[]) if e.get('official_incident_refs')]
    for e in incidents[:1]:
        if any(x.get('role')=='AFFECTED' for x in e['official_incident_refs']):
            fact=next(x for x in e['official_incident_refs'] if x.get('role')=='AFFECTED')
            incident_day=str(fact.get('prior_race_id',''))[:8]
            recent=sorted(by[e['number']]['past_runs'],key=lambda h:h['date'],reverse=True)
            when='前走' if recent and recent[0]['date'].replace('-','')==incident_day else '過去走'
            official='ＪＲＡ' if 'jra.go.jp' in fact.get('source','') else '主催者'
            note+=f'【{when}裁決】{circ(e["number"])}{e["name"]}は{official}公式記録上の被害馬。影響の大きさは未確認。'
    p.article(note,chartend,chartleft,baseline+620,baseline+1000,54,minsize=38)
    row_y=y+1910;p.line(L,row_y,main_left-27,row_y,4,p.rule)
    full_agari=report['readers'].get('agari',{}).get('ranking',[])
    has_verified_agari=bool(full_agari and any(e.get('comparison_scope') in ('OFFICIAL_COMPLETE_FIELD','OFFICIAL_FINISHERS_ALL') and e.get('observed_rivals',0)>=2 for e in full_agari[0].get('evidence',[])))
    readers=[('rio','りおの視点','rio'),('agari','末脚に注目','agari') if has_verified_agari else ('ability','能力担当','ability')]
    for i,(role,label,kind) in enumerate(readers):
        candidates=report['readers'].get(role,{}).get('ranking',[])
        if not candidates:continue
        h=by[candidates[0]['number']]
        slot_right=main_left-43-i*(main_left-L)/2
        slot_left=slot_right-(main_left-L)/2+26
        p.vertical(label,slot_right-39,row_y+25,49,465,67,True,p.teal,True)
        if kind=='agari':
            fact=next(e for e in candidates[0]['evidence'] if e.get('comparison_scope') in ('OFFICIAL_COMPLETE_FIELD','OFFICIAL_FINISHERS_ALL') and e.get('observed_rivals',0)>=2)
            scope='同じ過去レースで完走馬'+japanese(fact['observed_rivals'])+'頭を比較した。'
            fastest='最速の時計だった。' if fact.get('percentile')==1 else '相対的な末脚を参考にした。'
            sentence=f'{name_with_no(h)}。{fact["venue"]}の過去レースで最後の六百メートルを{fact["agari"]:.1f}秒。'+scope+fastest
        else:sentence=brief(h,card,kind)
        pair=h.get('official_current_pair_record')
        if kind=='rio' and pair:
            if sum(pair):sentence+=f'{h["jockey"]}騎手とは{japanese(sum(pair))}戦。三着以内{japanese(sum(pair[:3]))}回。'
            else:sentence+='今回の騎手との騎乗実績はまだない。'
        if kind=='ability':
            rec=h.get('career') or [0,0,0,0]
            if sum(rec):sentence+=f'通算{japanese(sum(rec))}戦で三着以内{japanese(sum(rec[:3]))}回。'
        if vr:
            target='りお' if role=='rio' else '高梨慧' if role=='agari' else '堂前岳'
            entry=next((e for e in vr if e['person']==target),None)
            if entry:sentence+=' 仮想券は見送り。' if '見送り' in entry['text'] else ' 仮想買い目は馬柱横に記載。'
        p.article(sentence,slot_right-82,slot_left,row_y+25,footer-70,52,minsize=37)
    # The footer is mostly vertical; time and PDF formatting metadata separately in the receipt.
    p.line(L,footer,R,footer,7,p.black)
    # Date and data status in Japanese vertical labels; narrow horizontal numeric receipt time is compact exception.
    p.horizontal(datetime.fromisoformat(snapshot['saved_at']).astimezone(timezone(timedelta(hours=9))).strftime('%H:%M'),R-100,footer+18,29,180,60,True,label='forecast_time')
    p.vertical('保存',R-242,footer+17,27,75,45,label='save_label')
    p.horizontal('1',W/2,footer+18,31,60,60,True,label='page_num')
    p.vertical('当日情報',L+80,footer+12,23,100,35,minsize=22,label='forecast_note')
    p.vertical('未反映',L+45,footer+12,23,100,35,minsize=22,label='forecast_note')
    p.vertical('出典地方競馬',L+150,footer+8,17,108,24,minsize=16,label='source_note')
    p.vertical('情報サイト',L+125,footer+8,17,108,24,minsize=16,label='source_note')

def render(spec, config, out):
    spec=Path(spec);out=Path(out);cp=spec/'card.json';rp=spec/'forecast.json';sp=spec/'snapshot.json'
    cfg=read(config);card=read(cp);report=read(rp);snap=read(sp)
    hs=preflight(card,report,snap,cp,rp,cfg)
    lp=spec/'ledger.json'; virtual_refs=[]
    if lp.exists():
        from virtual_ledger import reference_lines
        led=read(lp)
        if led['forecast_hash']!=digest(report) or led['card_hash']!=digest(card) or led['forecast_run_id']!=report['run_id']:raise ValueError('ledger reference mismatch')
        virtual_refs=reference_lines(led);report['_paper_virtual_refs']=virtual_refs
    if out.exists() or out.with_suffix('.png').exists() or out.with_suffix('.receipt.json').exists():raise FileExistsError(out)
    created=datetime.now(timezone.utc);status='PREOFF_LAYOUT_PROOF' if created<datetime.fromisoformat(card['post_time']) else 'POSTOFF_LAYOUT_REPRODUCTION_OF_PREOFF_FORECAST'
    p=Page(cfg);draw_front(p,cfg,card,report,snap,hs,created)
    out.parent.mkdir(parents=True,exist_ok=True)
    temp=out.with_suffix('.tmp.pdf')
    if temp.exists():raise FileExistsError(temp)
    save_cmyk_pdf(p.im,temp,DPI)
    completed=datetime.now(timezone.utc)
    if status=='PREOFF_LAYOUT_PROOF' and completed>=datetime.fromisoformat(card['post_time']):
        # A drawing that crosses the cutoff is explicitly reproduced rather than reported as pre-off.
        created=completed;status='POSTOFF_LAYOUT_REPRODUCTION_OF_PREOFF_FORECAST'
        p=Page(cfg);draw_front(p,cfg,card,report,snap,hs,created);save_cmyk_pdf(p.im,temp,DPI)
        completed=datetime.now(timezone.utc)
    temp.rename(out)
    rgb=p.im.convert('RGB');rgb.resize((1404,1984)).save(out.with_suffix('.png'))
    receipt=dict(config_version=cfg['schema_version'],config_sha256=sha(config),race_id=card['race_id'],card_sha256=sha(cp),forecast_sha256=sha(rp),snapshot_sha256=sha(sp),run_id=report['run_id'],forecast_saved_at=snap['saved_at'],post_time=card['post_time'],paper_generated_at=completed.isoformat(),classification=status,field=len(hs),page_size_px=[W,H],dpi=DPI,color_mode='CMYK',front_past_runs=1,source_immutable=True,virtual_ledger_sha256=sha(lp) if lp.exists() else None,virtual_edge_refs=virtual_refs,virtual_column_refs=[e for e in virtual_refs if e['person'] in ('りお','堂前岳')],snapshot_origin=snap.get('snapshot_origin','native_preoff_snapshot'),grade=card.get('official_grade'),unavailable_rail_fields=[k for k in ('turn','age_condition','weight_condition') if not card.get(k)],paper_status='UNAPPROVED_DEVELOPMENT_PROOF',font_audit=p.audit,limitations=['CMYK ICC印刷プロファイル・実機校正未実施','映像・写真資料未確認につき実馬写真未掲載','確認済出典の不足項目は補わず','長い前走名は欄内で略記。完全名は原本参照。'])
    with out.with_suffix('.receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
    return receipt
def main():
    a=argparse.ArgumentParser();a.add_argument('--snapshot-dir',required=True);a.add_argument('--config',default=str(Path(__file__).with_name('mpaper_editorial_20261230.json')));a.add_argument('--out',required=True)
    x=a.parse_args();receipt=render(x.snapshot_dir,x.config,x.out);print({k:receipt[k] for k in ('race_id','field','classification','paper_generated_at','paper_status')})
if __name__=='__main__':main()
