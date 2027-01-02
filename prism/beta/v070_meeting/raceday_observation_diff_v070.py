"""Compare separately pinned official pre-off observations, market facts only."""
from pathlib import Path
from datetime import datetime,timezone
from math import isfinite
from nar_result_adapter_v070 import stamp,require,sha,key
from raceday_facts_v070 import load_odds
from race_day_delta_v070 import read,put
def diff(prior,current,odds,odds_capture,output,*,now=None):
 now=now or datetime.now(timezone.utc);p=read(prior);c=read(current);o,ol=load_odds(odds,odds_capture);ot,ou,oh=ol
 require(p['classification']==c['classification']=='PREOFF_PER_RACE_FACT_ONLY_NO_MODEL_OR_TICKETS','wrong receipt')
 require(p['date']==c['date'] and p['spec_sha256']==c['spec_sha256'] and p['original_points']==c['original_points'],'release changed')
 require(stamp(p['observed_at'])<stamp(c['observed_at'])<=stamp(ot)<=now,'snapshot chronology')
 idx={x['race_id']:x for x in p['races']}; active={x['race_id']:x for x in c['races']}
 allsingle={}
 for x in o:
  if x['賭式']!='単勝':continue
  venue,day,rn=key(x);rid=f'{day}-NAR-{venue}-{int(rn):02d}';n=int(x['番号1'])
  require((rid,n) not in allsingle,'duplicate odds key');allsingle[rid,n]=x
 delta=[];scanned=[];skipped=[]
 for rid,r in active.items():
  require(rid in idx,'prior missing');old=idx[rid]
  if min(stamp(r['post_time']),stamp(old['post_time']))<=max(stamp(c['visible_at']),stamp(ot)):
   skipped.append(rid);continue
  require(r['prior_ledger_sha256']==old['prior_ledger_sha256'] and r['prior_card_sha256']==old['prior_card_sha256'],'original modified')
  oldc={(x['number'],x['kind']):x for x in old['changes']};changed=[x for x in r['changes'] if oldc.get((x['number'],x['kind']))!=x]
  older={x['number']:x for x in old['entries']};en=[]
  for h in r['entries']:
   oo=allsingle.get((rid,h['number']));val=float(oo['オッズ']) if oo and oo['オッズ'] else None
   require(val is None or (isfinite(val) and val>=0),'invalid odds')
   ow=older.get(h['number'],{});w=h['bodyweight_kg']
   en.append(dict(h,weight_updated=w is not None and (w!=ow.get('bodyweight_kg') or h['bodyweight_change_kg']!=ow.get('bodyweight_change_kg')),single_odds=val if val and val>0 else None,single_odds_raw=oo['オッズ'] if oo else None))
  facts_changed={f:[old[f],r[f]] for f in ['weather','going','post_time','active'] if old[f]!=r[f]}
  z=dict(r,entries=en,new_changes=changed,changed_fields=facts_changed)
  scanned.append(z)
  if changed or facts_changed or any(x['weight_updated'] for x in en):delta.append(z)
 res=dict(classification='PREOFF_CHANGED_FACTS_NO_NEW_MODEL_OR_TICKETS',date=c['date'],race_capture_at=c['observed_at'],visible_at=c['visible_at'],odds_capture_at=ot,odds_source_url=ou,odds_source_sha256=oh,prior_observation_sha=sha(Path(prior).read_bytes()),observation_sha=sha(Path(current).read_bytes()),original_points=c['original_points'],new_registered_points=0,prior_changes_not_reissued=True,preoff_races=len(scanned),excluded_races=skipped+[x['race_id'] for x in c['skipped']],odds_rows=len(o),positive_single=sum(h['single_odds'] is not None for r in scanned for h in r['entries']),weights_published=sum(h['bodyweight_kg'] is not None for r in scanned for h in r['entries']),weights_new=sum(h['weight_updated'] for r in scanned for h in r['entries']),changed_race_count=len(delta),changed_races=delta,all_preoff_facts=scanned)
 put(output,res);return res
