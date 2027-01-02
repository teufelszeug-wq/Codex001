from pathlib import Path
from lxml import html
import json,sys,hashlib,re
from datetime import datetime
from collections import Counter
from jra_clock_reference_v070 import build_index,match,key,benchmark
from jra_rail_evidence_v070 import enrich_library,digest
from prior_evidence_v073 import visible_prior,classify_verified
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):
 p.parent.mkdir(exist_ok=True,parents=True);p.write_text(json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
def run(root,libp,out,asof):
 # Verify originals and source manifests, not self-authored data.
 for d in ('c24','c25','c27','c28','raw4','raw5'):
  p=root/d;m=load(p/'manifest.json')
  assert all(sha((p/n) if (p/n).exists() else (p/'raw'/n))==h for n,h in m.items()),d
 c27=root/'c27';c28=root/'c28';audit=load(c28/'gap_audit.json');prev=load(c27/'coverage.json');rail=load(c27/'rail_records.json')
 assert sha(c27/'coverage.json')==audit['previous_C27_coverage_sha'] and audit['classification']=='FACT_ONLY'
 assert sha(root/'reproduced28/gap_audit.json')==sha(c28/'gap_audit.json')
 assert sha(libp)==prev['raw_library_sha'] and len(load(libp))==3462
 records=load(libp);assert all(datetime.fromisoformat(x['capture_at'])<=asof for x in records)
 enriched,binding=enrich_library(records,list(rail['records'].values()));assert binding==rail['race_bindings']
 by,idx=build_index(enriched);same={r['race_id']:r for r in enriched}
 lookup={(a['race_id'],a['horse_id'],a['index']):a for a in audit['rows']};assert len(lookup)==142
 counts=Counter();basecounts=Counter();seen=set();receipts=[];changes={};all_new_benchmarks={}
 for p in sorted((c27/'reports').glob('*.json')):
  old=load(p);rid=old['race_id'];d=old['date'];which='4' if d=='2027-01-04' else '5'
  card=root/('c2'+('4' if which=='4' else '5'))/'normalized'/rid/'card.json';assert sha(card)==old['card_sha'];o=load(card)
  raw=root/('raw'+which)/'raw'/((rid.split('-')[2]+rid.split('-')[3] if which=='4' else rid)+'.html');meta=load(raw.with_suffix('.capture.json'));assert sha(raw)==meta['sha256']
  assert datetime.fromisoformat(meta['observed_at'])<=asof<datetime.fromisoformat(o['post_time'])
  doc=html.fromstring(raw.read_bytes().decode('cp932'));tb=doc.xpath('//table[caption[contains(.,"出馬表")]]')[0];visible={}
  for tr in tb.xpath('./tbody/tr'):
   cells=tr.xpath('./td');link=cells[2].xpath('.//div[@class="name"]/a/@href')[0];oid='JRA:'+re.search(r'dud(?:00|10)(\d{10})/',link)[1];assert oid not in visible;visible[oid]=cells[4:]
  assert len(visible)==len(old['horses'])
  rr=[];rc=Counter();newb={};newrail={};basecounts.update(old['counts'])
  for horse in old['horses']:
   oid=horse['official_horse_id'];hc=Counter();supp=[]
   for i,base in enumerate(horse['past_runs']):
    k=rid,oid,i
    if k not in lookup:
     assert base['status'] not in ('NO_UNIQUE_OFFICIAL_PRIOR_MATCH','NO_PRIOR_CLOCK_OR_ID');continue
    a=lookup[k];seen.add(k);prior=base['card_observation'];assert a['prior']==prior and a['previous_status']==base['status'] and a['name']==horse['name'] and a['card_source']==meta
    candidates=[visible_prior(c,meta['url'],d) for c in visible[oid] if c.xpath('.//div[@class="date"]')]
    v=[z for z in candidates if all(z[f]==prior[f] for f in ('date','venue','race'))];assert len(v)==1;v=v[0]
    assert all(v[f]==a[f] for f in ('raw_clock','raw_class','raw_card_cell','result_url'))
    q=a.get('verified_result');kind=classify_verified(v,prior,oid,dict(q,official_horse_id=oid) if q else None)
    s=dict(index=i,old_status=base['status'],audit_status=a['classification'],classification=kind,visible_clock_representation=v['clock_representation'],raw_clock=v['raw_clock'],normalized_clock=v['normalized_clock'],source_url=v['result_url'],condition_sample=None)
    if kind=='FLAT_2026_CLOCK_REFERENCE_ELIGIBLE':
     assert a['classification']=='OFFICIAL_SUBMINUTE_CLOCK_CONFIRMED' and v['clock_representation']=='SECONDS_ONLY'
     assert prior.get('time') is None and v['clock_tenths']==a['verified_clock_tenths']
     # Exact historical match under fixed 2026 archive. Only the lexical time changes.
     amended=dict(prior,time=v['normalized_clock'])
     m,reason=match(amended,oid,idx);assert m and reason is None
     r,h=m;assert r['race_id']==q['race_id'] and r['source_sha']==q['source_sha256'] and h['time_tenths']==v['clock_tenths']
     bc=benchmark(r,by[key(r['condition'])]);assert all(x['day']<r['day'] for x in bc['source_races'])
     b_id=digest(bc);newb[b_id]=bc;all_new_benchmarks[b_id]=bc
     s.update(normalized_prior=amended,matched_result=dict(race_id=r['race_id'],condition=r['condition'],starters=r['starters'],observed_time_tenths=h['time_tenths'],source_sha=r['source_sha'],source_url=r['source_url'],capture_at=r['capture_at']),condition_sample=dict(status=bc['status'],races=bc['races'],distinct_days=bc['distinct_days'],finishers=bc['finishers'],benchmark_id=b_id))
     for n in [r['race_id']]+[b['race_id'] for b in bc['source_races']]:
      if n in binding:newrail[n]=binding[n]
     hc[bc['status']]+=1
     if r['condition']['surface']=='turf':hc['verified_rail' if r['condition']['rail']!='UNKNOWN' else 'unknown_rail']+=1
    elif kind=='OLDER_OFFICIAL_FACT_ONLY':
     assert a['classification']=='OFFICIAL_PRIOR_RESULT_CONFIRMED' and q['day'][:4]=='2025';s['historical_fact']=q
    elif kind=='OFFICIAL_JUMP_EXCLUDED':
     assert a['classification']=='OFFICIAL_JUMP_CONFIRMED_EXCLUDE_FLAT';s['jump_fact']=q;assert same[q['race_id']]['classification']=='UNSUPPORTED_OR_JUMP'
    elif kind=='OFFICIAL_NONFINISH_EXCLUDED':
     assert a['classification']=='OFFICIAL_NONFINISH_CONFIRMED_NO_CLOCK';s['nonfinish_fact']=q
    else:
     assert not q and a['classification'] in ('NAR_OR_NON_JRA_LINK_MISSING','HISTORICAL_OFFICIAL_RESULT_NOT_IN_AVAILABLE_ARCHIVE')
     s['classification']=a['classification'];s['reason']='No verified official linked result; do not interpret as a loss or missing ability.'
    hc[s['classification']]+=1;supp.append(s)
   n=horse['counts'].get('EXACT_HISTORICAL_MATCH',0)+hc['FLAT_2026_CLOCK_REFERENCE_ELIGIBLE']
   if n:rc['horse_with_2026_exact']+=1
   if n or hc['OLDER_OFFICIAL_FACT_ONLY']:rc['horse_with_verified_flat_history']+=1
   if horse['counts'].get('MATCHED_CONDITION_REFERENCE',0)+hc['MATCHED_CONDITION_REFERENCE']:rc['horse_with_strict_sample']+=1
   rc.update(hc);rr.append(dict(official_horse_id=oid,name=horse['name'],base_past_runs=len(horse['past_runs']),base_exact_count=horse['counts'].get('EXACT_HISTORICAL_MATCH',0),new_2026_exact_count=hc['FLAT_2026_CLOCK_REFERENCE_ELIGIBLE'],supplements=supp,counts=dict(hc)))
  rc.update(horses=len(rr),races=1)
  doc=dict(schema='PRISM_HISTORICAL_PRIOR_SUPPLEMENT_V073',race_id=rid,classification='UNNUMBERED_FACT_ONLY_SUPPLEMENT',base_report_sha=sha(p),base_card_sha=sha(card),source_audit_sha=sha(c28/'gap_audit.json'),horses=rr,counts=dict(rc),new_benchmarks=newb,new_rail_bindings=newrail,forecast=False,tickets=[],actual_purchase=False,publication_authorized=False)
  f=out/'reports'/p.name;write(f,doc);counts.update(rc);receipts.append(dict(race_id=rid,sha=sha(f),base_sha=sha(p),supplement_rows=sum(len(row['supplements']) for row in rr)))
 assert seen==set(lookup) and counts['races']==48 and counts['horses']==722
 assert counts['FLAT_2026_CLOCK_REFERENCE_ELIGIBLE']==29 and counts['OLDER_OFFICIAL_FACT_ONLY']==27 and counts['OFFICIAL_JUMP_EXCLUDED']==10 and counts['OFFICIAL_NONFINISH_EXCLUDED']==2
 assert counts['NAR_OR_NON_JRA_LINK_MISSING']==33 and counts['HISTORICAL_OFFICIAL_RESULT_NOT_IN_AVAILABLE_ARCHIVE']==41
 assert basecounts['EXACT_HISTORICAL_MATCH']==1789
 assert counts['MATCHED_CONDITION_REFERENCE']+counts['LIMITED_UNKNOWN_RAIL']+counts['HOLD_LOW_SAMPLE']==29
 info=dict(schema='PRISM_PRIOR_SUPPLEMENT_29',as_of=asof.isoformat(),base_coverage_sha=sha(c27/'coverage.json'),audit_sha=sha(c28/'gap_audit.json'),raw_library_sha=sha(libp),baseline_counts=dict(basecounts),counts=dict(counts),combined_2026_exact=1789+29,combined_2026_strict=basecounts['MATCHED_CONDITION_REFERENCE']+counts['MATCHED_CONDITION_REFERENCE'],combined_2026_limited=basecounts['LIMITED_UNKNOWN_RAIL']+counts['LIMITED_UNKNOWN_RAIL'],combined_2026_low_sample=basecounts['HOLD_LOW_SAMPLE']+counts['HOLD_LOW_SAMPLE'],combined_verified_rail=basecounts['verified_rail']+counts['verified_rail'],combined_unknown_rail=basecounts['unknown_rail']+counts['unknown_rail'],new_unique_benchmarks=len(all_new_benchmarks),races=receipts,forecast=False,tickets=[],actual_purchase=False,publication_authorized=False)
 write(out/'coverage.json',info);print(json.dumps({k:v for k,v in info.items() if k!='races'},ensure_ascii=False))
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),datetime.fromisoformat(sys.argv[4]))
