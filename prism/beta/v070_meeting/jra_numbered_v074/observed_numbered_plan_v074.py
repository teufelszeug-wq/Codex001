"""For a meeting whose publication time is unknown, derive a new release plan
from the first genuinely observed numbered official card; no guessed time.
Future caller must obtain actual official raw bytes/metadata independently.
Never mutate the old plan. No network or prediction.
"""
from pathlib import Path
from numbered_card_v074 import parse,sha,load,dt,raw,req,normalize
import argparse,hashlib

def derive(old_plan,p,mp,asof,*,mode='LIVE_FACT'):
 old_plan,p,mp=map(Path,(old_plan,p,mp));old=load(old_plan);m=load(mp)
 req(old['numbered_release_not_before'] is None and old.get('release_basis')=='OBSERVED_UNNUMBERED_ONLY','only formerly unknown release')
 req(m.get('classification')!='SYNTHETIC_TEST' or mode=='SYNTHETIC_TEST','synthetic proof not live')
 t=dt(m['observed_at']);req(dt(old['unnumbered_release_not_before'])<t<=asof,'observation before unnumbered or future')
 new=dict(old,numbered_release_not_before=m['observed_at'],release_basis='OBSERVED_NUMBERED_CARD_ONLY',numbered_release_evidence=dict(raw_sha=sha(p),metadata_sha=sha(mp),previous_plan_sha=sha(old_plan),url=m['url'],observed_at=m['observed_at']),release_note='番号付き実カードを確認した時刻を保守的下限とする。公表開始時刻自体は未確認。')
 c,_=parse(p,m,new,asof,mode)
 normalize(c,new,asof,hashlib.sha256(raw(c)).hexdigest(),mode=mode)
 new['numbered_release_evidence']['race_id']=c['race_id'];return new

def main():
 a=argparse.ArgumentParser();a.add_argument('old_plan');a.add_argument('html');a.add_argument('metadata');a.add_argument('output');a.add_argument('--as-of',required=True);q=a.parse_args()
 new=derive(q.old_plan,q.html,q.metadata,dt(q.as_of));out=Path(q.output)
 req(out.resolve()!=Path(q.old_plan).resolve(),'old plan immutable');b=raw(new)
 if out.exists():req(out.read_bytes()==b,'plan version conflict')
 else:
  with out.open('xb') as f:f.write(b)
 print(new['numbered_release_evidence'])
if __name__=='__main__':main()
