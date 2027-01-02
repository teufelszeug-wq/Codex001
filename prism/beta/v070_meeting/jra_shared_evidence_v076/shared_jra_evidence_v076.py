"""Immutable central specialist evidence from verified catalogue or real numbered
binding. No rankings, probabilities, tickets, target results or publication.
All three projections read identical serialized shared input and its SHA."""
from pathlib import Path
from collections import Counter
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
from urllib.parse import urljoin
import json, argparse, tempfile, re
from lxml import html
from numbered_card_v074 import load,sha,raw,req,dt,direct,parse,normalize
from prior_evidence_v073 import visible_prior,classify_verified,clock
from bind_verified_priors_v075 import ACCEPTED, run as bind_run
from jra_rail_evidence_v070 import digest

FLAT={'VERIFIED_2026_EXACT','VERIFIED_2026_SHORT_CLOCK'}
OLDER='OLDER_OFFICIAL_FACT_ONLY'
SPECIALISTS=('堂前岳','宮坂直矩','高梨慧')
def put(p,x):
 p=Path(p);b=raw(x);p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():req(p.read_bytes()==b,'immutable output conflict')
 else:
  with p.open('xb') as f:f.write(b)
 return sha(p)
def identity(rows):
 d={h['official_horse_id']:h for h in rows}
 req(len(d)==len(rows),'duplicate horse ID')
 return d
def verify_catalog(cp,catp,covp,asof):
 cat,cov,card=map(load,(catp,covp,cp))
 req(cat['base_card_sha']==sha(cp) and cat['race_id']==card['race_id'],'catalogue/card mismatch')
 entries=[x for x in cov['coverage'] if x['race_id']==cat['race_id']]
 req(len(entries)==1 and entries[0]['sha']==sha(catp),'catalogue receipt SHA mismatch')
 req(dt(cat['catalogue_asof'])<=asof<dt(card['post_time']),'catalogue cutoff')
 req(cat['classification']=='FACT_ONLY_NO_TARGET_FORECAST' and not cat['forecast'] and not cat['tickets'],'catalogue not facts')
 return card,cat
def visible_cells(path,meta,day):
 d=html.fromstring(Path(path).read_bytes().decode('cp932'))
 tb=d.xpath('//table[caption[contains(.,"出馬表")]]');req(len(tb)==1,'table unavailable')
 out={}
 for tr in tb[0].xpath('./tbody/tr'):
  a=direct(tr,'horse')[0].xpath('.//div[@class="name"]/a');req(len(a)==1,'official identity missing')
  oid='JRA:'+re.search(r'dud(?:00|10)(\d{10})/',a[0].get('href'))[1]
  req(oid not in out,'duplicate visible identity')
  out[oid]=[visible_prior(c,meta['url'],day) for c in direct(tr,'past') if c.xpath('.//div[@class="date"]')]
 return out
def cellhash(v):return sha256(v['raw_card_cell'].encode()).hexdigest()
def sample_check(proof,sample,bf,asof):
 req(digest(bf)==sample['benchmark_id'],'benchmark SHA mismatch')
 req(all(bf[k]==sample[k] for k in ('status','races','distinct_days','finishers')),'sample metadata mismatch')
 req(bf['prior_date']==proof['day'] and all(r['day']<proof['day'] for r in bf['source_races']),'future sample')
 req(dt(sample['latest_observed_at'])<=asof and all(dt(r['observed_at'])<=asof for r in sample['rail_evidence']),'sample observed after cutoff')
 req(all(bf['condition'][k]==proof[k] for k in ('venue','surface','distance','going','category')),'sample condition mismatch')
 if sample['status']=='MATCHED_CONDITION_REFERENCE':
  req(sample['distinct_days']>=3 and sample['races']>=3 and sample['finishers']>=24 and bf['median_clock_tenths'] is not None,'strict sample insufficient')
  req(bf['condition']['surface']!='turf' or bf['condition']['rail'] in ('A','B','C','D'),'unknown turf rail')
 elif sample['status'] not in ('HOLD_LOW_SAMPLE','LIMITED_UNKNOWN_RAIL'):raise ValueError('unknown sample status')
