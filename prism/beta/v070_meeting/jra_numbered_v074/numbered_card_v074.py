"""JRA numbered-card ingestion. Offline, fact only, fail closed on an unknown DOM.
The visible frame can be inherited ONLY within an official rowspan.  A synthetic
fixture cannot enter the live route. Raw data, old registration and supplement
remain immutable. No network, prediction, publication or purchase.
"""
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin
from lxml import html
from collections import Counter
import argparse,json,hashlib,re,tempfile
from jra_precard_gate_v070 import (raw,dt,req,official,plan_check,normalize,STAGE,DRAW,SCHEMA,VENUES)
from prism_beta.registration import _official_draw_source
from prior_evidence_v073 import visible_prior,classify_verified
from parse_official_jra_precard_v070 import txt,sp,integer

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_bytes())
def cls(n,c):return c in (n.get('class') or '').split()
def direct(tr,c):return [n for n in tr.xpath('./td') if cls(n,c)]
def unique(tr,c):
 a=direct(tr,c);req(len(a)==1,'missing/ambiguous '+c+' cell');return a[0]

def value(c,k,limit):
 vals=[sp(c.text_content())]+[sp(a) for a in c.xpath('.//img/@alt')]
 vals=[v for v in vals if v]
 nums=[]
 for v in vals:
  if k=='番' and v in ('ブリンカー着用','ブリンカー'):continue
  m=re.fullmatch(r'([0-9]+)(?:'+k+r')?',v)
  req(m is not None,'unrecognized '+k+' label: '+v)
  nums.append(int(m[1]))
 req(nums and len(set(nums))==1 and 1<=nums[0]<=limit,'unconfirmed '+k)
 return nums[0]

def metadata(p,meta,plan,asof,mode):
 req(meta.get('http_status')==200 and sha(p)==meta.get('sha256'),'raw SHA/status mismatch')
 syn=mode=='SYNTHETIC_TEST'
 req((meta.get('classification')=='SYNTHETIC_TEST')==syn and (plan['classification']=='SYNTHETIC_TEST')==syn,'synthetic fixture excluded from live')
 entries,_=plan_check(plan,asof);t=dt(meta['observed_at'])
 req(t<=asof,'future observation')
 gate=plan.get('numbered_release_not_before')
 req(gate is not None and dt(gate)<=t,'numbered release not observed or too early')
 return entries,t

