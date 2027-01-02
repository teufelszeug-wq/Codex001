"""Bridge verified historical facts into a numbered-card evidence packet.
A source must match an exact official horse ID, past cell, result link,
condition, clock and source time; unresolved facts remain unclassified.
Never modifies the numbered card or forms a target ranking or ticket.
"""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
from collections import Counter
import json,argparse
from numbered_card_v074 import parse,normalize,load,raw,sha,dt,req,delta
from prior_evidence_v073 import classify_verified,official_result_key
from jra_rail_evidence_v070 import digest

ACCEPTED={'VERIFIED_2026_EXACT':'FLAT_2026_CLOCK_REFERENCE_ELIGIBLE','VERIFIED_2026_SHORT_CLOCK':'FLAT_2026_CLOCK_REFERENCE_ELIGIBLE','OLDER_OFFICIAL_FACT_ONLY':'OLDER_OFFICIAL_FACT_ONLY','OFFICIAL_JUMP_EXCLUDED':'OFFICIAL_JUMP_EXCLUDED','OFFICIAL_NONFINISH_EXCLUDED':'OFFICIAL_NONFINISH_EXCLUDED'}
def cellsha(v):return sha256(v['raw_card_cell'].encode()).hexdigest()
def check_observation(v,p):
 return all(v['observed_prior'].get(k)==p.get(k) for k in ('date','venue','race','distance','surface','going','field_size','finish','status'))

def bind(card,side,cat,asof,*,classification='LIVE_FACT',catalog_sha=None):
 req(classification in ('LIVE_FACT','SYNTHETIC_TEST','ARCHIVE_PROOF'),'unknown run class')
 req(card['race_id']==cat['race_id'] and card['stage']==('NUMBERED_SYNTHETIC_TEST' if classification=='SYNTHETIC_TEST' else 'NUMBERED_CONFIRMED'),'race/stage mismatch')
 req((card['official_source_kind']=='SYNTHETIC_TEST')==(classification=='SYNTHETIC_TEST'),'synthetic classification mismatch')
 observed=dt(card['observed_at']);post=dt(card['post_time'])
 req(dt(cat['catalogue_asof'])<=observed<=asof and observed<post,'historical catalogue/observation temporal mismatch')
 if classification=='LIVE_FACT':req(asof<post,'postoff live bind forbidden')
 if classification=='ARCHIVE_PROOF':req(asof>=post,'archive proof only past')
 a={h['official_horse_id']:h for h in cat['horses']};b={h['official_horse_id']:h for h in side}
 req(len(a)==len(cat['horses']) and len(b)==len(side),'duplicate identity')
 active={h['official_horse_id']:h for h in card['horses']};cancel={h['official_horse_id']:h for h in card['official_cancelled_rows']}
 req(set(b)==set(active)|set(cancel) and not set(active)&set(cancel),'current side/card mismatch')
 counts=Counter();rows=[];used_bench={};target=post.date().isoformat()
 for oid,h in b.items():
  c=(active if oid in active else cancel)[oid];req(h['name']==c['name'] and h['number']==c['number'] and h['frame']==c['frame'],'current visible row mismatch')
  old=a.get(oid);cs=Counter();out=[];seen=set()
  if oid in cancel:
   st='CANCELLED_NO_PRIOR_ATTACHMENT';counts[st]+=1;rows.append(dict(official_horse_id=oid,name=h['name'],status=st,prior_facts=[]));continue
  for v in h['prior_facts']:
   if not v.get('observed_prior'):
    st='HOLD_UNPARSED_VISIBLE_HISTORY';out.append(dict(status=st,raw_cell_sha=cellsha(v) if 'raw_card_cell' in v else None));cs[st]+=1;continue
   prior=v['observed_prior'];req(prior['date']<target and v['date']==prior['date'],'future target/prior')
   if not old or old['name']!=h['name']:st='HOLD_NEW_OR_NAME_CONFLICT';q=None
   else:
    matches=[q for q in old['prior_records'] if q['cell_sha']==cellsha(v) and q['source_url']==v['result_url']]
    if len(matches)==1:q=matches[0];st=q['classification']
    else:q=None;st='HOLD_CHANGED_OR_MISSING_EXACT_PRIOR_CELL'
   f=dict(date=v['date'],race=v['race'],raw_clock=v['raw_clock'],normalized_clock=v['normalized_clock'],result_url=v['result_url'],raw_cell_sha=cellsha(v),status=st)
   if q and st in ACCEPTED:
    p=q.get('proof');req(p and p['official_horse_id']==oid and p['horse']['name']==h['name'],'catalogue horse ID/name mismatch')
    req(p['day']==prior['date'] and p['day']<target and dt(p['observed_at'])<=observed,'historical proof time mismatch')
    req(official_result_key(p['source_url'])==v['official_result_key'] and p['race_id']==v['official_result_key'],'official result locator mismatch')
    req(v['raw_clock']==q['raw_clock'] and v['normalized_clock']==q['normalized_clock'] and check_observation(v,q['prior']),'history cell facts mismatch')
    req(classify_verified(v,prior,oid,p)==ACCEPTED[st],'proof classification mismatch')
    unique=(oid,p['race_id']);req(unique not in seen,'duplicate historical result');seen.add(unique)
    f['verified_fact']=p
    if q.get('condition_sample'):
     sample=q['condition_sample'];bid=sample['benchmark_id'];bf=cat['benchmarks'][bid]
     req(digest(bf)==bid and all(s['day']<p['day'] for s in bf['source_races']),'benchmark hash/future mismatch')
     req(all(bf[k]==sample[k] for k in ('status','races','distinct_days','finishers')),'benchmark metadata conflict')
     req(dt(sample['latest_observed_at'])<=observed and all(dt(x['observed_at'])<=observed for x in sample['rail_evidence']),'benchmark observed after capture')
     f['condition_sample']=sample;used_bench[bid]=bf;cs[sample['status']]+=1
    else:req(st not in ('VERIFIED_2026_EXACT','VERIFIED_2026_SHORT_CLOCK'),'2026 comparison receipt missing')
   else:
    # No verified type or clock evaluation for an unmatched row.
    req(not q or q.get('proof') is None,'unknown status carries unexpected proof')
   cs[st]+=1;out.append(f)
  if not out:cs['NO_VISIBLE_PRIOR']=1
  if any(f['status'] in ('VERIFIED_2026_EXACT','VERIFIED_2026_SHORT_CLOCK','OLDER_OFFICIAL_FACT_ONLY') for f in out):cs['horse_with_verified_flat_fact']=1
  if any(f['status'] in ('VERIFIED_2026_EXACT','VERIFIED_2026_SHORT_CLOCK') for f in out):cs['horse_with_verified_2026_fact']=1
  if any(f.get('condition_sample',{}).get('status')=='MATCHED_CONDITION_REFERENCE' for f in out):cs['horse_with_strict_sample']=1
  counts.update(cs)
  row=dict(official_horse_id=oid,name=h['name'],status='ACTIVE_FACTS_ONLY',counts=dict(cs),prior_facts=out)
  if classification=='LIVE_FACT':row.update(number=c['number'],frame=c['frame'])
  rows.append(row)
 counts.update(active_horses=len(active),cancelled_horses=len(cancel),visible_horses=len(side))
 return dict(schema='PRISM_NUMBERED_VERIFIED_PRIOR_FACTS_V075',classification='SYNTHETIC_FACT_BINDING_TEST_NOT_DRAW' if classification=='SYNTHETIC_TEST' else 'NUMBERED_PRIOR_FACTS_ONLY' if classification=='LIVE_FACT' else 'ARCHIVE_FACTS_ONLY',race_id=card['race_id'],source_observed_at=card['observed_at'],catalog_sha=catalog_sha,catalog_base_card_sha=cat['base_card_sha'],counts=dict(counts),rows=rows,benchmarks=used_bench,history_transferred=0,forecast=False,tickets=[],publication_authorized=False)