def record(r,v,oid,name,cat,asof,target):
 st=r['classification'];p=r.get('proof');s=r.get('condition_sample')
 req(r['date']<target and r['cell_sha']==cellhash(v) and r['source_url']==v['result_url'],'prior cell/time mismatch')
 q=dict(evidence_id=sha256(raw([oid,r['cell_sha'],r['source_url']])).hexdigest(),date=r['date'],race=r['race'],raw_cell_sha=r['cell_sha'],result_url=r['source_url'],status=st)
 if st not in ACCEPTED:
  req(p is None and s is None,'unverified reference carries proof')
  return q
 req(p['official_horse_id']==oid and p['horse']['name']==name and p['day']==r['date'] and dt(p['observed_at'])<=asof,'prior proof ID/time mismatch')
 req(classify_verified(v,r['prior'],oid,p)==ACCEPTED[st],'official proof classification drift')
 q['verified_result']=p
 if st in FLAT:
  req(s is not None,'missing condition sample')
  bf=cat['benchmarks'][s['benchmark_id']];sample_check(p,s,bf,asof)
  q['condition_sample']=s
  # The prior card contains an observed 3F value; result proof did not verify it.
  if r['prior'].get('agari') is not None:
   q['card_observed_agari_seconds']=r['prior']['agari']
   q['agari_provenance']='OBSERVED_CARD_CELL_NOT_INDEPENDENT_RESULT_VERIFIED'
 elif st==OLDER:
  req(s is None,'older result must not enter 2026 benchmark')
 else:req(s is None,'excluded result must not enter benchmark')
 return q
def common(card,cat,cells,asof,mode,*,source,allowed=None,baseline=None):
 ch,old=identity(card['horses']),identity(cat['horses']);canc=identity(card.get('official_cancelled_rows',[]))
 req(not set(ch)&set(canc) and set(cells)==set(ch)|set(canc),'visible horse set mismatch')
 if mode=='UNNUMBERED_FACTS':req(set(ch)==set(old) and all(h['number'] is None and h['frame'] is None for h in ch.values()),'unnumbered registration mismatch')
 rows=[];bench={};counts=Counter();day=dt(card['post_time']).date().isoformat()
 for oid,h in ch.items():
  v=cells[oid];oldh=old.get(oid);hist=[];seen=set()
  if oldh and oldh['name']!=h['name']:
   req(mode!='UNNUMBERED_FACTS','baseline horse name mismatch');oldh=None
  oldcells={x['cell_sha']:x for x in oldh['prior_records']} if oldh else {}
  req(not oldh or len(oldcells)==len(oldh['prior_records']),'repeated prior cell')
  bound=allowed.get(oid,{}) if allowed is not None else None
  for c in v:
   k=cellhash(c);req(k not in seen,'duplicate current prior cell');seen.add(k)
   r=oldcells.get(k)
   if r and (bound is None or k in bound and bound[k]['status']==r['classification']):
    z=record(r,c,oid,h['name'],cat,asof,day)
    if bound is not None and r['classification'] in ACCEPTED:req(bound[k]['verified_fact']==z['verified_result'],'bound result mismatch')
   else:z=dict(evidence_id=sha256(raw([oid,k,c.get('result_url')])).hexdigest(),date=c.get('date'),race=c.get('race'),raw_cell_sha=k,status='HOLD_UNPARSED_OR_UNBOUND_VISIBLE_HISTORY',result_url=c.get('result_url'))
   hist.append(z);counts[z['status']]+=1
   if 'condition_sample' in z:
    ss=z['condition_sample'];counts[ss['status']]+=1;bench[ss['benchmark_id']]=cat['benchmarks'][ss['benchmark_id']]
  if not hist:counts['NO_VISIBLE_PRIOR']+=1
  n=sum(z['status'] in FLAT for z in hist);older=sum(z['status']==OLDER for z in hist);strict=sum(z.get('condition_sample',{}).get('status')=='MATCHED_CONDITION_REFERENCE' for z in hist)
  counts['horse_with_2026_fact']+=bool(n);counts['horse_with_flat_fact']+=bool(n+older);counts['horse_with_strict_sample']+=bool(strict)
  row=dict(official_horse_id=oid,name=h['name'],status='ACTIVE_FACTS_ONLY',visible_history_count=len(hist),verified_2026_count=n,older_fact_count=older,strict_reference_count=strict,history_completeness='VISIBLE_CARD_ONLY_NOT_FULL_CAREER',prior_facts=hist)
  if mode=='NUMBERED_LIVE_FACTS':row.update(number=h['number'],frame=h['frame'])
  rows.append(row)
 for oid,h in canc.items():
  counts['cancelled_horses']+=1;row=dict(official_horse_id=oid,name=h['name'],status='CANCELLED_NO_ANALYSIS',visible_history_count=len(cells[oid]),verified_2026_count=0,older_fact_count=0,strict_reference_count=0,prior_facts=[])
  if mode=='NUMBERED_LIVE_FACTS':row.update(number=h['number'],frame=h['frame'])
  rows.append(row)
 counts.update(active_horses=len(ch),visible_horses=len(rows),races=1)
 return dict(schema='PRISM_SHARED_JRA_EVIDENCE_V076',classification=mode,race_id=card['race_id'],asof=asof.isoformat(),source=source,target={k:card.get(k) for k in ('venue','surface','distance','turn','race_type','post_time')},rows=rows,benchmarks=bench,counts=dict(counts),current_going='UNCONFIRMED',current_rail='UNCONFIRMED',full_career_loaded=False,forecast=False,tickets=[],publication_authorized=False)