def parse(p,meta,plan,asof,mode='LIVE_FACT',proofs=None):
 entries,t=metadata(p,meta,plan,asof,mode)
 src=meta['url'];d=html.fromstring(Path(p).read_bytes().decode('cp932'))
 h1=sp(d.xpath('//h1')[-1].text_content())
 date0=plan['race_date'];dy,month,day=map(int,date0.split('-'))
 venues='|'.join(VENUES.values())
 m=re.search(rf'{dy}年{month}月{day}日.*?(\d+)回({venues})(\d+)日\s*(\d+)レース',h1)
 req(m,'race/date heading missing');venue=m[2];n=int(m[4]);code=next(k for k,v in VENUES.items() if v==venue)
 rid=f'{date0.replace("-","")}-JRA-{code}-{n:02}'
 req(rid in entries and _official_draw_source({'authority':'JRA','url':src},rid),'wrong race locator')
 hs=d.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," race_header ")]')
 req(len(hs)==1,'race header missing');hdr=hs[0];hh=sp(hdr.text_content())
 post=re.search(r'発走時刻：\s*(\d+)時(\d+)分',hh);req(post,'post time missing')
 post=f'{date0}T{int(post[1]):02}:{int(post[2]):02}:00+09:00'
 req(t<dt(post) and (mode!='LIVE_FACT' or asof<dt(post)),'postoff card forbidden')
 if mode=='ARCHIVE_PROOF':req(asof>=dt(post),'archive proof only past')
 cond=sp(txt(hdr,'.//div[contains(concat(" ",normalize-space(@class)," ")," course ")]'))
 co=re.search(r'([\d,]+)メートル（(.*?)）',cond);req(co,'course declaration missing')
 dist=int(co[1].replace(',',''));detail=co[2];jump='障害' in hh;req('芝' in detail or 'ダート' in detail,'surface missing')
 surface='dirt' if 'ダート' in detail else 'turf';name=sp(hdr.xpath('.//h2')[0].text_content());heading=h1+' '+hh
 tb=d.xpath('//table[caption[contains(.,"出馬表")]]');req(len(tb)==1,'official card table absent or ambiguous');tb=tb[0]
 headers=[sp(h.text_content()) for h in tb.xpath('./thead/tr/th')]
 req(headers[:2]==['枠','馬番'] and any('騎手名' in s for s in headers),'numbered card headers mismatch')
 req(not any(x in k for k in headers for x in ('着順','払戻','確定着順')),'target result table forbidden')
 horses=[];links={};side=[];remain=0;frame=None;span_source=None
 for tr in tb.xpath('./tbody/tr'):
  num=value(unique(tr,'num'),'番',18)
  f=direct(tr,'waku')
  if f:
   req(len(f)==1 and remain==0,'overlapping frame rowspan');frame=value(f[0],'枠',8)
   span=f[0].get('rowspan','1');req(re.fullmatch(r'[1-9]\d*',span) and 1<=int(span)<=18,'invalid frame rowspan')
   remain=int(span);span_source=num
  else:req(remain>0,'frame missing without observed rowspan')
  remain-=1
  horse=unique(tr,'horse');jk=unique(tr,'jockey')
  a=horse.xpath('.//div[@class="name"]/a');req(len(a)==1,'horse identity missing')
  nm=sp(a[0].text_content());hu=urljoin(src,a[0].get('href'));match=re.search(r'dud(?:00|10)(\d{10})/',hu);req(match,'horse ID missing');oid='JRA:'+match[1]
  # Only current row cells can certify cancellation. Historical cancellations
  # in the four past-run columns never mark the current runner cancelled.
  current=[c for c in tr.xpath('./td') if not cls(c,'past')]
  marker=' '.join(sp(c.text_content()) for c in current)
  alts=[sp(v) for c in current for v in c.xpath('.//img/@alt')]
  cancel=bool(re.search(r'出走取消|競走除外|(?<!\S)(?:取消|除外)(?!\S)',marker+' '+' '.join(alts))) or any(sp(x.text_content()) in ('取消','除外') for c in current for x in c.xpath('.//*'))
  state='CANCELLED' if cancel else 'DECLARED'
  trainer=sp(txt(horse,'.//p[@class="trainer"]')) or None
  sexage=txt(jk,'.//p[@class="age"]');sa=re.match(r'(牡|牝|せん|セン|せ|セ)([0-9]+)/(.*)',sexage)
  weight=txt(jk,'.//p[@class="weight"]');wm=re.search(r'([0-9]+(?:\.[0-9]+)?)\s*kg',weight)
  rider=sp(txt(jk,'.//p[@class="jockey"]')) or None
  if not cancel:req(sa and wm and rider,'active horse missing jockey/burden/sexage')
  sire=txt(horse,'.//li[@class="sire"]').removeprefix('父：').strip()
  damline=txt(horse,'.//li[@class="mare"]');dm=re.match(r'母：(.*?)\(母の父：(.*?)\)',damline)
  ped={k:v for k,v in (('sire',sire),('dam',dm[1].strip() if dm else None),('damsire',dm[2].strip() if dm else None)) if v}
  past=[];facts=[]
  for c in direct(tr,'past'):
   line=sp(c.text_content())
   if not txt(c,'.//div[@class="date"]'):
    if line:facts.append(dict(status='NO_DATE_FACT_ONLY',raw_card_cell=line))
    continue
   v=visible_prior(c,src,date0)
   req(v['date']<=t.date().isoformat() or v['date']<=t.astimezone(dt(post).tzinfo).date().isoformat(),'prior after observation')
   di=txt(c,'.//span[@class="dist"]');di_m=re.fullmatch(r'(\d+)(芝ダ|ダ芝|芝|ダ)',di)
   field=integer(txt(c,'.//span[@class="max"]'),r'(\d+)頭')
   fin=txt(c,'.//div[contains(concat(" ",normalize-space(@class)," ")," place ")]');rank=integer(fin,r'(\d+)着')
   if not(v['venue'] and v['race'] and di_m and field and (rank is not None or any(y in fin for y in ('中止','失格')))):
    facts.append(dict(**v,status='UNPARSED_PRIOR_FACT_ONLY'));continue
   pj='障害' in line or di_m[2] in ('芝ダ','ダ芝')
   z=dict(date=v['date'],venue=v['venue'],race=v['race'],distance=int(di_m[1]),field_size=field,finish=rank,surface='dirt' if 'ダ' in di_m[2] else 'turf',visible_history_text=line,race_type='jump' if '障害' in line else 'unknown')
   if rank is None:z['status']='中止' if '中止' in fin else '失格'
   elif v['clock_representation']=='MINUTES_SECONDS':z['time']=v['raw_clock']
   going=txt(c,'.//span[@class="condition"]')
   if going:z['going']=going
   proof=(proofs or {}).get((oid,v['official_result_key']))
   quality=classify_verified(v,z,oid,proof)
   if proof and quality in ('FLAT_2026_CLOCK_REFERENCE_ELIGIBLE','OLDER_OFFICIAL_FACT_ONLY'):
    req(not pj,'flat result conflicts with visible jump');z['race_type']='flat'
    a3=txt(c,'.//div[@class="f3"]');am=re.fullmatch(r'3F\s*(\d+\.\d)',a3)
    if am and 25<=float(am[1])<=60:z['agari']=float(am[1])
   # Short clocks kept as raw + normalized in separate evidence; canonical
   # clock is not injected into gate because it did not appear lexically.
   facts.append(dict(**v,status=quality,observed_prior={k:q for k,q in z.items() if k!='visible_history_text'}));past.append(z)
  vis=f'{frame} {num} '+sp(tr.text_content())+' '+' '.join(alts)
  h=dict(name=nm,status=state,number=num,frame=frame,jockey=rider,weight=float(wm[1]) if wm else None,sex=sa[1] if sa else None,age=int(sa[2]) if sa else None,color=sa[3] if sa else None,trainer=trainer,official_horse_id=oid,official_horse_url=hu,visible_row_text=vis,visible_draw_cells={'frame':str(frame),'number':str(num)},pedigree=ped,past_runs=past,history_capture_note='公式カード4走欄、個別公式結果未照合は種別未確認。短秒・原文は別証拠資料。')
  horses.append(h);links[nm]=hu;side.append(dict(official_horse_id=oid,name=nm,number=num,frame=frame,frame_cell_first_number=span_source,status=state,prior_facts=facts))
 req(remain==0,'unfinished frame rowspan')
 req([h['number'] for h in horses]==list(range(1,len(horses)+1)),'incomplete or unordered numbered table')
 o=dict(schema=SCHEMA,capture_kind='SYNTHETIC_TEST' if mode=='SYNTHETIC_TEST' else 'OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION',stage=DRAW,race_id=rid,name=name,venue=venue,post_time=post,surface=surface,distance=dist,race_type='jump' if jump else 'flat',observed_at=meta['observed_at'],source_url=src,visible_heading=heading,visible_table_text=heading+'\n'+'\t'.join(headers)+'\n'+'\n'.join(h['visible_row_text'] for h in horses),visible_horse_links=links,complete_table_observed=True,result_fields_excluded=True,observed_count=len(horses),horses=horses,note='可視枠セルとrowspan、馬番、現行行の取消証拠。原文の時計・リンクは別証拠。')
 if '外' in detail:o['course_type']='外'
 if '右' in detail:o['turn']='右'
 if '左' in detail:o['turn']='左'
 return o,side

