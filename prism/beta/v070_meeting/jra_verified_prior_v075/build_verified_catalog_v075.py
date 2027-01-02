"""Rebuild a pre-target historical fact catalogue from frozen C27/C29 evidence.
No target result, target ranking or sale. Result source bytes and capture
receipts are rechecked; same-condition sample is recomputed from fixed 3462.
"""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
from collections import Counter
from lxml import html
import json,sys,re
from prior_evidence_v073 import visible_prior,canonical,classify_verified,clock
from jra_clock_reference_v070 import build_index,match,key,benchmark
from jra_rail_evidence_v070 import enrich_library,digest
from numbered_card_v074 import sha,load,raw,req,direct
import reconcile

def value_hash(s):return sha256(s.encode()).hexdigest()
def baseline(root,rid):
 day=rid[6:8];p=root/('raw'+day[-1])/'raw'/((rid.split('-')[2]+rid.split('-')[3] if day=='04' else rid)+'.html')
 f=root/('c2'+day[-1])/'normalized'/rid/'card.json'
 return p,p.with_suffix('.capture.json'),f

def verify_manifest(root):
 for nm in ('c24','c25','c27','c28','c29','c30','raw4','raw5'):
  p=root/nm;m=load(p/'manifest.json')
  req(all(sha(p/n if (p/n).exists() else p/'raw'/n)==h for n,h in m.items()),'manifest mismatch '+nm)

def source_cells(path,meta,day):
 d=html.fromstring(path.read_bytes().decode('cp932'));tb=d.xpath('//table[caption[contains(.,"出馬表")]]');req(len(tb)==1,'precard table')
 out={}
 for tr in tb[0].xpath('./tbody/tr'):
  a=direct(tr,'horse')[0].xpath('.//div[@class="name"]/a')
  req(len(a)==1,'horse identity link')
  oid='JRA:'+re.search(r'dud(?:00|10)(\d{10})/',a[0].get('href'))[1]
  req(oid not in out,'duplicated horse')
  out[oid]=[visible_prior(c,meta['url'],day) for c in direct(tr,'past') if c.xpath('.//div[@class="date"]')]
 return out

def match_visible(cells,prior):
 vals=[v for v in cells if (v['date'],v['venue'],v['race'])==(prior['date'],prior['venue'],prior['race'])]
 req(len(vals)==1,'old actual history cell ambiguous')
 return vals[0]

def exact_result(v,p,oid,name,m,res,rail_proof,b,at):
 rr,horse=res
 req(rr['race_id']==m['race_id']==v['official_result_key'],'result link conflicts with exact match')
 req(rr['source_sha']==m['source_sha'] and rr['source_url']==m['source_url'] and rr['capture_at']==m['capture_at'],'source pin mismatch')
 req(rr['condition']==m['condition'] and rr['starters']==m['starters'] and horse['time_tenths']==m['observed_time_tenths'],'historical comparison proof mismatch')
 req(horse['official_horse_id']==oid and horse['name']==name,'result horse name/ID conflict')
 req(rr['day']==p['date']<at.date().isoformat() and datetime.fromisoformat(rr['capture_at'])<=at,'result observation after cutoff')
 c=rr['condition']
 proof=dict(official_horse_id=oid,race_id=rr['race_id'],race_type='flat',day=rr['day'],venue=c['venue'],category=c['category'],surface=c['surface'],distance=c['distance'],going=c['going'],starters=rr['starters'],horse=dict(name=name,finish=horse['finish'],time=canonical(horse['time_tenths']),status=str(horse['finish'])),source_url=rr['source_url'],source_sha256=rr['source_sha'],observed_at=rr['capture_at'])
 req(classify_verified(v,p,oid,proof)=='FLAT_2026_CLOCK_REFERENCE_ELIGIBLE','exact proof mismatch')
 req(all(s['day']<rr['day'] for s in b['source_races']),'future benchmark')
 return proof

def source_map(root,asof):
 reconcile.ROOT=root;reconcile.AT=asof;reconcile.sources={}
 actual={}
 for s in load(root/'c28/source_map.json'):
  result=reconcile.get_source(s['source_url']);req(result is not None,'saved prior source missing')
  f,rows=result
  req(all(f[k]==s[k] for k in ('race_id','day','venue','category','course','race_type','surface','distance','going','starters','registered','source_sha256','source_url','observed_at')),'prior source mismatch')
  actual[s['race_id']]=(f,rows)
 return actual

