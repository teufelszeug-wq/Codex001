"""Parse visible semantic cells of saved official JRA HTML, never guess a draw.
Raw source bytes are checked, and the gate validates the derived table transcript.
Numberless only: result/odds absent; raw prior rows retained even where parsing holds."""
from pathlib import Path
from lxml import html
from urllib.parse import urljoin
from datetime import datetime,timezone
import json,re,hashlib,sys
from jra_precard_gate_v070 import normalize,raw,build,inventory
def sha(b):return hashlib.sha256(b).hexdigest()
def txt(node,xpath):
 a=node.xpath(xpath)
 return ' '.join(v.text_content().strip() if hasattr(v,'text_content') else str(v).strip() for v in a).strip()
def sp(s):return re.sub(r'\s+',' ',s).strip()
def integer(s,pattern):
 m=re.fullmatch(pattern,s);return int(m[1]) if m else None
def parse_source(p,meta,plan):
 src=meta['url'];b=p.read_bytes();assert sha(b)==meta['sha256'] and meta['http_status']==200
 d=html.fromstring(b.decode('cp932'));h1=sp(d.xpath('//h1')[-1].text_content());hdr=d.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," race_header ")]')[0]
 hh=sp(hdr.text_content());date0=plan['race_date'];dy,month,day=map(int,date0.split('-'))
 m=re.search(rf'{dy}年{month}月{day}日.*?(\d+)回(中山|京都)(\d+)日\s*(\d+)レース',h1);assert m,h1
 venue,n=m[2],int(m[4]);daykey=date0.replace("-", "");rid=f'{daykey}-JRA-{"NAKAYAMA" if venue=="中山" else "KYOTO"}-{n:02}'
 post=re.search(r'発走時刻：\s*(\d+)時(\d+)分',hh);assert post
 post=f'{date0}T{int(post[1]):02}:{int(post[2]):02}:00+09:00'
 cond=sp(txt(hdr,'.//div[contains(concat(" ",normalize-space(@class)," ")," course ")]'));co=re.search(r'([\d,]+)メートル（(.*?)）',cond);assert co,cond
 dist=int(co[1].replace(',',''));detail=co[2];jump='障害' in hh;surface='dirt' if 'ダート' in detail else 'turf';name=sp(hdr.xpath('.//h2')[0].text_content())
 heading=h1+' '+hh
 tb=d.xpath('//table[caption[contains(.,"出馬表")]]');assert len(tb)==1
 tb=tb[0];headers=[sp(t.text_content()) for t in tb.xpath('./thead/tr/th')]
 assert headers[:2]==['枠','馬番'] and any('騎手名' in s for s in headers)
 horses=[];links={};notes=[];past_cells=0;parsed=0
 for tr in tb.xpath('./tbody/tr'):
  cells=tr.xpath('./td');assert len(cells)==8,len(cells)
  assert not sp(cells[0].text_content()) and not sp(cells[1].text_content())
  horse,jk=cells[2:4];a=horse.xpath('.//div[@class="name"]/a');assert len(a)==1
  nm=sp(a[0].text_content());hu=urljoin(src,a[0].get('href'));match=re.search(r'dud(?:00|10)(\d{10})/',hu);assert match,hu;oid='JRA:'+match[1]
  trainer=sp(txt(horse,'.//p[@class="trainer"]'));sexage=txt(jk,'.//p[@class="age"]');sax=re.match(r'(牡|牝|せん|セン|せ|セ)([0-9]+)/(.*)',sexage);assert sax,sexage
  weight=txt(jk,'.//p[@class="weight"]');wm=re.search(r'([0-9]+(?:\.[0-9]+)?)\s*kg',weight)
  rider=sp(txt(jk,'.//p[@class="jockey"]')) or None
  sire=txt(horse,'.//li[@class="sire"]').removeprefix('父：').strip()
  damline=txt(horse,'.//li[@class="mare"]');dmm=re.match(r'母：(.*?)\(母の父：(.*?)\)',damline);assert dmm,damline
  vis=sp(tr.text_content());past=[]
  for c in cells[4:]:
   line=sp(c.text_content());date=txt(c,'.//div[@class="date"]')
   if not date:
    if line:notes.append([nm,'prior_no_date',line])
    continue
   past_cells+=1
   dm=re.fullmatch(r'(\d{4})年(\d+)月(\d+)日',date)
   ven=txt(c,'.//div[@class="rc"]');race=txt(c,'.//div[@class="race_line"]/div[@class="name"]')
   di=txt(c,'.//span[@class="dist"]');di_m=re.fullmatch(r'(\d+)(芝ダ|ダ芝|芝|ダ)',di)
   field=integer(txt(c,'.//span[@class="max"]'),r'(\d+)頭');fin=txt(c,'.//div[contains(concat(" ",normalize-space(@class)," ")," place ")]');rank=integer(fin,r'(\d+)着')
   if not (dm and ven and race and di_m and field and (rank is not None or any(y in fin for y in ('中止','失格')))):
    notes.append([nm,'prior_parse_hold',line]);continue
   isjump='障害' in race or di_m[2] in ('芝ダ','ダ芝')
   z=dict(date=f'{int(dm[1]):04}-{int(dm[2]):02}-{int(dm[3]):02}',venue=ven,race=race,distance=int(di_m[1]),field_size=field,finish=rank,surface='dirt' if 'ダ' in di_m[2] else 'turf',visible_history_text=line)
   if isjump:
    if '障害' not in line:notes.append([nm,'jump_text_unconfirmed',line]);continue
    z['race_type']='jump'
   else:z['race_type']='flat'
   if rank is None:z['status']='中止' if '中止' in fin else '失格'
   else:
    tm=txt(c,'.//p[@class="time"]');a3=txt(c,'.//div[@class="f3"]')
    if re.fullmatch(r'\d+:\d{2}\.\d',tm):z['time']=tm
    am=re.fullmatch(r'3F\s*(\d+\.\d)',a3)
    if am and not isjump and 25<=float(am[1])<=60:z['agari']=float(am[1])
   going=txt(c,'.//span[@class="condition"]')
   if going:z['going']=going
   past.append(z);parsed+=1
  horses.append(dict(name=nm,status='DECLARED',number=None,frame=None,jockey=rider,weight=float(wm[1]) if wm else None,sex=sax[1],age=int(sax[2]),color=sax[3],trainer=trainer,official_horse_id=oid,official_horse_url=hu,visible_row_text=vis,pedigree=dict(sire=sire,dam=dmm[1].strip(),damsire=dmm[2].strip()),past_runs=past,history_capture_note=f'公式カードに表示された4走欄のみ。解析済{len(past)}件、別途取得済全履歴は未結合。'))
  links[nm]=hu
 o=dict(schema='prism.jra_visible_precard/v1',capture_kind='OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION',stage='CONFIRMED_UNNUMBERED',race_id=rid,name=name,venue=venue,post_time=post,surface=surface,distance=dist,race_type='jump' if jump else 'flat',observed_at=meta['observed_at'],source_url=src,visible_heading=heading,visible_table_text=heading+'\n'+'\t'.join(headers)+'\n'+'\n'.join(h['visible_row_text'] for h in horses),visible_horse_links=links,complete_table_observed=True,result_fields_excluded=True,observed_count=len(horses),horses=horses,note='公式AccessD生HTMLの可視表示セル抽出、ブラウザで番号なし様式・東西金杯を独立確認。出典は別保存の原文SHA。現レース番号・枠未発表、時計等は過去走のみ。')
 if date0!='2027-01-04':o['note']='公式AccessD生HTMLの可視表示セル抽出、ブラウザで番号なし様式・両場メインを独立確認。出典は別保存の原文SHA。現レース番号・枠未発表、時計等は過去走のみ。'
 if '外' in detail:o['course_type']='外'
 if '右' in detail:o['turn']='右'
 if '左' in detail:o['turn']='左'
 return o,dict(source=meta,raw_path=p.name,race_id=rid,heads=len(horses),past_observed=past_cells,past_parsed=parsed,holds=notes)
