from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from shared_jra_evidence_v076 import *
from test_numbered_card_v074 import fixture

def paths(root,rid):
 day=rid[6:8];p=root/('raw'+day[-1])/'raw'/((rid.split('-')[2]+rid.split('-')[3] if day=='04' else rid)+'.html')
 return p,p.with_suffix('.capture.json'),root/('c2'+day[-1])/'normalized'/rid/'card.json',root/'c31/catalog'/(rid+'.json'),root/'c31/catalog/coverage.json',root/('c2'+day[-1])/f'jan{day[-1]}_jra_programme_visible.json'
def check(root,out):
 out.mkdir(exist_ok=False);at=dt('2027-01-02T20:35:00+09:00');counts=Counter();syn=Counter();views=Counter();receipts=[]
 for catp in sorted((root/'c31/catalog').glob('202*.json')):
  rid=catp.stem;p,m,c,cat,cov,pl=paths(root,rid);z=unnumbered(p,m,c,cat,cov,at);counts.update(z['counts'])
  rec=write_bundle(z,out/rid);receipts.append(rec)
  for v in rec['views']:views.update(v['counts'])
  with TemporaryDirectory() as td:
   t=Path(td);hp=t/'s.html';hp.write_bytes(fixture(p,changes=False));meta=dict(load(m),classification='SYNTHETIC_TEST',sha256=sha(hp),observed_at='2027-01-03T10:31:00+09:00');mp=t/'m.json';put(mp,meta)
   plan=load(pl);plan.update(classification='SYNTHETIC_TEST',numbered_release_not_before='2027-01-03T10:00:00+09:00');pp=t/'p.json';put(pp,plan)
   y=numbered(hp,mp,pp,c,cat,cov,dt('2027-01-03T10:35:00+09:00'),synthetic=True);syn.update(y['counts'])
   assert y['classification']=='SYNTHETIC_BINDING_TEST_NOT_DRAW' and all('number' not in h for h in y['rows'])
   assert z['rows']==y['rows'] and z['benchmarks']==y['benchmarks']
   assert write_bundle(y,t/'bundle')['classification']=='SYNTHETIC_BINDING_TEST_NOT_DRAW'
 for q in (counts,syn):
  assert q['visible_horses']==722 and q['VERIFIED_2026_EXACT']==1789 and q['VERIFIED_2026_SHORT_CLOCK']==29 and q['OLDER_OFFICIAL_FACT_ONLY']==27 and q['OFFICIAL_JUMP_EXCLUDED']==10 and q['OFFICIAL_NONFINISH_EXCLUDED']==2
  assert q['MATCHED_CONDITION_REFERENCE']==31 and q['LIMITED_UNKNOWN_RAIL']==8 and q['HOLD_LOW_SAMPLE']==1779
 assert counts==syn and views['strict_clock_references']==30
 assert counts['NO_VISIBLE_PRIOR']==96 and counts['HOLD_UNPARSED_OR_UNBOUND_VISIBLE_HISTORY']==16
 result=dict(classification='ACTUAL_UNNUMBERED_FACTS_PLUS_EXPLICIT_SYNTHETIC_TEST',actual_unnumbered=48,real_numbered=0,synthetic_races=48,counts=dict(counts),view_counts=dict(views),receipts=receipts,forecast=False,tickets=[],publication_authorized=False)
 put(out/'coverage.json',result);print(result['counts'],result['view_counts']);return result
if __name__=='__main__':
 import sys
 check(Path(sys.argv[1]),Path(sys.argv[2]))
