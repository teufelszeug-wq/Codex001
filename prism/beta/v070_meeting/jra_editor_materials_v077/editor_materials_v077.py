"""PRISM v0.7: specialist presentation packets and deterministic editorial
evidence gate. No simulated draw, forecast, wager, publication or persona claim.
The source receipt is immutable; specialists' projections must rederive exactly.
"""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from datetime import datetime
from fractions import Fraction
from statistics import median
import argparse,json
from shared_jra_evidence_v076 import projection,SPECIALISTS,FLAT,OLDER,put
from numbered_card_v074 import load,sha,raw,req,dt
from prior_evidence_v073 import official_result_key,clock as clock_tenths

ACTUAL={'UNNUMBERED_FACTS','NUMBERED_LIVE_FACTS'}
CLOCK_SCOPE='HISTORICAL_SAME_CONDITION_NOT_CURRENT_ABILITY'
COURSE_SCOPE='VERIFIED_VISIBLE_SUBSET_NOT_FULL_CAREER'
LAP_SCOPE='TOTAL_CLOCK_VERIFIED_AGARI_CARD_ONLY_SECTIONAL_UNOBSERVED'

def verified_bundle(directory,receipt):
 d=Path(directory);sp=d/'shared.json';s=load(sp)
 req(sha(sp)==receipt['shared_sha'] and s['race_id']==receipt['race_id'] and s['classification']==receipt['classification'],'shared receipt mismatch')
 req(s['schema']=='PRISM_SHARED_JRA_EVIDENCE_V076' and s['classification'] in ACTUAL and s['counts']==receipt['counts'],'actual shared facts required')
 req(s['forecast'] is False and not s['tickets'] and s['publication_authorized'] is False,'non-factual source')
 req(dt(s['source']['observed_at'])<=dt(s['asof'])<dt(s['target']['post_time']),'cutoff mismatch')
 req(s['full_career_loaded'] is False and s['current_going']=='UNCONFIRMED' and s['current_rail']=='UNCONFIRMED','unsupported current fields')
 if s['classification']=='UNNUMBERED_FACTS':req(all('number' not in h and 'frame' not in h for h in s['rows']),'unpublished draw')
 views=[]
 for i,actor in enumerate(SPECIALISTS,1):
  rp=receipt['views'][i-1];p=d/f'view_{i}.json';v=load(p)
  req(rp['specialist']==actor and rp['sha']==sha(p) and rp['counts']==v['counts'],'view receipt mismatch')
  req(v==projection(sp,receipt['shared_sha'],actor),'view projection mismatch')
  views.append(v)
 return s,views

def source_index(s):
 out={}
 for h in s['rows']:
  for x in h['prior_facts']:
   eid=x['evidence_id'];req(eid not in out,'duplicate evidence ID')
   r=x.get('verified_result')
   if r:
    req(r['official_horse_id']==h['official_horse_id'] and r['horse']['name']==h['name'] and r['day']==x['date'] and r['day']<s['target']['post_time'][:10] and dt(r['observed_at'])<=dt(s['asof']),'historical proof mismatch')
    req(official_result_key(r['source_url'])==official_result_key(x['result_url'])==r['race_id'] and len(r['source_sha256'])==64,'missing provenance')
   z=dict(horse_id=h['official_horse_id'],name=h['name'],date=x['date'],race=x['race'],classification=x['status'],source_url=x.get('result_url'),raw_cell_sha=x['raw_cell_sha'])
   if r:z.update(verified_source_sha=r['source_sha256'],observed_at=r['observed_at'],verified_result=r)
   if 'card_observed_agari_seconds' in x:
    req(x['agari_provenance']=='OBSERVED_CARD_CELL_NOT_INDEPENDENT_RESULT_VERIFIED','agari provenance mismatch')
    z.update(card_observed_agari_seconds=x['card_observed_agari_seconds'],agari_provenance=x['agari_provenance'])
   if 'condition_sample' in x:
    b=x['condition_sample'];z['condition_sample']=b
    z['benchmark']=s['benchmarks'][b['benchmark_id']]
   out[eid]=z
 return out