def unnumbered(path,mp,cp,catp,covp,at):
 card,cat=verify_catalog(cp,catp,covp,at);meta=load(mp)
 req(card['stage']=='REGISTRATION_UNNUMBERED' and not card['prediction_eligible'],'not unnumbered factual card')
 req(sha(path)==meta['sha256']==cat['base_raw_sha'] and sha(mp)==cat['base_meta_sha'],'official raw/meta mismatch')
 req(dt(meta['observed_at'])==dt(card['observed_at'])<=at,'capture cutoff')
 cells=visible_cells(path,meta,cat['date'])
 return common(card,cat,cells,at,'UNNUMBERED_FACTS',source=dict(raw_sha=sha(path),meta_sha=sha(mp),baseline_card_sha=sha(cp),catalog_sha=sha(catp),coverage_sha=sha(covp),observed_at=meta['observed_at']))
def numbered(path,mp,plan,cp,catp,covp,at,*,synthetic=False):
 old,cat=verify_catalog(cp,catp,covp,at);mode='SYNTHETIC_TEST' if synthetic else 'LIVE_FACT'
 with tempfile.TemporaryDirectory() as td:
  bound=bind_run(path,mp,plan,cp,catp,covp,Path(td)/'bound.json',at,mode)
  meta,p=load(mp),load(plan);cap,_=parse(path,meta,p,at,mode)
  card,_=normalize(cap,p,at,sha256(raw(cap)).hexdigest(),mode=mode)
  cells=visible_cells(path,meta,cat['date'])
  allowed={h['official_horse_id']:{z.get('raw_cell_sha'):z for z in h['prior_facts']} for h in bound['rows']}
  return common(card,cat,cells,at,'SYNTHETIC_BINDING_TEST_NOT_DRAW' if synthetic else 'NUMBERED_LIVE_FACTS',source=dict(raw_sha=sha(path),meta_sha=sha(mp),plan_sha=sha(plan),baseline_card_sha=sha(cp),catalog_sha=sha(catp),coverage_sha=sha(covp),bound_sha=sha256(raw(bound)).hexdigest(),observed_at=meta['observed_at']),allowed=allowed)

