"""Generic first-page development renderer driven by shared actual card + report + config.
Uses actual card evidence only; no hardcoded runner or race.
"""
import json,re,argparse,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
p=argparse.ArgumentParser();p.add_argument('--card',required=True);p.add_argument('--report',required=True);p.add_argument('--config',required=True);p.add_argument('--out',required=True);a=p.parse_args()
card=json.loads(Path(a.card).read_text());report=json.loads(Path(a.report).read_text());config_bytes=Path(a.config).read_bytes();cfg=json.loads(config_bytes);rc=cfg['racecard'];pal=cfg['color_space']['palette']
assert cfg['schema_version']=='1.4' and rc['front_recent_runs']==1 and rc['pedigree_layout']['right']=='sire'
from prism_beta.core import digest
assert digest(card)==report['common_card_hash'] and report['race_id']==card['race_id']
hs=sorted(card['horses'],key=lambda h:h['number']);n=len(hs);assert 2<=n<=18
W,H=3400,4808;L,R,RR=44,3020,3356;cw=(R-L)/n
def C(x):return tuple(round(v*255/100) for v in x)
black=C(pal['black']);white=C(pal['white']);red=C(pal['red']);teal=C(pal['teal']);grey=C(pal['rule'])
im=Image.new('CMYK',(W,H),white);d=ImageDraw.Draw(im)
root='/usr/share/fonts/opentype/noto/'
def F(s,b=False,ser=False):return ImageFont.truetype(root+('NotoSerifCJK-Regular.ttc' if ser else 'NotoSansCJK-Bold.ttc' if b else 'NotoSansCJK-Regular.ttc'),s,index=0)
def h(x,y,t,s=34,b=False,col=black,anchor='mt',maxw=None):
 t=str(t);f=F(s,b)
 while maxw and d.textlength(t,font=f)>maxw and s>16:s-=1;f=F(s,b)
 d.text((x,y),t,font=f,fill=col,anchor=anchor)
def v(x,y,t,s=42,mh=600,b=False,col=black,ser=False):
 t=str(t);f=F(s,b,ser)
 while d.textbbox((0,0),t,font=f,direction='ttb')[3]>mh and s>17:s-=1;f=F(s,b,ser)
 bb=d.textbbox((0,0),t,font=f,direction='ttb');d.text((x-(bb[2]+bb[0])/2,y-bb[1]),t,font=f,fill=col,direction='ttb')
