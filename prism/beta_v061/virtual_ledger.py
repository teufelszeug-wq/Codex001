"""Virtual 100-yen ticket submissions; no purchase, no EV claims, stable IDs."""
import hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from itertools import combinations
from prism_beta.core import digest
ORDERED={'馬単','三連単'}; ARITY={'単勝':1,'複勝':1,'馬連':2,'馬単':2,'ワイド':2,'三連複':3,'三連単':3}
POLICIES={
 '本紙':('馬連',2,'本紙の総合順位一・二位を比較する試験'),
 'りお':('ワイド',2,'直近の安定を重視した独自順位の上位二頭'),
 '堂前岳':('単勝',1,'格と相対着順を評価した独自順位の首位'),
 '宮坂直矩':('複勝',1,'競馬場・距離適性で評価した独自順位の首位'),
 '高梨慧':('ワイド',2,'比較可能な末脚評価の上位二頭'),
}
def ledger(forecast,card,archive=False):
 if forecast['race_id']!=card['race_id'] or forecast['common_card_hash']!=digest(card):raise ValueError('forecast identity')
 now=datetime.now(timezone.utc);post=datetime.fromisoformat(card['post_time'])
 if not archive and (now>=post or datetime.fromisoformat(forecast['created_at'])>=post):raise ValueError('postoff')
 field={h['number']:h['name'] for h in card['horses']}
 rows=[];classification=forecast.get('classification','');no_bets='NO_BETS' in classification;allhold='HOLD' in classification or no_bets
 def add(name,rid,ranking,status):
  ticket=[];reason='資料不足・独立予想未提出'
  if allhold:reason='中央・地方の級別相互補正未校正' if no_bets else 'レース全体の比較材料不足'
  elif name=='御影透':reason='校正済み確率と同時点オッズ不足。期待値の断定を避ける'
  elif name in POLICIES and len(ranking)==len(field) and {r['number']:r['name'] for r in ranking}==field and all(r['score'] is not None for r in ranking):
   kind,n,reason=POLICIES[name];nums=[r['number'] for r in ranking[:n]]
   if len(nums)==n:
    if kind not in ORDERED:nums=sorted(nums)
    key=digest([forecast['race_id'],name,rid,kind,nums])
    ticket=[dict(ticket_id=key,bet_type=kind,combination=nums,point_count=1,yen=100)]
  sid=digest([forecast['race_id'],name,rid])
  rows.append(dict(submission_id=sid,person=name,source_run_id=rid,source_status=status,tickets=ticket,
   point_count=len(ticket),virtual_yen=100*len(ticket),reason=reason,status='VIRTUAL_SUBMITTED' if ticket else 'HOLD_NO_BET'))
 add('本紙',forecast['run_id'],forecast.get('editor_rankings',[]),'EDITOR')
 for role in ('rio','ability','course','agari','condition','nvalue'):
  r=forecast['readers'].get(role)
  if r:add(r['name'],r['run_id'],r.get('ranking',[]),r['status'])
 keys=[t['ticket_id'] for r in rows for t in r['tickets']]
 if len(set(keys))!=len(keys):raise ValueError('duplicate ticket_id')
 return dict(schema='PRISM_VIRTUAL_LEDGER_v064',race_id=forecast['race_id'],forecast_run_id=forecast['run_id'],
  forecast_hash=digest(forecast),card_hash=digest(card),created_at=now.isoformat(),
  classification='ARCHIVE_REPLAY_NOT_PREOFF_TICKETS' if archive else 'PREOFF_VIRTUAL_ONLY',
  post_time=card['post_time'],no_purchase=True,unit_yen=100,upper_limit_yen=None,
  points=len(keys),virtual_yen=100*len(keys),submissions=rows)
def reference_lines(ledger,person=None):
 """One source for horse-card edge and columnist text; no duplicate settlement."""
 return [dict(submission_id=s['submission_id'],person=s['person'],
   text=s['person']+'／'+('・'.join(t['bet_type']+' '+ '―'.join(str(n) for n in t['combination']) for t in s['tickets'])+'／'+str(s['virtual_yen'])+'円（仮想）' if s['tickets'] else '見送り'),reason=s['reason']) for s in ledger['submissions'] if not person or s['person']==person]
def save(ledger,path):
 with Path(path).open('x',encoding='utf8') as f:json.dump(ledger,f,ensure_ascii=False,indent=2)