def projection(path,expected_sha,specialist):
 req(specialist in SPECIALISTS and sha(path)==expected_sha,'unknown specialist or shared SHA mismatch')
 s=load(path);req(s['schema']=='PRISM_SHARED_JRA_EVIDENCE_V076' and not s['forecast'] and not s['tickets'],'wrong shared schema')
 rows=[];ct=Counter();t=s['target'];flat_target=t['race_type']=='flat'
 for h in s['rows']:
  base={k:h[k] for k in ('official_horse_id','name','status','visible_history_count','verified_2026_count','older_fact_count','strict_reference_count','history_completeness') if k in h}
  if 'number' in h:base.update(number=h['number'],frame=h['frame'])
  flat=[z for z in h['prior_facts'] if z['status'] in FLAT]
  older=[z for z in h['prior_facts'] if z['status']==OLDER]
  # Distinct views of the very same shared facts, never scored across horses.
  if specialist=='堂前岳':
   refs=[]
   for z in flat:
    sm=z['condition_sample'];bf=s['benchmarks'][sm['benchmark_id']];p=z['verified_result'];v=dict(evidence_id=z['evidence_id'],sample_status=sm['status'],sample_races=sm['races'],sample_days=sm['distinct_days'],sample_finishers=sm['finishers'])
    if sm['status']=='MATCHED_CONDITION_REFERENCE' and flat_target:
     q=clock(p['horse']['time']);v.update(historical_clock=p['horse']['time'],median_clock_tenths=bf['median_clock_tenths'],difference_tenths=str(Fraction(q)-Fraction(bf['median_clock_tenths'])),condition=bf['condition']);ct['strict_clock_references']+=1
    if not flat_target:v['comparison_for_target']='UNSUPPORTED_JUMP_TARGET_FACT_ONLY'
    refs.append(v)
   base.update(historical_clock_references=refs,older_fact_refs=[z['evidence_id'] for z in older],interpretation='HISTORICAL_SAME_CONDITION_COMPARISON_NOT_ABILITY_SCORE')
  elif specialist=='宮坂直矩':
   records=[]
   for z in flat+older:
    p=z['verified_result'];same_surface=flat_target and p['surface']==t['surface'];same_course=same_surface and p['venue']==t['venue'];same_distance=same_surface and p['distance']==t['distance'];sm=z.get('condition_sample');bf=s['benchmarks'][sm['benchmark_id']] if sm else None
    records.append(dict(evidence_id=z['evidence_id'],year_scope='2026' if z in flat else 'OLDER_FACT_ONLY',venue=p['venue'],surface=p['surface'],distance=p['distance'],going=p['going'],finish=p['horse']['finish'],same_venue_surface=same_course,same_distance_surface=same_distance,same_venue_surface_distance=same_course and same_distance,prior_rail=bf['condition']['rail'] if bf else 'UNKNOWN',prior_route=bf['condition']['route'] if bf else 'UNKNOWN'))
   for scope,target in [('same_venue_surface','course'),('same_distance_surface','distance'),('same_venue_surface_distance','course_distance')]:
    selected=[r for r in records if r[scope]]
    for year in ('2026','OLDER_FACT_ONLY'):
     a=[r for r in selected if r['year_scope']==year]
     base[target+'_visible_'+year+'_counts']=[sum(r['finish']==n for r in a) for n in (1,2,3)]+[sum(r['finish']>3 for r in a)]
    ct[target+'_matches']+=len(selected)
   base.update(verified_visible_conditions=records,interpretation='VISIBLE_VERIFIED_SUBSET_NOT_CAREER_RECORD_OR_CURRENT_GOING')
  else:
   clocks=[]
   for z in flat:
    p=z['verified_result'];v=dict(evidence_id=z['evidence_id'],date=p['day'],venue=p['venue'],distance=p['distance'],surface=p['surface'],going=p['going'],official_total_clock=p['horse']['time'],finish=p['horse']['finish'],sample_status=z['condition_sample']['status'],individual_sectional='NOT_OBSERVED')
    if 'card_observed_agari_seconds' in z:v.update(card_observed_agari_seconds=z['card_observed_agari_seconds'],agari_provenance=z['agari_provenance']);ct['card_agari_observations']+=1
    clocks.append(v)
   base.update(clock_observations=clocks,older_fact_refs=[z['evidence_id'] for z in older],interpretation='TOTAL_CLOCK_AND_CARD_AGARI_DISTINCT_NO_INDIVIDUAL_SECTIONAL')
  rows.append(base)
 ct.update(horses=len(rows),active_horses=s['counts']['active_horses'])
 return dict(schema='PRISM_JRA_SPECIALIST_FACT_VIEW_V076',specialist=specialist,race_id=s['race_id'],classification=s['classification'],target_scope='FLAT_HISTORICAL_FACTS_ONLY' if flat_target else 'UNSUPPORTED_JUMP_TARGET_FACT_ONLY',shared_input_sha=expected_sha,counts=dict(ct),rows=rows,forecast=False,tickets=[],publication_authorized=False)
def write_bundle(shared,out):
 out=Path(out);sp=out/'shared.json';h=put(sp,shared);views=[]
 for i,name in enumerate(SPECIALISTS):
  v=projection(sp,h,name);p=out/f'view_{i+1}.json';views.append(dict(specialist=name,sha=put(p,v),counts=v['counts']))
 return dict(race_id=shared['race_id'],shared_sha=h,counts=shared['counts'],views=views,classification=shared['classification'])
def main():
 p=argparse.ArgumentParser()
 for k in ('html','metadata','old_card','catalogue','coverage','out'):p.add_argument(k)
 p.add_argument('--as-of',required=True);p.add_argument('--plan');p.add_argument('--synthetic-test',action='store_true')
 x=p.parse_args();at=dt(x.as_of)
 if x.synthetic_test:req(x.plan,'synthetic mode requires plan')
 z=numbered(x.html,x.metadata,x.plan,x.old_card,x.catalogue,x.coverage,at,synthetic=x.synthetic_test) if x.plan else unnumbered(x.html,x.metadata,x.old_card,x.catalogue,x.coverage,at)
 src=[Path(v).resolve() for v in (x.html,x.metadata,x.old_card,x.catalogue,x.coverage,x.plan) if v];out=Path(x.out).resolve();req(all(out!=p and out not in p.parents for p in src),'output overlaps input');print(json.dumps(write_bundle(z,x.out),ensure_ascii=False))
if __name__=='__main__':main()