def main():
 root=Path(sys.argv[1]);dest=Path(sys.argv[2]);planp=Path(sys.argv[3]);plan=json.loads(planp.read_bytes());dest.mkdir(exist_ok=True);caps=dest/'captures';caps.mkdir(exist_ok=True);out=dest/'normalized';out.mkdir(exist_ok=True);rs=[];errors=[]
 for p in sorted(root.glob('*.html')):
  try:
   meta=json.loads(p.with_suffix('.capture.json').read_bytes());o,r=parse_source(p,meta,plan);rp=caps/(o['race_id']+'.json');q=raw(o);assert not rp.exists() or rp.read_bytes()==q;rp.write_bytes(q);receipt=build(planp,rp,out/o['race_id']);r['normalized_sha']=receipt['card_sha256'];rs.append(r);print('VALID',o['race_id'],r['heads'],r['past_parsed'],r['past_observed'])
  except Exception as e:errors.append(dict(file=p.name,error=f'{type(e).__name__}: {e}'));print('HOLD',p.name,type(e).__name__,e)
 inv=inventory(planp,caps);(dest/'inventory.json').write_bytes(raw(inv));(dest/'source_receipts.json').write_bytes(raw(dict(classification='RAW_OFFICIAL_HTTP_WITH_SEMANTIC_VISIBLE_TABLE_TRANSCRIPTION',races=rs,errors=errors,matched_count=len(rs),predictions=0,tickets=0)))
 print('TOTAL',len(rs),sum(r['heads'] for r in rs),sum(r['past_parsed'] for r in rs),sum(r['past_observed'] for r in rs),'errors',errors)
if __name__=='__main__':main()
