"""Internal A3 vertical-rl evidence article proof. Not a numbered card or issue.
Proof selects a documented horse with an exact historical course+distance
comparison; this is an explanatory case, not a predicted rank or endorsement.
"""
import argparse,json
from pathlib import Path
from fractions import Fraction
from hashlib import sha256
from editor_materials_v077 import verify_material_packet
from numbered_card_v074 import load,sha,req
from render_visible_lossless_v069r5 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
def fmt(v):
 return f'{float(Fraction(v))/10:+.2f}'.rstrip('0').rstrip('.')
def cw(v):
 sec=float(Fraction(v))/10;m=int(sec//60);return f'{m}:{sec-m*60:04.1f}'
def jp(s):return {'dirt':'ダート','turf':'芝'}.get(s,s)
def render(source,packet,cov,config,out,race_id,evidence_id):
 source,packet,cov,config,out=map(Path,(source,packet,cov,config,out))
 r=next(x for x in load(cov)['receipts'] if x['race_id']==race_id)
 g=verify_material_packet(source,r,packet);s=load(source/'shared.json')
 req(s['classification']=='UNNUMBERED_FACTS','only unnumbered proof')
 ex=[x for x in g['strict_historical_examples'] if x['evidence_id']==evidence_id];req(len(ex)==1 and ex[0]['same_venue_surface_distance'],'case must cite exact course distance')
 e=ex[0];cid=e['horse_id'];name=e['name'];condition=e['condition'];q=load(packet/'source_index.json')[evidence_id]
 req(e['sample_races']==3 and len(q['benchmark']['source_races'])==3,'three-race proof layout only')
 m2=next(x for x in load(packet/'material_2.json')['rows'] if x['horse_id']==cid)
 m3=next(x for x in load(packet/'material_3.json')['rows'] if x['horse_id']==cid)
 groups=[x for x in m2['groups'] if x['year_scope']=='2026']
 req(all(k in e for k in ('agari_card_seconds','clock','finish')) and e['agari_card_seconds'] is not None,'proof needs observed data')
 cfg=load(config);p=Page(cfg)
 # Small masthead, title right. Layout uses three unequal sections with vertical body.
 p.box(R-405,65,R,200,fill=p.teal);p.horizontal('PRISM',R-202,82,75,365,100,True,p.white)
 p.vertical('資料',L+95,65,44,125,70,True)
 p.vertical('試作',L+32,65,44,125,70,True)
 p.horizontal(s['target']['post_time'][:10].replace('-','/'),R-620,90,47,330,90,True)
 p.line(L,230,R,230,8,p.black)
 p.vertical('時計の優劣と着順は別',R-115,310,110,2100,170,True,p.red,True,minsize=70)
 p.vertical(name,R-320,320,83,1100,130,True,p.black,True)
 p.vertical(s['target']['venue']+str(int(race_id.split('-')[-1]))+'Ｒ　'+jp(s['target']['surface'])+str(s['target']['distance'])+'ｍ',R-485,320,41,1220,85,True,p.teal,minsize=28)
 p.vertical('番号なし資料・予想未作成',R-490,1660,34,900,85,False,p.black,minsize=28)
 # Hero: a two-point clock comparison, no chart across differing conditions.
 a=L+70;b=R-600;top=310;bot=2070
 p.box(a,top,b,bot,fill=C([2,0,4,0]),outline=p.rule,width=3)
 p.vertical('堂前岳｜時計比較資料',b-85,top+55,62,860,100,True,p.teal,minsize=44)
 text=f'{e["history_date"].replace("-","／")}、{condition["venue"]}{jp(condition["surface"])}{condition["distance"]}メートル、{condition["going"]}馬場。{condition["category"]}{condition["race_class"]}の同条件で、{e["sample_days"]}日・{e["sample_races"]}競走（計{e["sample_finishers"]}頭完走）を使い各競走の時計中央値の中央値と比較。{name}の公式時計は{e["clock"]}。この走りは{e["finish"]}着だった。時計差だけで今回の強さは決められない。'
 p.article(text,b-170,a+1130,top+65,bot-90,s=64,minsize=46)
 cx=a+550
 p.vertical('同条件中央値',a+920,top+100,54,470,90,True,minsize=38)
 p.vertical('当馬の公式時計',a+180,top+100,54,470,90,True,minsize=38)
 p.horizontal(cw(e['median_clock_tenths']),a+850,top+650,102,500,130,True,p.black)
 p.horizontal(e['clock'],a+270,top+650,102,500,130,True,p.red)
 p.line(a+270,top+865,a+850,top+865,11,p.rule)
 p.d.ellipse((a+237,top+832,a+303,top+898),fill=p.red)
 p.d.ellipse((a+817,top+832,a+883,top+898),fill=p.black)
 p.horizontal(fmt(e['difference_tenths'])+'秒',cx,top+985,115,1050,145,True,p.red)
 p.vertical('公式時計の差',cx,top+1170,48,390,85,True)
 p.horizontal(str(e['finish'])+'着',cx,top+1590,82,640,120,True,p.black)
 # Intermediate evidence: each race's median, not individual clocks.
 p.line(a+1120,top+45,a+1120,bot-45,4,p.rule)
 p.vertical('比較対象３競走',a+1860,top+100,51,550,100,True,p.teal)
 for i,k in enumerate(q['benchmark']['source_races']):
  x=a+1645-i*208
  p.vertical(k['day'][5:].replace('-','／'),x,top+200,53,370,100,True)
  p.horizontal(cw(k['median_clock_tenths']),x,top+750,46,200,80,True,minsize=28)
  p.horizontal(str(k['finishers'])+'頭',x,top+930,41,200,70,True,minsize=26)
 p.vertical('各競走の中央値',a+1515,top+1190,40,470,100,False,p.black,minsize=32)

 # Lower large left course and right clock: factual one-horse evidence, no speed comparison between courses.
 mid=1530;yt=2160;yb=4300
 p.line(L,yt-35,R,yt-35,7,p.black)
 p.box(mid+10,yt,R,yb,outline=p.rule,width=3);p.vertical('宮坂直矩｜条件別戦績',R-75,yt+70,65,960,115,True,p.teal,minsize=40)
 p.article(f'出馬表で確認した{m2["verified_2026_count"]}走のうち、同場同距離は{groups[2]["denominator"]}走。下表は確認済みの一部で通算ではない。当日の馬場状態はまだ分からない。',R-170,mid+75,yt+65,yt+1170,s=58,minsize=35)
 # 3 horizontal numeric counts with clearly labeled categories; text headers vertical.
 # Four factual past runs, right-to-left by observed date; no cross-condition ranking.
 hist=m2['observations']; req(len(hist)==m2['verified_2026_count']==4,'four-run proof layout only')
 p.vertical('確認済みの過去走',mid+85,yt+95,47,860,80,True,p.teal,minsize=35)
 for i,t in enumerate(hist[:4]):
  own=next(k for k in m3['observations'] if k['evidence_id']==t['evidence_id'])
  x=mid+1160-i*265
  p.box(x-121,yt+90,x+121,yt+1120,fill=C([3,0,4,0]),outline=p.rule,width=2)
  p.vertical(own['date'][5:].replace('-','／'),x,yt+145,49,270,100,True)
  p.vertical(t['venue']+str(t['distance'])+'ｍ',x,yt+470,44,410,100,True,minsize=30)
  p.horizontal(t['going'],x,yt+900,38,218,55,True)
  p.horizontal(str(t['finish'])+'着',x,yt+982,46,218,70,True)
 p.line(mid+60,yt+1210,R-60,yt+1210,4,p.rule)
 gl=[('同競馬場',groups[0]),('同距離',groups[1]),('同場同距離',groups[2])]
 for i,(label,gp) in enumerate(gl):
  x=R-380-i*570
  p.vertical(label,x,yt+1270,57,420,155,True)
  p.horizontal('－'.join(map(str,gp['counts'])),x,yt+1700,61,500,90,True,p.teal)
  p.horizontal(str(gp['denominator'])+'走',x,yt+1835,65,420,95,True)
  colors=[p.red,C([85,65,0,10]),C([85,0,85,20]),C([0,0,0,35])]
  n=gp['denominator'];req(n<=4,'proof tile count exceeds space');offset=0
  for count,color in zip(gp['counts'],colors):
   for _ in range(count):
    x0=x-50*n+offset*100;p.box(x0,yt+1615,x0+85,yt+1680,fill=color,outline=p.rule,width=2);offset+=1
 
 p.horizontal('1着・2着・3着・着外',mid+970,yb-138,49,1780,74,True)
 p.box(L,yt,mid-15,yb,outline=p.rule,width=3)
 p.vertical('高梨慧｜時計と上がり',mid-90,yt+65,65,960,110,True,p.teal,minsize=40)
 p.article('総時計と上がり三ハロンは別の指標。上がりは出馬表に記載された数値であり、個々の区間ラップや映像の検証は未実施。異なる場や距離、馬場の時計を同列に比べない。',mid-200,L+70,yt+60,yt+1130,s=57,minsize=35)
 p.box(L+70,yt+115,L+550,yt+1020,fill=C([10,0,5,0]),outline=p.rule,width=3)
 p.vertical('総時計',L+425,yt+180,63,235,95,True,p.black)
 p.vertical('公式結果で照合',L+425,yt+450,45,500,100,False)
 p.vertical('上がり３Ｆ',L+180,yt+180,57,325,100,True,p.teal)
 p.vertical('出馬表の観測値',L+180,yt+520,45,460,100,False)
 p.line(L+50,yt+1170,mid-70,yt+1170,4,p.rule)
 # one cited race only
 p.vertical(e['history_date'].replace('-','／')+'・'+condition['venue']+str(condition['distance'])+'ｍ',mid-270,yt+1240,47,810,100,True,minsize=34)
 p.vertical('公式総時計',L+930,yt+1230,51,480,100,True)
 p.horizontal(e['clock'],L+790,yt+1780,91,550,120,True,p.black)
 p.vertical('出馬表上がり３Ｆ',L+240,yt+1230,51,530,100,True)
 p.horizontal(f'{e["agari_card_seconds"]:.1f}秒',L+400,yt+1780,91,600,120,True,p.teal)
 # footer: different authoritative evidence, explicit limitations
 p.line(L,4365,R,4365,7,p.black)
 p.vertical('校閲確認',R-85,4430,58,420,105,True,p.teal)
 p.article('篠宮編集部・自動資料照合済。歴史時計差・着順・条件別件数は同一根拠。競走結果は公式、上がりは出馬表の観測値。発表前の枠番・馬番、当日情報、勝率、買い目は未掲載。',R-170,L+25,4410,4890,s=48,minsize=35)
 # Prohibit glyph overlap, clipping; audit includes all visible text, not machine IDs.
 for row in p.audit:
  x0,y0,x1,y1=row['bbox'];req(0<=x0<x1<=W and 0<=y0<y1<=H,'out-of-bounds text')
 for i,a0 in enumerate(p.audit):
  x0,y0,x1,y1=a0['bbox']
  for a1 in p.audit[i+1:]:
   u0,v0,u1,v1=a1['bbox'];req(min(x1,u1)<=max(x0,u0) or min(y1,v1)<=max(y0,v0),f'overlap: {a0["text"]} / {a1["text"]}')
 out.mkdir(parents=True,exist_ok=False)
 save_cmyk_pdf(p.im,out/'editor_proof.pdf')
 p.im.convert('RGB').resize((1169,1654)).save(out/'editor_proof.png')
 audit=dict(classification='INTERNAL_PROOF_NOT_ISSUED',race_id=race_id,horse_id=cid,source_coverage_sha=sha(cov),shared_sha=r['shared_sha'],editor_gate_sha=sha(packet/'editor_gate.json'),evidence_id=evidence_id,source_url=q['verified_result']['source_url'],source_sha=q['verified_source_sha'],benchmark_id=q['condition_sample']['benchmark_id'],benchmark_sources=q['benchmark']['source_races'],render_config_sha=sha(config),image_size=[W,H],dpi=300,color_space='DeviceCMYK',text_boxes=p.audit,forecast=False,tickets=[],publication_authorized=False)
 (out/'proof_receipt.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
 print('PROOF',len(p.audit),'text boxes, exact CMYK PDF and source citations')
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('source','packet','coverage','config','out','race_id','evidence_id'):p.add_argument(k)
 x=p.parse_args();render(x.source,x.packet,x.coverage,x.config,x.out,x.race_id,x.evidence_id)
