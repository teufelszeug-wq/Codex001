"""Source-bound gold-cup unnumbered editorial proofs, no implied post numbers."""
from pathlib import Path
from datetime import datetime,timezone
import json,sys,hashlib,tempfile
from render_raceday_v070 import Page,C,W,H,L,R
from lossless_cmyk import save_cmyk_pdf
from pypdf import PdfReader,PdfWriter
from prism_beta.registration import validate_registration
def sha(b):return hashlib.sha256(b).hexdigest()
def draw(c,cfg,page):
 validate_registration(c);assert c['capture_stage']=='CONFIRMED_UNNUMBERED' and c['prediction_eligible'] is False
 assert datetime.fromisoformat(c['post_time'])>datetime.now(timezone.utc)
 assert all(h['number'] is None and h['frame'] is None for h in c['horses'])
 p=Page(cfg);p.box(R-410,54,R,179,fill=p.teal);p.horizontal('PRISM',R-205,70,75,380,95,True,p.white)
 p.vertical('確定出走資料',L+30,55,24,145,42,minsize=20);p.vertical(f'第{page}面',L+90,55,25,145,50,minsize=20);p.line(L,209,R,209,8,p.black)
 p.vertical(c['venue']+'・出走馬確定',R-90,248,80,1260,140,True,p.red,True)
 p.vertical(c['venue']+'１１Ｒ',R-230,250,48,500,100,True,p.teal)
 p.vertical(c['name'],R-230,755,40,780,90,True,minsize=20)
 p.vertical('芝'+str(c['distance'])+'ｍ'+('外' if c.get('course_type')=='外' else ''),R-305,250,37,640,68,True,minsize=22)
 p.horizontal(c['post_time'][:10].replace('-','/'),R-200,1575,34,325,42,True,minsize=21)
 p.horizontal(c['post_time'][11:16]+'発走',R-200,1625,35,320,44,True,minsize=21)
 xl=L+8;xr=R-365;rows=c['horses'];cw=(xr-xl)/len(rows)
 p.box(xl,245,xr,295,fill=(9,4,0,5));p.horizontal('全頭掲載　公式出馬表の掲載順（枠番・馬番ではない）', (xl+xr)/2,250,31,xr-xl-12,43,True,p.teal)
 for i,h in enumerate(rows):
  x=xr-(i+.5)*cw;left=x-cw/2;maxw=cw-14;tag=h['official_horse_id'];assert h['name']
  p.vertical(h['name'],x,340,57,790,maxw,True,minsize=28,label=f'horse_{tag}')
  p.line(left+6,1160,left+cw-6,1160,3,p.rule)
  p.vertical(h['jockey'] or '未確認',x,1190,40,380,maxw,True,p.teal,minsize=23,label=f'jockey_{tag}')
  p.horizontal(str(h['weight'])+'kg',x,1580,35,maxw,45,True,minsize=20,label=f'weight_{tag}')
  p.horizontal(str(h['sex'])+str(h['age']),x,1640,31,maxw,49,True,minsize=20)
  p.vertical(h['trainer'] or '調教師未確認',x,1725,37,390,maxw,minsize=22,label=f'trainer_{tag}')
  for part,label,y,hh in [('sire','父',2180,470),('dam','母',2670,470),('damsire','母父',3160,470)]:
   p.line(left+5,y-18,left+cw-5,y-18,3,p.rule)
   p.horizontal(label,x,y+10,30,maxw,41,True,p.teal,minsize=20)
   p.vertical(h['pedigree'][part],x,y+68,36,hh-62,maxw,minsize=21,label=f'{part}_{tag}')
  p.line(left+5,3650,left+cw-5,3650,3,p.rule);p.horizontal('近走',x,3660,30,maxw,42,True,p.teal,minsize=20)
  z=h['past_runs'][0] if h['past_runs'] else None
  if z:
   p.horizontal(z['date'].replace('-','/'),x,3710,26,maxw,42,True,minsize=17,label=f'last_date_{tag}')
   f=z['finish'];t=f'{f}/{z["field_size"]}着' if f is not None else z.get('status') or '着順未確認';cc=C(cfg['racecard']['finish_colors'][str(f)]['fg']) if f in (1,2,3) else p.black
   p.horizontal(t,x,3770,36,maxw,48,True,cc,minsize=20,label=f'last_finish_{tag}')
   p.vertical(z['race'],x,3840,38,490,maxw,True,minsize=22,label=f'last_race_{tag}')
  else:p.vertical('資料なし',x,3730,35,550,maxw,minsize=22)
  p.line(left,295,left,4385,2,p.rule)
 p.line(xl,4385,xr,4385,5,p.black)
 p.vertical('枠番・馬番は未発表',R-90,1850,60,1000,125,True,p.teal,True)
 p.article(f'出走馬{len(rows)}頭の公式資料が公開された。馬番・枠番は未発表。表示順は馬番ではなく、選考順でもない。馬場や当日の状態は今後確認する。',R-55,R-340,3000,4350,42,minsize=30)
 p.line(L,4410,R,4410,7,p.black)
 t=datetime.fromisoformat(c['observed_at']).astimezone(datetime.fromisoformat(c['post_time']).tzinfo)
 p.article('予想印・買い目なし。公式取得：'+t.strftime('%Y年%m月%d日%H時%M分')+'。近走は今回の公式出馬表に掲載された最大四走から抽出、転入・取消・除外は別記録。五走目以前は別途調査。枠順確定後に更新予定。',R-50,L+80,4450,H-140,41,minsize=30)
 p.horizontal('出典：ＪＲＡ公式、番号なし出馬表。事実資料版・正式な予想新聞ではありません。',W/2,H-80,30,W-140,60,minsize=20)
 return p