def derive(s,views,receipt):
 idx=source_index(s);flat=s['target']['race_type']=='flat';materials=[]
 for i,actor in enumerate(SPECIALISTS):
  v=views[i];items=[];used=set()
  for h in v['rows']:
   oid=h['official_horse_id'];base=dict(horse_id=oid,name=h['name'],status=h['status'],visible_history_count=h['visible_history_count'],verified_2026_count=h['verified_2026_count'],older_fact_count=h['older_fact_count'])
   if 'number' in h:base.update(number=h['number'],frame=h['frame'])
   if h['status']=='CANCELLED_NO_ANALYSIS':
    items.append(dict(**base,observations=[],display_status='CANCELLED_NO_ANALYSIS'));continue
   if actor=='堂前岳':
    records=[]
    for r in h['historical_clock_references']:
     eid=r['evidence_id'];q=idx[eid];req(q['horse_id']==oid and q['classification'] in FLAT,'clock proof mismatch')
     z=dict(evidence_id=eid,date=q['date'],race=q['race'],sample_status=r['sample_status'],sample_days=r['sample_days'],sample_races=r['sample_races'],sample_finishers=r['sample_finishers'])
     if 'difference_tenths' in r:
      req(flat and r['sample_status']=='MATCHED_CONDITION_REFERENCE' and r['sample_days']>=3 and r['sample_races']>=3 and r['sample_finishers']>=24,'sample gate')
      z.update(condition=r['condition'],historical_clock=r['historical_clock'],median_clock_tenths=r['median_clock_tenths'],difference_tenths=r['difference_tenths'],benchmark_id=q['condition_sample']['benchmark_id'],finish=q['verified_result']['horse']['finish'])
     records.append(z);used.add(eid)
    older=h['older_fact_refs'];used.update(older)
    base.update(observations=records,older_fact_refs=older,display_status='FACT_ONLY' if records else 'INSUFFICIENT_EVIDENCE')
   elif actor=='宮坂直矩':
    r=h['verified_visible_conditions'];used.update(z['evidence_id'] for z in r)
    groups=[]
    for scope,label in [('same_venue_surface','course'),('same_distance_surface','distance'),('same_venue_surface_distance','course_distance')]:
     for yr in ('2026','OLDER_FACT_ONLY'):
      ids=[z['evidence_id'] for z in r if z[scope] and z['year_scope']==yr]
      counts=h[label+'_visible_'+yr+'_counts'];fin=[z['finish'] for z in r if z[scope] and z['year_scope']==yr];req(counts==[sum(f==n for f in fin) for n in (1,2,3)]+[sum(f>3 for f in fin)] and sum(counts)==len(ids),'course count denominator mismatch')
      groups.append(dict(scope=label,year_scope=yr,counts=counts,denominator=len(ids),evidence_ids=ids,status='VISIBLE_SUBSET' if ids else 'NO_VERIFIED_MATCH_IN_VISIBLE_SUBSET_NOT_ZERO_CAREER'))
    base.update(observations=r,groups=groups,display_status='FACT_ONLY' if r else 'INSUFFICIENT_EVIDENCE')
   else:
    r=h['clock_observations'];req(all(z['individual_sectional']=='NOT_OBSERVED' for z in r),'invented sectional')
    req(all(z.get('card_observed_agari_seconds')==idx[z['evidence_id']].get('card_observed_agari_seconds') and z.get('agari_provenance')==idx[z['evidence_id']].get('agari_provenance') for z in r),'agari proof mismatch')
    used.update(z['evidence_id'] for z in r);used.update(h['older_fact_refs'])
    base.update(observations=r,older_fact_refs=h['older_fact_refs'],display_status='FACT_ONLY' if r else 'INSUFFICIENT_EVIDENCE')
   items.append(base)
  req(used<=idx.keys(),'unresolved citation')
  materials.append(dict(schema='PRISM_JRA_EDITOR_MATERIAL_V077',specialist=actor,race_id=s['race_id'],classification=s['classification'],target_scope=v['target_scope'],shared_input_sha=receipt['shared_sha'],view_sha=receipt['views'][i]['sha'],scope=(CLOCK_SCOPE,COURSE_SCOPE,LAP_SCOPE)[i],rows=items,evidence_ids=sorted(used),generated_by='DETERMINISTIC_SOURCE_PROJECTION_NOT_PERSONA_SESSION',forecast=False,tickets=[],publication_authorized=False))
 return materials,idx

