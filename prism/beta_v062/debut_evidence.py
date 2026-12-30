"""Ability tests are not races. Only compare homogeneous tests, never make a race result."""
import argparse,json,re
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone
from shared_store import SharedStore,time
from prism_beta.core import digest
from evidence_v061 import canonical

def build(card,src,now):
    if src['race_id']!=card['race_id'] or time(src['observed_at'])>time(now):raise ValueError('identity/time')
    day=card['post_time'][:10];by={h['number']:h for h in card['horses']};entries={n:[] for n in by};groups=defaultdict(list)
    for a in src['rows']:
        h=by.get(a['number'])
        if not h or h['name']!=a['name'] or h['age']!=a['age'] or not (canonical(a['trainer']).startswith(canonical(h['trainer'])) or (canonical(a['trainer']),canonical(h['trainer']))==('橋本忠明','橋本明')) or a['date']>=day:raise ValueError('trial identity or date')
        if a['kind'] not in ['ability','gate','start','voluntary'] or a['kind']=='voluntary' and a.get('passed') is not None:raise ValueError('trial type')
        if not 10<=a['seconds']<=180 or a['distance']<=0:raise ValueError('trial clock')
        e=dict(a,identity_scope='name, age, trainer match; official trial horse ID not published')
        entries[a['number']].append(e)
        # No voluntary/gate/start mixed with a qualifying ability test.
        if a['kind']=='ability' and a['passed'] is True and a.get('going'):
            groups[(a['venue'],a['date'],a['distance'],a['going'],a['kind'])].append((a['number'],a['seconds']))
    rows=[dict(number=n,name=h['name'],observed_tests=sorted(entries[n],key=lambda e:e['date'],reverse=True),has_race_history=bool(h['past_runs'])) for n,h in by.items()]
    comparable=[]
    for k,v in groups.items():
        if len({n for n,_ in v})>1:comparable.append(dict(venue=k[0],date=k[1],distance=k[2],going=k[3],kind=k[4],clocks=v))
    # Record facts regardless; the uncalibrated trial-to-race conversion is not a prediction.
    return dict(race_id=card['race_id'],classification='PREOFF_TRIAL_REFERENCE_ONLY' if time(now)<time(card['post_time']) else 'POSTOFF_RESEARCH_PRIOR_FACTS_ONLY',created_at=now,source_observed_at=src['observed_at'],card_hash=digest(card),source_hash=digest(src),entries=rows,comparable_groups=comparable,editor_rankings=[],status='HOLD_NO_COMPARABLE_CALIBRATED_RACE_MODEL',reason='試験種別・距離・馬場・実戦と異なる負荷の補正未検証。事実は保存するが、実走成績や新規本紙印に置換しない。')
def main():
    p=argparse.ArgumentParser();p.add_argument('--card',required=True);p.add_argument('--source',required=True);p.add_argument('--store',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    c=json.loads(Path(a.card).read_text());src=json.loads(Path(a.source).read_text());now=datetime.now(timezone.utc).isoformat()
    r=build(c,src,now);store=SharedStore(a.store);rev=digest(src)
    record,state=store.get_or_collect(c['race_id']+'/trial_reference',rev,lambda:(json.dumps(src,ensure_ascii=False,sort_keys=True).encode(),dict(source='official public ability test facts',observed_at=src['observed_at'],data_as_of=src['observed_at'])))
    r['cache']=state;r['record_sha']=record.digest
    with Path(a.out).open('x') as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(r['race_id'],r['classification'],len(r['entries']),sum(bool(x['observed_tests']) for x in r['entries']),r['status'])
if __name__=='__main__':main()