def main():
 root,cfgp,out=map(Path,sys.argv[1:]);cfg=json.loads(cfgp.read_bytes());assert cfg['page']['writing_mode']=='vertical-rl' and cfg['color_space']['model']=='CMYK'
 ps=[];facts=[];writer=PdfWriter()
 with tempfile.TemporaryDirectory(dir=out.parent) as td:
  for i,v in enumerate(('NAKAYAMA','KYOTO'),1):
   card=root/f'20270105-JRA-{v}-11'/'card.json';b=card.read_bytes();c=json.loads(b);p=draw(c,cfg,i)
   for j,a in enumerate(p.audit):
    x1,y1,x2,y2=a['bbox'];assert 0<=x1<x2<=W and 0<=y1<y2<=H,a
    for z in p.audit[j+1:]:
     u1,v1,u2,v2=z['bbox'];assert min(x2,u2)<=max(x1,u1) or min(y2,v2)<=max(y1,v1),(a,z)
   assert sum(a['label'].startswith('horse_') for a in p.audit if a.get('label'))==len(c['horses'])
   pdf=Path(td)/f'{i}.pdf';save_cmyk_pdf(p.im,pdf);writer.append(pdf);ps.append(p.audit);facts.append(dict(race_id=c['race_id'],head_count=len(c['horses']),card_sha256=sha(b),history_count=sum(len(h['past_runs']) for h in c['horses'])))
  with out.open('xb') as f:writer.write(f)
 pdf=PdfReader(out);assert len(pdf.pages)==2
 for p in pdf.pages:
  im=p['/Resources']['/XObject']['/Im0'];assert str(im['/ColorSpace'])=='/DeviceCMYK' and (im['/Width'],im['/Height'])==(W,H)
 rec=dict(classification='UNNUMBERED_FACT_ONLY_EDITORIAL_PROOF',predictions=0,tickets=0,publication_authorized=False,card_receipts=facts,pdf_sha256=sha(out.read_bytes()),text_bounds=ps,config_sha256=sha(cfgp.read_bytes()))
 out.with_suffix('.receipt.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2));print('PDF',rec['pdf_sha256'],[len(x) for x in ps])
if __name__=='__main__':main()
