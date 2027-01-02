"""Vertical A3 newspaper fact sheet; only changed bodyweight races pre-off."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from render_raceday_v070 import Page,W,H,L,R,DPI,C,fullwidth_num,read,sha
from lossless_cmyk import save_cmyk_pdf
from nar_result_adapter_v070 import stamp
from race_day_delta_v070 import put
def render(source,cfg_path,out,*,now=None):
 d=read(source);cfg=read(cfg_path);p=Page(cfg);now=now or datetime.now(timezone.utc)
 assert d['classification']=='PREOFF_CHANGED_FACTS_NO_NEW_MODEL_OR_TICKETS'
 rr=sorted([r for r in d['changed_races'] if any(h['weight_updated'] for h in r['entries']) and now<stamp(r['post_time'])],key=lambda r:stamp(r['post_time']))
 assert 1<=len(rr)<=3
 total=sum(len(r['entries']) for r in rr)
 assert all(h['bodyweight_kg'] is not None for r in rr for h in r['entries'])
 p.box(R-410,54,R,179,fill=C(cfg['masthead']['background']));p.horizontal(cfg['masthead']['text'],R-205,71,75,380,95,True,C(cfg['masthead']['foreground']))
 t=stamp(d['race_capture_at']).astimezone(timezone(timedelta(hours=9)));p.vertical(fullwidth_num(t.month)+'月'+fullwidth_num(t.day)+'日',R-452,52,25,154,40,minsize=20)
 p.vertical('当日追補',L+28,58,27,130,43,minsize=21);p.line(L,204,R,204,8,p.black)
 p.box(L,225,R,600,fill=C([4,0,9,0]),outline=p.black,width=4)
 p.vertical('馬体重発表',R-105,240,62,345,96,True,p.teal,True,minsize=53)
 p.article('・'.join(r['venue']+str(int(r['race_id'][-2:]))+'Ｒ' for r in rr)+f'の出走予定{total}頭。前日印の変更なし。増減と観測時点の単勝オッズを別記。',R-220,R-1600,250,570,s=47,minsize=37)
 for cx,value,label in [(L+440,total,'馬体重発表'),(L+1120,len(rr),'掲載レース')]:
  p.box(cx-290,245,cx+290,570,fill=p.white,outline=p.rule,width=3);p.horizontal(str(value),cx-40,282,120,380,135,True,p.teal);p.vertical(label,cx+210,265,36,280,60,bold=True,minsize=30)
 height=(4600-645)/len(rr)
 for i,r in enumerate(rr):
  top=645+i*height;bottom=top+height-24;rail=360;edge=R-rail;n=len(r['entries']);cw=(edge-L)/n
  p.box(edge,top,R,bottom,fill=C([4,0,9,0]),outline=p.black,width=4)
  p.horizontal(r['venue']+str(int(r['race_id'][-2:]))+'R',edge+rail/2,top+15,62,rail-24,85,True,p.red)
  p.horizontal(stamp(r['post_time']).strftime('%H:%M'),edge+rail/2,top+105,44,rail-25,60,True)
  title=r['race_name'].replace('　','')
  p.vertical(title,R-85,top+190,44,height-575,105,True,p.teal,True,minsize=25,label='race_title')
  p.vertical((r['weather'] or '未発表')+'・'+(r['going'] or '未発表'),R-220,top+190,37,height-575,70,True,minsize=28)
  y_weight=bottom-290;y_change=bottom-205;y_odds=bottom-120
  for txt,y in [('馬体重 kg',y_weight),('増減 kg',y_change),('単勝（暫定）',y_odds)]:p.horizontal(txt,edge+rail/2,y+9,34,rail-20,56,True,minsize=29)
  for j,h in enumerate(r['entries']):
   a=edge-(j+1)*cw;b=edge-j*cw;cx=(a+b)/2
   f=cfg['racecard']['frame_colors'][str(h['frame'])]
   p.box(a,top,b,top+65,fill=C(f['bg']));p.horizontal(str(h['frame'])+'枠',cx,top+7,38,cw-15,50,True,C(f['fg']))
   p.horizontal(h['number'],cx,top+80,45,cw-13,62,True)
   p.vertical(h['horse'],cx,top+170,56,y_weight-top-195,cw-20,True,serif=True,minsize=29,label='horse')
   p.horizontal(h['bodyweight_kg'],cx,y_weight+9,48,cw-14,59,True,label='weight')
   q=h['bodyweight_change_kg'];assert q is not None
   p.horizontal(f'{q:+d}' if q else '0',cx,y_change+9,46,cw-14,59,True,label='change')
   # Observed odds never used for model, zero/unavailable shown as 未.
   o=h['single_odds_raw'] if h['single_odds'] is not None else '未'
   p.horizontal(o,cx,y_odds+10,40,cw-14,59,True,label='odds')
   p.line(a,top,a,bottom,3)
  for y in (y_weight,y_change,y_odds,bottom):p.line(L,y,R,y,3,p.rule)
 p.line(L,4630,R,4630,5,p.black)
 p.article(f'公式情報 {t.hour}時{t.minute}分取得。馬体重・オッズは観測事実で、状態や勝率の補正は未実装。変更済み取消・騎手情報は前追補参照。',R-15,L+20,4650,4830,s=37,minsize=24)
 p.horizontal('当日追補｜前日保存原本・仮想券不変｜実購入なし',W/2,4855,34,R-L-80,60,True)
 assert sorted(a['text'] for a in p.audit if a['label']=='horse')==sorted(h['horse'] for r in rr for h in r['entries'])
 for i,a in enumerate(p.audit):
  x,y,z,w=a['bbox'];assert 0<=x<=z<=W and 0<=y<=w<=H
  for b in p.audit[i+1:]:
   u,v,s,t=b['bbox'];assert not(min(z,s)-max(x,u)>1 and min(w,t)-max(y,v)>1),(a,b)
 out=Path(out);save_cmyk_pdf(p.im,out,DPI);p.im.convert('RGB').resize((1404,1984)).save(out.with_suffix('.png'))
 put(out.with_suffix('.receipt.json'),dict(classification='PREOFF_FACT_ONLY_SUPPLEMENT',source_sha256=sha(source),pdf_sha256=sha(out),generated_at=now.isoformat(),dpi=300,color_space='DeviceCMYK',race_ids=[r['race_id'] for r in rr],horses=total,labels=p.audit))