def run(root,libp,out,at):
 root,libp,out=map(Path,(root,libp,out));verify_manifest(root)
 lib=load(libp);r27=load(root/'c27/coverage.json');r29=load(root/'c29/coverage.json')
 req(len(lib)==3462 and sha(libp)==r27['raw_library_sha']==r29['raw_library_sha'],'fixed result archive mismatch')
 req(all(datetime.fromisoformat(x['capture_at'])<=at for x in lib),'future result archive')
 rail=load(root/'c27/rail_records.json');req(all(datetime.fromisoformat(x['observed_at'])<=at for x in rail['records'].values()),'future rail evidence')
 enriched,proof= enrich_library(lib,list(rail['records'].values()))
 req(proof==rail['race_bindings'],'rail proof drift')
 by,idx=build_index(enriched);result_map={r['race_id']:r for r in enriched}
 hist=source_map(root,at);req(len(hist)==58,'historical official source count')
 audit=load(root/'c28/gap_audit.json');auditrows={(a['race_id'],a['horse_id'],a['index']):a for a in audit['rows']};req(len(auditrows)==142,'gap audit count')
 counts=Counter();outputs=[];out.mkdir(exist_ok=False)
 for fp in sorted((root/'c27/reports').glob('*.json')):
  old=load(fp);rid=old['race_id'];day=old['date'];p,mp,cp=baseline(root,rid);meta=load(mp);card=load(cp)
  sup=root/'c29/reports'/fp.name;sr=load(sup)
  req(sha(p)==meta['sha256'] and sha(cp)==old['card_sha']==sr['base_card_sha'] and sha(fp)==sr['base_report_sha'],'source pin mismatch')
  req(datetime.fromisoformat(meta['observed_at'])==datetime.fromisoformat(card['observed_at'])<=at<datetime.fromisoformat(card['post_time']),'precard observation temporal mismatch')
  cells=source_cells(p,meta,day);ch={h['official_horse_id']:h for h in card['horses']};sh={h['official_horse_id']:h for h in sr['horses']};req(set(cells)==set(ch)==set(sh),'baseline identity')
  rec=[];rc=Counter();benchmarks={}
  for h in old['horses']:
   oid=h['official_horse_id'];name=h['name'];req(ch[oid]['name']==sh[oid]['name']==name,'name match')
   req([x['card_observation'] for x in h['past_runs']]==ch[oid]['past_runs'],'past observations mismatch')
   sidx={s['index']:s for s in sh[oid]['supplements']};records=[]
   for i,r in enumerate(h['past_runs']):
    prior=r['card_observation'];v=match_visible(cells[oid],prior);req(v['date']<day,'prior after target')
    ss=sidx.get(i);classification=r['status'];pf=None;condition_sample=None
    cellsha=value_hash(v['raw_card_cell']);pr=dict(prior)
    # Every past observation retains the exact raw cell hash, date, race link and
    # clock. Future binding requires same physical source cell, not same index.
    if r['status']=='EXACT_HISTORICAL_MATCH' or (ss and ss['classification']=='FLAT_2026_CLOCK_REFERENCE_ELIGIBLE'):
     if ss:
      req(v['clock_representation']=='SECONDS_ONLY' and pr.get('time') is None and ss['normalized_clock']==v['normalized_clock'],'short clock mismatch')
      pr['time']=v['normalized_clock'];req(pr==ss['normalized_prior'],'normalized prior mismatch')
      m=ss['matched_result'];sample=ss['condition_sample'];b=sr['new_benchmarks'][sample['benchmark_id']];classification='VERIFIED_2026_SHORT_CLOCK'
     else:m=r['matched_result'];sample=r['condition_sample'];b=old['benchmarks'][sample['benchmark_id']];classification='VERIFIED_2026_EXACT'
     matched,reason=match(pr,oid,idx);req(matched and reason is None,'result exact match failed')
     rr,horse=matched
     # Some cards might show no official link despite a unique official archive
     # match. Keep the prior verified legacy result, but do not bind it to a
     # new numbered observation without the exact official result link.
     if v['official_result_key']!=rr['race_id']:
      rc['HOLD_MISSING_EXACT_RESULT_LINK']+=1;records.append(dict(index=i,date=v['date'],race=v['race'],cell_sha=cellsha,source_url=v['result_url'],classification='HOLD_MISSING_EXACT_RESULT_LINK',prior=prior));continue
     calc=benchmark(rr,by[key(rr['condition'])]);req(calc==b and digest(calc)==sample['benchmark_id'],'benchmark changed')
     req({k:calc[k] for k in ('status','races','distinct_days','finishers')}=={k:sample[k] for k in ('status','races','distinct_days','finishers')},'sample metadata')
     pf=exact_result(v,pr,oid,name,m,matched,proof,b,at)
     # Keep source timestamp and rail evidence as references, including the
     # latest observation of any comparison constituent (strictly earlier race).
     times=[pf['observed_at']]
     ev=[]
     for k in [rr['race_id']]+[s['race_id'] for s in b['source_races']]:
      rr0=result_map[k];times.append(rr0['capture_at'])
      if k in proof:
       e=proof[k]
       for eid in e['evidence_ids']:
        z=rail['records'][eid];times.append(z['observed_at']);ev.append(dict(race_id=k,rail=e['rail'],record_sha=eid,pdf_sha=z['source_sha256'],observed_at=z['observed_at']))
     condition_sample=dict(**sample,latest_observed_at=max(times,key=datetime.fromisoformat),rail_evidence=ev)
     benchmarks[sample['benchmark_id']]=b
     rc[sample['status']]+=1
    elif ss and ss['classification'] in ('OLDER_OFFICIAL_FACT_ONLY','OFFICIAL_JUMP_EXCLUDED','OFFICIAL_NONFINISH_EXCLUDED'):
     a=auditrows[(rid,oid,i)];q=a['verified_result'];req(q and q['race_id']==v['official_result_key'] and not a['differences'],'gap proof mismatch')
     f,rs=hist[q['race_id']];row=rs[oid];req(row['name']==name and dict(f,horse=row)==q,'historical official raw result mismatch')
     pf=dict(q,official_horse_id=oid);req(classify_verified(v,prior,oid,pf)==ss['classification'],'older/jump/nonfinish recheck mismatch')
     classification=ss['classification']
    elif ss:classification=ss['classification']
    rc[classification]+=1
    records.append(dict(index=i,date=v['date'],race=v['race'],cell_sha=cellsha,source_url=v['result_url'],raw_clock=v['raw_clock'],normalized_clock=v['normalized_clock'],classification=classification,prior=prior,proof=pf,condition_sample=condition_sample))
   rec.append(dict(official_horse_id=oid,name=name,prior_records=records))
  rc.update(races=1,horses=len(rec));counts.update(rc)
  doc=dict(schema='PRISM_VERIFIED_PRIOR_CATALOG_V075',classification='FACT_ONLY_NO_TARGET_FORECAST',race_id=rid,date=day,base_card_sha=sha(cp),base_raw_sha=sha(p),base_meta_sha=sha(mp),c27_report_sha=sha(fp),c29_report_sha=sha(sup),library_sha=sha(libp),catalogue_asof=at.isoformat(),horses=rec,benchmarks=benchmarks,counts=dict(rc),forecast=False,tickets=[],publication_authorized=False)
  d=out/(rid+'.json');d.write_bytes(raw(doc));outputs.append(dict(race_id=rid,sha=sha(d),counts=dict(rc)))
 info=dict(classification='FACT_ONLY_NO_TARGET_FORECAST',asof=at.isoformat(),counts=dict(counts),source_result_count=len(lib),older_source_count=len(hist),source_manifest_sha=sha(root/'c27/manifest.json'),c29_manifest_sha=sha(root/'c29/manifest.json'),coverage=outputs,forecast=False,tickets=[],publication_authorized=False)
 (out/'coverage.json').write_bytes(raw(info));print(dict(counts),flush=True)
 return info
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),datetime.fromisoformat(sys.argv[4]))
