"""Original PRISM vertical-rl A3 fact-only update, no forecast or wager."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from PIL import Image
import json,hashlib,argparse
from render_raceday_v070 import Page,W,H,L,R,DPI,C,fullwidth_num
from lossless_cmyk import save_cmyk_pdf
def read(p):return json.loads(Path(p).read_bytes())
def sh(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def render(facts,config,output,tag='当日追補',page_no=4):
    d=read(facts);cfg=read(config);p=Page(cfg);assert d['classification']=='PREOFF_OFFICIAL_REFERENCE_FACTS_NO_NEW_MODEL_OR_TICKETS'
    rr=[r for r in d['races'] if any(h['weight_changed'] for h in r['entries'])]
    assert len(rr)==2 and all(len(r['entries'])==r['active']<=18 for r in rr), 'Two-race update page requires complete visible card rows.'
    nh=sum(len(r['entries']) for r in rr);venues=list(dict.fromkeys([r['venue'] for r in rr]+[r['venue'] for r in d['races']]))
    assert len(venues)==3,'Three-venue status panel template'
    priorat=datetime.fromisoformat(d['previous_observed_at']).astimezone(timezone(timedelta(hours=9)))
    assert all(h['bodyweight_kg'] is not None for r in rr for h in r['entries'])
    now=datetime.now(timezone.utc)
    # Never present a paper retrospectively as available before the off.
    jst=timezone(timedelta(hours=9));latest=datetime.fromisoformat(d['odds_observed_at']).astimezone(jst)
    raceat=datetime.fromisoformat(d['race_observed_at']).astimezone(jst)
    assert now<min(datetime.fromisoformat(r['post_time']) for r in rr)
    p.box(R-410,54,R,179,fill=C(cfg['masthead']['background']))
    p.horizontal(cfg['masthead']['text'],R-205,71,75,380,95,True,C(cfg['masthead']['foreground']))
    p.vertical(fullwidth_num(int(latest.month))+'月'+fullwidth_num(int(latest.day))+'日',R-452,52,25,156,40,minsize=20)
    p.vertical(tag,L+28,58,27,130,43,minsize=21);p.line(L,204,R,204,8,p.black)
    # Main headline on right, distinct colors for actual data rather than opinions.
    p.box(L+20,225,R-20,520,fill=C([4,0,9,0]),outline=p.black,width=3)
    p.vertical('馬体重発表',R-105,242,54,255,100,True,p.teal,True,minsize=45)
    p.article('・'.join(r['venue']+str(int(r['race_id'][-2:]))+'R' for r in rr)+f'の全{nh}頭。前日版の印・仮想券はそのまま、公式の馬体重・単勝オッズを別記する。',R-230,R-1170,243,497,s=39,minsize=34)
    # Large data callouts in an otherwise open headline area.
    for cx,number,label in [(L+500,str(nh),'馬体重発表頭数'),(L+1180,str(d['active']),'出走予定頭数'),(L+1860,str(d['new_cancellations_since_previous']),'新規取消')]:
        p.box(cx-280,245,cx+280,500,fill=p.white,outline=p.rule,width=3)
        p.horizontal(number,cx-60,275,122,360,150,True,p.teal)
        p.vertical(label,cx+196,262,31,220,57,bold=True,minsize=25)
    # Two complete data blocks; horse names and direction right-to-left.
    for i,r in enumerate(rr):
        top=570+i*1550;bottom=top+1460;rail=395;edge=R-rail;n=len(r['entries']);cw=(edge-L)/n
        p.box(edge,top,R,bottom,fill=C([5,0,8,0]),outline=p.black,width=4)
        p.horizontal(str(int(r['race_id'][-2:]))+'R',R-100,top+30,100,180,110,True,col=p.red)
        p.horizontal(r['post_time'][11:16],R-100,top+155,60,185,76,True)
        p.vertical(r['name'].replace('　',''),R-85,top+240,46,670,110,True,p.teal,True,minsize=31)
        p.vertical(r['venue']+'・'+fullwidth_num(r['distance'])+'メートル',R-206,top+250,40,670,70,True,minsize=33)
        p.vertical('晴・重' if (r['weather'],r['going'])==('晴','重') else r['weather']+'・'+r['going'],R-300,top+260,40,390,69)
        labels=[('馬体重 kg',top+935),('前走比 kg',top+1035),('単勝オッズ',top+1135),('人気（暫定）',top+1235)]
        for lab,y in labels:p.horizontal(lab,edge+rail/2,y+20,40,rail-20,66,True,minsize=34)
        for pos,h in enumerate(r['entries']):
            a=edge-(pos+1)*cw;b=edge-pos*cw;x=(a+b)/2
            fcol=cfg['racecard']['frame_colors'][str(h['frame'])]
            p.box(a,top,b,top+75,fill=C(fcol['bg']))
            p.horizontal(h['frame'],x,top+7,49,cw-13,60,True,C(fcol['fg']),label=f'r{i}_frame_{h["number"]}')
            p.horizontal(h['number'],x,top+90,50,cw-12,65,True,label=f'r{i}_num_{h["number"]}')
            p.vertical(h['horse'],x,top+190,65,710,cw-24,True,serif=True,minsize=45,label=f'r{i}_horse_{h["number"]}')
            p.horizontal(h['bodyweight_kg'],x,top+955,50,cw-13,66,True,label=f'r{i}_weight_{h["number"]}')
            w=h['bodyweight_change_kg'];txt=f'{w:+d}' if w else '0'
            p.horizontal(txt,x,top+1055,48,cw-13,65,True,label=f'r{i}_change_{h["number"]}')
            p.horizontal(h['single_odds_raw'] if h['odds_valid_for_display'] else '未',x,top+1155,46,cw-13,65,True,label=f'r{i}_odds_{h["number"]}')
            p.horizontal(h['popularity_raw'] if h['odds_valid_for_display'] else '未',x,top+1255,45,cw-13,65,True,label=f'r{i}_pop_{h["number"]}')
            # Neutral change bars show sign/magnitude only (not quality).
            center=(a+b)/2;yy=top+1390;span=(cw-32)/2;assert abs(w)<=40
            p.line(a+14,yy,b-14,yy,3)
            p.line(center,yy-20,center,yy+20,4,p.black)
            size=span*abs(w)/max(15,max(abs(q['bodyweight_change_kg']) for q in r['entries']))
            if w:p.box(min(center,center+size*(1 if w>0 else -1)),yy-14,max(center,center+size*(1 if w>0 else -1)),yy+14,fill=C([52,15,5,10]) if w>0 else C([5,40,55,15]))
            p.line(a,top,a,bottom,3,p.rule)
        for y in (top,top+75,top+165,top+925,top+1025,top+1125,top+1225,top+1325,bottom):p.line(L,y,R,y,4,p.black)
        p.horizontal('前走比',edge+rail/2,top+1370,32,rail-25,42,True)
    p.line(L,3650,R,3650,6,p.black)
    p.vertical('編集部から',R-92,3680,64,760,100,True,p.teal,True)
    txt=f"地方競馬公式情報、馬体重は{raceat:%H時%M分}、オッズは{latest:%H時%M分}取得時点。{d['race_count']}レース、登録{d['registered']}頭、{d['cancellations']}頭取消。{priorat:%H時%M分}以降、新たな取消{d['new_cancellations_since_previous']}件。馬場は観測事実。オッズは刻々変動し、未校正の予想根拠にはしない。増減だけで仕上がりの良否は判断しない。追加の仮想券はなく、前日登録は{d['original_points']}点のまま。"
    p.article(txt,R-190,R-1180,3685,4640,s=49,minsize=41)
    # Whole-day fact overview, distinct from the two early race cards.
    start=L+810;end=R-1210
    p.box(start,3680,end,4695,outline=p.rule,width=4)
    p.vertical('開催状況',end-75,3705,55,590,92,True,p.teal)
    for j,venue in enumerate(venues):
        series=[r for r in d['races'] if r['venue']==venue]
        live=sum(r['active'] for r in series);reg=sum(r['registered'] for r in series)
        good=sum(h['odds_valid_for_display'] for r in series for h in r['entries'])
        b0=sum(h['bodyweight_kg'] is not None for r in series for h in r['entries'])
        x=end-200-j*325
        p.vertical(venue,x,3705,50,200,90,True)
        p.vertical(series[0]['weather']+'・'+series[0]['going'],x,3920,35,220,75)
        p.horizontal(f'{live}/{reg}',x,4180,42,300,65,True)
        p.horizontal(f'{b0}頭',x,4310,43,280,65,True)
        p.horizontal(f'{good}/{live}',x,4460,43,280,65,True)
        p.line(x-135,4545,x+135,4545,18,C([8,4,2,0]))
        p.line(x-135,4545,x-135+270*good/live,4545,18,p.teal)
    p.vertical('予定／登録',start+35,4155,27,160,52,minsize=21)
    p.vertical('単勝有効',start+35,4460,27,160,52,minsize=21)
    p.horizontal('馬体重公表済',end-525,4383,30,600,45,True)
    p.horizontal('単勝の表示可能数',end-525,4583,29,630,46,True)
    p.line(L+770,3665,L+770,4700,3)
    p.vertical('図の見方',L+690,3688,48,430,73,True,p.black)
    p.article('増減バーは中央がゼロ。右が増、左が減。色や長さは優劣を示さない。馬番順で掲載。',L+610,L+40,3690,4630,s=43,minsize=38)
    p.line(L,4760,R,4760,5,p.black)
    p.horizontal('当日公式データ別紙｜予想原本維持｜実購入なし',W/2,4790,48,R-L-100,75,True)
    p.horizontal(str(page_no),R-26,4870,34,50,50,True)
    # All text bounding boxes must be within page. Names and data completeness.
    for a in p.audit:
        x0,y0,x1,y1=a['bbox'];assert 0<=x0<=x1<=W and 0<=y0<=y1<=H,a
    names=[a for a in p.audit if '_horse_' in a['label']];assert len(names)==nh
    assert [a['text'] for a in names]==[h['horse'] for r in rr for h in r['entries']]
    output=Path(output);save_cmyk_pdf(p.im,output,DPI)
    p.im.convert('RGB').resize((1404,1984)).save(output.with_suffix('.png'))
    receipt=dict(classification='PREOFF_FACT_ONLY_SUPPLEMENT_NO_MODEL_UPDATE_NO_NEW_TICKETS',facts_sha256=sh(facts),config_sha256=sh(config),pdf_sha256=sh(output),observed_odds=d['odds_observed_at'],paper_generated_at=now.isoformat(),race_ids=[r['race_id'] for r in rr],horses=nh,dimensions=[W,H],dpi=DPI,color_space='DeviceCMYK',font_audit=p.audit,paper_status='PENDING_VISUAL_REVIEW')
    with output.with_suffix('.receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('facts');a.add_argument('config');a.add_argument('output');q=a.parse_args();render(q.facts,q.config,q.output)