def run(path,mp,pp,oldp,catp,coveragep,out,asof,mode='LIVE_FACT'):
 path,mp,pp,oldp,catp,coveragep,out=map(Path,(path,mp,pp,oldp,catp,coveragep,out));cat=load(catp);cov=load(coveragep);old=load(oldp)
 req(cat['base_card_sha']==sha(oldp),'old registration SHA mismatch')
 found=[r for r in cov['coverage'] if r['race_id']==cat['race_id']]
 req(len(found)==1 and found[0]['sha']==sha(catp),'catalogue receipt SHA mismatch')
 meta,plan=load(mp),load(pp)
 cap,side=parse(path,meta,plan,asof,mode)
 card,_=normalize(cap,plan,asof,sha256(raw(cap)).hexdigest(),mode=mode)
 d=delta(old,card)
 if mode=='SYNTHETIC_TEST':card['stage']='NUMBERED_SYNTHETIC_TEST'
 # Current card may have different draw/condition; don't silently inherit
 # old horse records based on number/name. Independent current facts remain.
 z=bind(card,side,cat,asof,classification=mode,catalog_sha=sha(catp))
 z['source_html_sha']=sha(path);z['source_meta_sha']=sha(mp);z['plan_sha']=sha(pp);z['baseline_sha']=sha(oldp);z['coverage_sha']=sha(coveragep);z['identity_comparison_status']=d['status']
 sources=(path,mp,pp,oldp,catp,coveragep);req(all(out.resolve()!=p.resolve() and out.resolve() not in p.resolve().parents for p in sources),'output overlaps input')
 b=raw(z)
 if out.exists():req(out.read_bytes()==b,'immutable output conflict; save separate version')
 else:
  out.parent.mkdir(parents=True,exist_ok=True)
  with out.open('xb') as f:f.write(b)
 return z
def main():
 p=argparse.ArgumentParser()
 for n in ('html','metadata','plan','old_card','catalogue','coverage','output'):p.add_argument(n)
 p.add_argument('--as-of',required=True);p.add_argument('--mode',choices=['LIVE_FACT','ARCHIVE_PROOF','SYNTHETIC_TEST'],default='LIVE_FACT')
 q=p.parse_args();z=run(q.html,q.metadata,q.plan,q.old_card,q.catalogue,q.coverage,q.output,dt(q.as_of),q.mode);print(json.dumps(z['counts'],ensure_ascii=False))
if __name__=='__main__':main()