def editor(s,materials,idx,receipt):
 # Editor mechanism checks exact data projection, not a claim of independent LLM discussion.
 a,b,c=materials;strict=[];matches=0;clock=0;agari=0;holds=0
 for ar,br,cr in zip(a['rows'],b['rows'],c['rows']):
  req(ar['horse_id']==br['horse_id']==cr['horse_id'] and ar['name']==br['name']==cr['name'],'specialist horse order mismatch')
  for x in ar['observations']:
   if 'difference_tenths' not in x: holds+=1;continue
   eid=x['evidence_id'];q=idx[eid];p=q['verified_result'];y=next(r for r in br['observations'] if r['evidence_id']==eid);z=next(r for r in cr['observations'] if r['evidence_id']==eid)
   req(x['historical_clock']==z['official_total_clock']==p['horse']['time'] and x['finish']==y['finish']==z['finish'],'cross-specialist proof discrepancy')
   req(x['condition']==q['benchmark']['condition'] and x['median_clock_tenths']==q['benchmark']['median_clock_tenths'],'benchmark mismatch')
   req(all(x['condition'][k]==p[k] for k in ('venue','surface','distance','going','category')),'different conditions merged')
   req(all(v['day']<p['day'] for v in q['benchmark']['source_races']),'lookahead benchmark')
   samples=q['benchmark']['source_races'];req(len(samples)==x['sample_races'] and len({t['day'] for t in samples})==x['sample_days'] and sum(t['finishers'] for t in samples)==x['sample_finishers'],'sample cohort mismatch')
   req(median([Fraction(t['median_clock_tenths']) for t in samples])==Fraction(x['median_clock_tenths']) and Fraction(clock_tenths(x['historical_clock']))-Fraction(x['median_clock_tenths'])==Fraction(x['difference_tenths']),'median/difference calculation mismatch')
   req(q['benchmark']['condition']['surface']!='turf' or q['benchmark']['condition']['rail'] in ('A','B','C','D'),'unknown rail strict comparison')
   strict.append(dict(horse_id=ar['horse_id'],name=ar['name'],evidence_id=eid,history_date=q['date'],same_venue_surface_distance=y['same_venue_surface_distance'],finish=x['finish'],clock=x['historical_clock'],median_clock_tenths=x['median_clock_tenths'],difference_tenths=x['difference_tenths'],condition=x['condition'],sample_days=x['sample_days'],sample_races=x['sample_races'],sample_finishers=x['sample_finishers'],agari_card_seconds=z.get('card_observed_agari_seconds'),individual_sectional=z['individual_sectional']))
  matches+=sum(g['denominator'] for g in br.get('groups',[]) if g['scope']=='course_distance')
  clock+=len(cr['observations']);agari+=sum('card_observed_agari_seconds' in z for z in cr['observations'])
 if s['target']['race_type']!='flat':req(not strict and not matches,'jump comparison prohibited')
 return dict(schema='PRISM_JRA_EDITOR_GATE_V077',editor_role='篠宮律',review_method='DETERMINISTIC_EVIDENCE_CHECK_NOT_INDEPENDENT_PERSONA_SESSION',status='INTERNAL_EVIDENCE_CHECK_PASSED',race_id=s['race_id'],classification=s['classification'],shared_input_sha=receipt['shared_sha'],inputs=[sha256(raw(m)).hexdigest() for m in materials],source_index_sha=sha256(raw(idx)).hexdigest(),strict_historical_examples=strict,counts=dict(horses=len(a['rows']),strict=len(strict),held_clock_references=holds,course_distance_matches=matches,verified_total_clocks=clock,card_agari=agari),limits=['番号未公開のときは馬番・枠番なし','通算成績ではなく確認済み可視過去走のみ','当日の馬場・使用コース未確認','総時計は公式確認、上がり3Fは出馬表観測、個別区間未確認','数値は歴史的比較、能力順位・勝率・券は生成しない'],forecast=False,tickets=[],publication_authorized=False)

def build(directory,receipt,out):
 s,vs=verified_bundle(directory,receipt);ms,idx=derive(s,vs,receipt);review=editor(s,ms,idx,receipt)
 d=Path(out);refs=[put(d/f'material_{i+1}.json',m) for i,m in enumerate(ms)]
 req(refs==review['inputs'],'material SHA drift');put(d/'source_index.json',idx);h=put(d/'editor_gate.json',review)
 return dict(race_id=s['race_id'],classification=s['classification'],shared_sha=receipt['shared_sha'],material_shas=refs,source_index_sha=review['source_index_sha'],gate_sha=h,counts=review['counts'])

def batch(source,out,*,expected_coverage_sha):
 source=Path(source).resolve();out=Path(out).resolve();req(source!=out and source not in out.parents and out not in source.parents,'output overlaps source')
 p=source/'coverage.json';req(sha(p)==expected_coverage_sha,'coverage source SHA mismatch');c=load(p)
 req(c['forecast'] is False and not c['tickets'] and c['publication_authorized'] is False,'non-factual coverage')
 rows=c['receipts'];req(len({r['race_id'] for r in rows})==len(rows),'duplicate race receipt')
 req(set(r['race_id'] for r in rows)=={x.name for x in source.iterdir() if x.is_dir()},'source race coverage mismatch')
 receipts=[build(source/r['race_id'],r,out/r['race_id']) for r in rows];ct=Counter()
 for r in receipts:ct.update(r['counts'])
 data=dict(schema='PRISM_JRA_EDITOR_BATCH_V077',source_coverage_sha=expected_coverage_sha,races=len(receipts),specialist_materials=3*len(receipts),counts=dict(ct),receipts=receipts,forecast=False,tickets=[],publication_authorized=False)
 put(out/'coverage.json',data);return data

def main():
 p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('out');p.add_argument('--coverage-sha',required=True)
 x=p.parse_args();r=batch(x.source,x.out,expected_coverage_sha=x.coverage_sha);print(json.dumps({k:v for k,v in r.items() if k!='receipts'},ensure_ascii=False))
if __name__=='__main__':main()

def verify_material_packet(source,receipt,packet):
 """Recompute from independently pinned input before layout/quotation."""
 s,vs=verified_bundle(source,receipt);ms,idx=derive(s,vs,receipt);review=editor(s,ms,idx,receipt)
 p=Path(packet)
 for i,m in enumerate(ms,1):
  req(load(p/f'material_{i}.json')==m and sha(p/f'material_{i}.json')==review['inputs'][i-1],'material mismatch on reader gate')
 req(load(p/'source_index.json')==idx and sha(p/'source_index.json')==review['source_index_sha'],'source index mismatch')
 req(load(p/'editor_gate.json')==review,'editor gate mismatch')
 return review
