from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import sys,os
from test_numbered_card_v074 import fixture
from build_verified_catalog_v075 import baseline,sha,load,raw
from bind_verified_priors_v075 import run,dt
def check(root,catdir):
 counts=Counter();reports=[]
 for day in ('04','05'):
  for v in ('KYOTO','NAKAYAMA'):
   for no in range(1,13):
    rid=f'202701{day}-JRA-{v}-{no:02}';p,mp,oldp=baseline(root,rid);planp=root/('c2'+day[-1])/f'jan{day[-1]}_jra_programme_visible.json'
    m,pl=load(mp),load(planp);pl['classification']='SYNTHETIC_TEST';pl['numbered_release_not_before']='2027-01-03T10:00:00+09:00'
    with TemporaryDirectory() as tmp:
     tmp=Path(tmp);sp=tmp/'synthetic.html';sp.write_bytes(fixture(p,changes=False))
     sm=dict(m,classification='SYNTHETIC_TEST',sha256=sha(sp),observed_at='2027-01-03T10:31:00+09:00')
     a=tmp/'meta.json';a.write_bytes(raw(sm));b=tmp/'plan.json';b.write_bytes(raw(pl))
     z=run(sp,a,b,oldp,catdir/(rid+'.json'),catdir/'coverage.json',tmp/'bound.json',dt('2027-01-03T10:35:00+09:00'),'SYNTHETIC_TEST')
     assert z['classification']=='SYNTHETIC_FACT_BINDING_TEST_NOT_DRAW' and all('number' not in h for h in z['rows'])
     counts.update(z['counts']);reports.append(dict(race_id=rid,catalog_sha=z['catalog_sha'],counts=z['counts'],classification=z['classification'],history_transferred=0))
 assert counts['visible_horses']==722 and counts['VERIFIED_2026_EXACT']==1789 and counts['VERIFIED_2026_SHORT_CLOCK']==29 and counts['OLDER_OFFICIAL_FACT_ONLY']==27 and counts['OFFICIAL_JUMP_EXCLUDED']==10 and counts['OFFICIAL_NONFINISH_EXCLUDED']==2
 assert counts['MATCHED_CONDITION_REFERENCE']==31 and counts['LIMITED_UNKNOWN_RAIL']==8 and counts['HOLD_LOW_SAMPLE']==1779
 return dict(classification='SYNTHETIC_TEST_ONLY_NO_REAL_DRAW',races=len(reports),counts=dict(counts),reports=reports,real_numbered_races=0,forecast=False,tickets=[],publication_authorized=False)
if __name__=='__main__':
 r=check(Path(sys.argv[1]),Path(sys.argv[2]));Path(sys.argv[3]).write_bytes(raw(r));print(r['counts'])