def delta(old,draw):
 req(old['stage']=='REGISTRATION_UNNUMBERED' and old['race_id']==draw['race_id'] and dt(old['observed_at'])<=dt(draw['observed_at']),'registration binding mismatch')
 a={h['official_horse_id']:h for h in old['horses']};b={h['official_horse_id']:h for h in draw['horses']+draw['official_cancelled_rows']}
 req(len(a)==len(old['horses']) and len(b)==len(draw['horses'])+len(draw['official_cancelled_rows']) and None not in a and None not in b,'identity missing or duplicated')
 cancelled={h['official_horse_id'] for h in draw['official_cancelled_rows']};changes=[];conflicts=[];matched=[]
 for id in sorted(a.keys()&b.keys()):
  x,y=a[id],b[id]
  if x['name']!=y['name']:conflicts.append(dict(official_horse_id=id,old_name=x['name'],new_name=y['name']));continue
  matched.append(dict(official_horse_id=id,name=y['name'],number=y['number'],frame=y['frame'],status='CANCELLED' if id in cancelled else 'DECLARED'))
  if id not in cancelled:
   for k in ('jockey','weight','sex','age','trainer'):
    if x.get(k)!=y.get(k):changes.append(dict(official_horse_id=id,name=y['name'],field=k,old=x.get(k),new=y.get(k)))
 for n in sorted({h['name'] for h in old['horses']}&{h['name'] for h in b.values()}):
  x=next(h for h in old['horses'] if h['name']==n);y=next(h for h in b.values() if h['name']==n)
  if x['official_horse_id']!=y['official_horse_id']:conflicts.append(dict(name=n,old_id=x['official_horse_id'],new_id=y['official_horse_id']))
 cond={k:dict(old=old.get(k),new=draw.get(k)) for k in ('post_time','name','surface','distance','race_type','turn','course_type') if old.get(k)!=draw.get(k)}
 absent=sorted(a.keys()-b.keys());new=sorted(b.keys()-a.keys())
 return dict(matched=matched,cancelled=sorted(cancelled),absent_not_confirmed_cancelled=absent,new_id=new,changes=changes,identity_conflicts=conflicts,condition_delta=cond,status='IDENTITY_OR_CONDITION_REVIEW_REQUIRED' if conflicts or absent or new or cond else 'EXACT_ID_COMPARISON',history_transferred=0)

