"""Bind candidate29 fact references to the new numbered observation by official
horse ID and exact past-cell content, never by horse number or history index.
No rank, formula, odds or forecast is generated. Missing/changed cells HOLD.
"""
import json,hashlib
from pathlib import Path
from lxml import html
from prior_evidence_v073 import visible_prior
from numbered_card_v074 import sha,load,req,raw,direct
from datetime import datetime
import re

def binding(old_html,old_meta,old_card,prior_report,new_side,new_card):
 old_html,old_meta,old_card,prior_report=map(Path,(old_html,old_meta,old_card,prior_report))
 o=load(old_card);m=load(old_meta);r=load(prior_report)
 req(sha(old_html)==m['sha256'] and sha(old_card)==r['base_card_sha'],'baseline proof SHA mismatch')
 req(o['race_id']==r['race_id']==new_card['race_id'] and o['stage']=='REGISTRATION_UNNUMBERED','race identity')
 req(datetime.fromisoformat(m['observed_at'])==datetime.fromisoformat(o['observed_at'])<=datetime.fromisoformat(new_card['observed_at']),'source ordering')
 date=new_card['post_time'][:10]
 d=html.fromstring(old_html.read_bytes().decode('cp932'));tables=d.xpath('//table[caption[contains(.,"出馬表")]]');req(len(tables)==1,'old table absent')
 prior={}
 for tr in tables[0].xpath('./tbody/tr'):
  a=direct(tr,'horse');req(len(a)==1,'horse cell')
  link=a[0].xpath('.//div[@class="name"]/a/@href');req(len(link)==1,'horse link')
  oid='JRA:'+re.search(r'dud(?:00|10)(\d{10})/',link[0])[1]
  req(oid not in prior,'duplicate old ID')
  prior[oid]=[visible_prior(c,m['url'],date) for c in direct(tr,'past') if c.xpath('.//div[@class="date"]')]
 old={h['official_horse_id']:h for h in o['horses']};reports={h['official_horse_id']:h for h in r['horses']}
 req(set(old)==set(prior)==set(reports),'baseline ID set mismatch')
 current={h['official_horse_id']:h for h in new_side};req(len(current)==len(new_side),'duplicate current ID')
 out=[];counts={}
 for oid,h in sorted(reports.items()):
  for s in h['supplements']:
   idx=s['index'];p=old[oid]['past_runs'][idx]
   a=[v for v in prior[oid] if (v['date'],v['venue'],v['race'])==(p['date'],p['venue'],p['race'])]
   req(len(a)==1,'baseline prior cell not unique');a=a[0]
   req(a['raw_clock']==s['raw_clock'] and a['result_url']==s['source_url'],'supplement source mismatch')
   new=current.get(oid)
   if not new or new['status']!='DECLARED':state='HOLD_ABSENT_OR_CANCELLED'
   elif new['name']!=h['name']:state='HOLD_ID_NAME_CONFLICT'
   else:
    matches=[v for v in new['prior_facts'] if all(v.get(k)==a[k] for k in ('date','venue','race','raw_clock','result_url','raw_card_cell'))]
    state='EXACT_PRIOR_REFERENCE_ONLY' if len(matches)==1 else 'HOLD_CHANGED_OR_MISSING_CELL'
   out.append(dict(official_horse_id=oid,name=h['name'],date=a['date'],result_url=a['result_url'],raw_clock=a['raw_clock'],status=state,reference_class=s['classification'],old_index=idx,reference_sha=sha(prior_report)))
   counts[state]=counts.get(state,0)+1
 return dict(race_id=o['race_id'],classification='FACT_REFERENCES_ONLY',old_html_sha=sha(old_html),old_card_sha=sha(old_card),report_sha=sha(prior_report),counts=counts,references=out,history_transferred=0,prediction_eligible=False,publication_authorized=False)