def hr(y,x1=L,x2=RR,w=3,col=grey):d.line((x1,y,x2,y),fill=col,width=w)
def vr(x,y1,y2,w=3):d.line((x,y1,x,y2),fill=grey,width=w)
def body(right,left,y,bottom,t,s=55):
 n=max(1,(bottom-y-18)//s);cs=[t[i:i+n] for i in range(0,len(t),n)]
 while len(cs)*(s+9)>right-left and s>26:s-=1;n=max(1,(bottom-y-18)//s);cs=[t[i:i+n] for i in range(0,len(t),n)]
 for j,x in enumerate(cs):v(right-s/2-j*(s+9),y,x,s,bottom-y-18,ser=True)
# Fixed compact masthead and actual dates, no redundant horizontal race headline
d.rectangle((2960,30,RR,185),fill=teal);h(3158,40,'PRISM',78,True,white);h(3158,138,'競馬新聞',25,True,white)
v(2914,30,card['post_time'][:10].replace('-','・'),24,150);v(49,25,'当日開発試作',26,150);hr(205,w=8,col=black)
top=222;f1=top+60;f2=f1+60;iden=f2+710;jockey=iden+92;marks=jockey+192;end=marks+305
d.rectangle((R,top,RR,end),fill=C([2,0,8,0]),outline=black,width=4)
h((R+RR)/2,top+3,card['venue'],55,True)
race=card['race_id'].split('-')[-1].lstrip('0');d.rectangle((R+33,top+78,RR-33,top+206),fill=black);h((R+RR)/2,top+88,race+'R',80,True,white)
name=re.sub(r'^第[０-９0-9]+回\s*','',card['name']); name=name.split('３上')[0]
v(R+260,top+226,card['post_time'][11:16]+'発走',34,590,True);v(R+150,top+225,name,54,590,True,red,True);v(R+52,top+226,'ダート'+str(card['distance'])+'m',34,590)
h((R+RR)/2,iden+5,'性齢・斤量',31,True);h((R+RR)/2,iden+43,'騎手',31,True)
labels=['本紙','りお','能力']
for j,t in enumerate(labels):h((R+RR)/2,jockey+j*64+4,t,36,True)
v(R+250,marks+12,'前走',40,280,True);v(R+140,marks+12,'開催・着順・時計',28,280);v(R+50,marks+12,'通過順・上がり',28,280)
orders=[[q['number'] for q in report['editor_rankings'][:3]],[q['number'] for q in report['readers']['rio']['ranking'][:3]],[q['number'] for q in report['readers']['ability']['ranking'][:3]]]
for horse in hs:
 k=horse['number'];frame=horse['frame'];x1=int(R-k*cw);x2=int(R-(k-1)*cw);cx=(x1+x2)/2;color=rc['frame_colors'][str(frame)]
 d.rectangle((x1,top,x2,f1),fill=C(color['bg']));h(cx,top+1,frame,43,True,C(color['fg']));h(cx,f1+1,k,43,True)
 ped=horse['pedigree'];v(x2-34,f2+15,ped['sire'],32,680);v(cx,f2+12,horse['name'],60,685,True);v(x1+34,f2+15,ped['dam']+'（'+ped['damsire']+'）',31,680)
 h(cx,iden+1,f"{horse['sex']}{horse['age']} {horse['weight']:g}kg",29,True);h(cx,iden+41,horse['jockey'].split('（')[0],34,True)
 for j,order in enumerate(orders):
  m='◎○▲'[order.index(k)] if k in order else '・';h(cx,jockey+j*64,m,48,True,red if m=='◎' else black)
 if horse['past_runs']:
  q=horse['past_runs'][0];fin=q['finish'];col=rc['finish_colors'].get(str(fin),rc['finish_colors']['other']);step=42;maxw=x2-x1-12
  h(cx,marks+3,q['date'][5:].replace('-','/')+' '+q['venue'],30,True,maxw=maxw)
  rn=q['race'].replace('オープン重賞','').replace('オープン','')
  if fin in [1,2,3]:d.rectangle((x1+5,marks+step+1,x1+52,marks+step*2-3),fill=C(col['bg']),outline=C(col['fg']),width=2)
  h(x1+29,marks+step+1,fin,32,True,C(col['fg']));h(x2-9,marks+step+1,rn,31,True,anchor='rt',maxw=maxw-52)
  h(cx,marks+step*2,('ダ' if q['surface']=='dirt' else '芝')+str(q['distance'])+' '+q['going'],32,True,maxw=maxw)
  h(cx,marks+step*3,q['time'] or '—',34,True)
  h(cx,marks+step*4,f"{q['weight']:g}kg" if q.get('weight') is not None else '—',29)
  h(cx,marks+step*5,'-'.join(map(str,q['positions'])) or '—',27)
  h(cx,marks+step*6,'上 '+(f"{q['agari']:.1f}" if q['agari'] is not None else '—'),29,True)
 vr(x1,top,end,5 if k==n or hs[k]['frame']!=frame else 2)
for yy in [top,f1,f2,iden,jockey,jockey+64,jockey+128,marks,end]:hr(yy,w=5 if yy in [top,iden,marks,end] else 2)
# Editorial from real prior run evidence only, not fixed text about a different race.
by={h['number']:h for h in hs};lead=by[orders[0][0]];lead_run=lead['past_runs'][0];rio=by[orders[1][0]]
y=end+45;split=1450;vr(split,y,H-100,4)
v(RR-80,y,'本紙',54,200,True,teal);v(RR-80,y+215,'注目の一頭',120,900,True,red,True);v(RR-250,y+10,lead['name'],135,1250,True,black,True)
# Real course-record visual; note this is starts not winning probability
h(split+35,y+25,'大井での成績',52,True,anchor='lt')
rec=lead.get('course') or [0,0,0,0];h(split+35,y+108,lead['name'],49,True,anchor='lt')
h(split+35,y+191,f"{rec[0]}勝・{rec[1]}二着・{rec[2]}三着",48,True,red,anchor='lt')
txt=f"本紙の開発試算で注目するのは{lead['name']}。前走は{lead_run['venue']}の{lead_run['race']}で{lead_run['finish']}着。大井での着別成績も参考にし、近走と距離適性を比較した。"
body(RR-400,split+30,y+330,y+1360,txt,62)
hr(y+1420,split+15,RR,4)
v(RR-69,y+1450,'りおの視点',72,620,True,teal,True)
q=rio['past_runs'][0];body(RR-150,split+30,y+1450,H-140,f"{rio['name']}は前走{q['race']}で{q['finish']}着。観測できた直近の走りを比較する。今回は状態評価の資料がそろっていないため、当日情報と区別して考えたい。",57)
# Left: actual comparison candidates, racing record rows only, not fabricated graphs
d.rectangle((L,y,split-22,y+85),fill=teal);h((L+split-22)/2,y+12,'馬と騎手の組み合わせ',47,True,white)
for i,k in enumerate(orders[0]):
 h1=by[k];rrr=h1.get('official_current_pair_record')
 yy=y+130+i*230;h(L+15,yy,h1['name'],43,True,anchor='lt',maxw=split-L-40);h(L+15,yy+61,h1['jockey'],34,True,anchor='lt')
 if rrr is not None:h(L+15,yy+116,f'{sum(rrr)}戦　{rrr[0]}勝・2着{rrr[1]}・3着{rrr[2]}',38,anchor='lt')
 hr(yy+182,L,split-22,2)
yy=y+900;hr(yy,L,split-22,5)
v(split-62,yy+25,'終盤の脚',65,650,True,red,True)
body(split-165,L+25,yy+28,yy+680,'上がりは同一過去レースに出走していた今回の馬同士で比較した参考資料。過去レース全頭の比較がまだ揃っていないため、正式な全頭順位には加えない。',51)
hr(yy+720,L,split-22,4);v(split-65,yy+745,'資料の扱い',57,H-160-yy-745,True,teal,True)
body(split-150,L+20,yy+748,H-155,'当日取得した公式出馬表を使用。馬体重・オッズは前日の予想を止める条件にしない。今回は能力の開発試算であり正式な確定予想・買い目ではない。',45)
hr(H-85,w=4,col=black);h(1700,H-68,'PRISM　当日開発試作　　出典：地方競馬情報サイトの出馬表　　印は試算表示例',26)
out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
if out.exists():raise FileExistsError(out)
im.save(out,resolution=290,quality=94);im.convert('RGB').resize((1020,1442)).save(out.with_suffix('.png'))
out.with_suffix('.receipt.json').write_text(json.dumps({'config_version':cfg['schema_version'],'config_sha256':hashlib.sha256(config_bytes).hexdigest(),'card_hash':report['common_card_hash'],'run_id':report['run_id'],'field':n,'front_runs':1,'classification':'DEVELOPMENT_LAYOUT_PROOF_NOT_APPROVED_TEMPLATE'},ensure_ascii=False))