def run(p,mp,pp,oldp,out,asof,mode='LIVE_FACT',*,old_html=None,old_meta=None,supplement=None):
 paths=list(map(Path,(p,mp,pp,oldp)));p,mp,pp,oldp=paths;meta,plan,old=map(load,(mp,pp,oldp))
 keys=['html','metadata','plan','old_card']
 req(all(x is None for x in (old_html,old_meta,supplement)) or all(x is not None for x in (old_html,old_meta,supplement)),'all historical binding sources required')
 if supplement is not None:
  paths+=list(map(Path,(old_html,old_meta,supplement)));keys+=['old_html','old_metadata','prior_supplement']
 inputs={k:sha(v) for k,v in zip(keys,paths)}
 capture,side=parse(p,meta,plan,asof,mode)
 card,planned=normalize(capture,plan,asof,hashlib.sha256(raw(capture)).hexdigest(),mode=mode)
 comparison=delta(old,card)
 if mode=='SYNTHETIC_TEST':card['stage']='NUMBERED_SYNTHETIC_TEST'
 card['registration_binding_reference']=comparison
 receipt=dict(classification='NUMBERED_FACT_ONLY' if mode=='LIVE_FACT' else mode+'_NOT_LIVE',race_id=card['race_id'],source_sha=inputs['html'],input_sha256=inputs,active_count=len(card['horses']),cancelled_count=len(card['official_cancelled_rows']),planned_delta=planned,identity_delta=comparison,live_fact_handoff_allowed=mode=='LIVE_FACT' and not comparison['identity_conflicts'],predictions_created=0,virtual_tickets_created=0,publication_authorized=False)
 files={'capture.json':raw(capture),'card.json':raw(card),'prior_evidence.json':raw(side)}
 if supplement is not None:
  from prior_binding_v074 import binding
  b=binding(old_html,old_meta,oldp,supplement,side,card)
  files['prior_binding.json']=raw(b);receipt['historical_reference_counts']=b['counts'];receipt['historical_reference_sha']=hashlib.sha256(files['prior_binding.json']).hexdigest()
 files['receipt.json']=raw(receipt)
 dest=Path(out).resolve();req(all(dest!=v.resolve() and dest not in v.resolve().parents and v.resolve().parent not in dest.parents for v in paths),'disjoint input/output required')
 if dest.exists():req(set(x.name for x in dest.iterdir())==set(files) and all((dest/k).read_bytes()==v for k,v in files.items()),'immutable output conflict')
 else:
  dest.parent.mkdir(parents=True,exist_ok=True)
  with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
   stage=Path(tmp)/'stage';stage.mkdir()
   for k,v in files.items():(stage/k).write_bytes(v)
   stage.rename(dest)
 req(all(sha(v)==inputs[k] for k,v in zip(keys,paths)),'source modified')
 return receipt

def main():
 a=argparse.ArgumentParser();a.add_argument('html');a.add_argument('metadata');a.add_argument('plan');a.add_argument('old_card');a.add_argument('output');a.add_argument('--as-of',required=True);a.add_argument('--mode',choices=['LIVE_FACT','ARCHIVE_PROOF','SYNTHETIC_TEST'],default='LIVE_FACT');a.add_argument('--old-html');a.add_argument('--old-meta');a.add_argument('--supplement');q=a.parse_args()
 print(json.dumps(run(q.html,q.metadata,q.plan,q.old_card,q.output,dt(q.as_of),q.mode,old_html=q.old_html,old_meta=q.old_meta,supplement=q.supplement),ensure_ascii=False))
if __name__=='__main__':main()
