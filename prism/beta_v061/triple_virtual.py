"""Three-race virtual ordered pairs, separate from ordinary ledger and no purchase."""
from pathlib import Path
import json
from datetime import datetime,timezone
from prism_beta.core import digest
from itertools import product
def build(specs):
 if len(specs)!=3:raise ValueError('three races')
 fs=[];cs=[]
 for p in specs:
  f=json.loads((p/'forecast.json').read_text());c=json.loads((p/'card.json').read_text())
  if f['common_card_hash']!=digest(c) or f['race_id']!=c['race_id']:raise ValueError('card mismatch')
  fs.append(f);cs.append(c)
 assert [c['race_id'] for c in cs]==[f'20270101-NAR-川崎-{n:02d}' for n in (10,11,12)]
 now=datetime.now(timezone.utc);assert now<datetime.fromisoformat(cs[0]['post_time'])
 roles=[('篠宮律','editor'),('りお','rio'),('堂前岳','ability'),('宮坂直矩','course'),('高梨慧','agari'),('佐伯恒一','condition'),('御影透','nvalue')]
 reports=[]
 for name,role in roles:
  legs=[];ids=[];reasons=[]
  for c,f in zip(cs,fs):
   r=f if role=='editor' else f['readers'][role];rid=r['run_id'];ids.append(rid)
   ranking=r['editor_rankings'] if role=='editor' else r['ranking'];n=c['expected_count']
   full=len(ranking)==n and all(x['score'] is not None for x in ranking)
   reason={'editor':'本紙集約・独立した編集長判断は未実装','rio':'近走の安定・相対着順','ability':'過去の格・相対着順','course':'同場・同距離三着内実績','agari':'同一レース相対末脚','condition':'前走間隔のみ・調教未取得','nvalue':'校正済み確率・同時点オッズ未取得'}[role]
   if full and 'HOLD' not in f['classification'] and role not in ('condition','nvalue','editor'):
    legs.append([[ranking[0]['number'],ranking[1]['number']]]);reasons.append(reason)
   elif role=='editor' and full and 'HOLD' not in f['classification']:
    # editor aggregated score is a valid operational source but not a falsely independent editorial decision
    legs.append([[ranking[0]['number'],ranking[1]['number']]]);reasons.append(reason)
   else:legs.append([]);reasons.append(reason+'・比較不足／見送り')
  combos=list(product(*legs));tid=[digest([name,ids,c]) for c in combos]
  reports.append(dict(person=name,role=role,source_run_ids=ids,submission_id=digest([name,ids,'triple']),legs=legs,reason_per_leg=reasons,combos=[dict(ticket_id=i,ordered_pairs=c,virtual_yen=100) for i,c in zip(tid,combos)],points=len(tid),virtual_yen=100*len(tid),status='VIRTUAL_SUBMITTED' if tid else 'HOLD_NO_BET'))
 return dict(schema='PRISM_TRIPLE_VIRTUAL_v064',date='2027-01-01',created_at=now.isoformat(),race_ids=[c['race_id'] for c in cs],race_forecast_hashes=[digest(f) for f in fs],source_status='公式出馬表確認・SPAT4当日発売告知未確認。原則最終3Rに基づく仮想試験',no_purchase=True,unit_yen=100,official_min_yen=50,settlement_namespace='triple_only',rules_url='https://www.nankankeiba.com/info/spat4loto/howmuch.html',submissions=reports,points=sum(x['points'] for x in reports),virtual_yen=sum(x['virtual_yen'] for x in reports))
if __name__=='__main__':
 p=Path('../jan1_issue');x=build([p/f'kawasaki_{n}' for n in (10,11,12)])
 with (p/'triple_virtual.json').open('x') as f:json.dump(x,f,ensure_ascii=False,indent=2)
 print([(r['person'],r['legs'],r['status']) for r in x['submissions']])
