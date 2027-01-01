import copy,unittest
from datetime import datetime
from fractions import Fraction
from jra_clock_reference_v070 import *

C=dict(venue='東京',surface='dirt',distance=1600,route='左',rail='NOT_APPLICABLE',going='良',category='3歳以上',race_class='1勝クラス',grade='NO_GRADE_ICON',rule='(混合)[指定]',weight_rule='定量')
def race(n,d,median='1000',condition=None,count=10):
 c=copy.deepcopy(condition or C)
 return dict(race_id=f'R{n}',day=d,classification='FLAT_OFFICIAL_ARCHIVE',condition=c,source_sha='a'*64,source_url='https://www.jra.go.jp/test',capture_at='2027-01-01T00:00:00+09:00',starters=count,median_clock_tenths=median,runners=[dict(official_horse_id='JRA:'+str(i).zfill(10),name=f'H{i}',number=i,finish=i,time_tenths=1000+i) for i in range(1,count+1)])
P=race(20,'2026-05-20')
R=[race(1,'2026-05-01','990'),race(2,'2026-05-03','1010'),race(3,'2026-05-10','1000')]
class Tests(unittest.TestCase):
 def test_future_same_day_excluded(self):
  a=benchmark(P,R);b=benchmark(P,R+[race(4,P['day'],'450'),race(5,'2026-05-21','9000')])
  self.assertEqual(a,b);self.assertEqual(a['median_clock_tenths'],'1000')
 def test_all_class_route_rail_going_separate(self):
  for field,value in [('venue','中山'),('surface','turf'),('distance',1800),('route','右'),('rail','UNKNOWN'),('going','重'),('category','2歳'),('race_class','未勝利'),('grade','GI'),('rule','牝'),('weight_rule','ハンデ')]:
   with self.subTest(field=field):
    z=C|{field:value}
    self.assertEqual(benchmark(P,R+[race(4,'2026-05-12','450',z)]),benchmark(P,R))
 def test_three_races_three_distinct_days(self):
  self.assertEqual(benchmark(P,[race(1,'2026-05-01'),race(2,'2026-05-01'),race(3,'2026-05-03')])['status'],'HOLD_LOW_SAMPLE')
 def test_min_field_samples(self):
  a=[race(i,f'2026-05-0{i}',count=5) for i in range(1,4)]
  self.assertIsNone(benchmark(P,a)['median_clock_tenths'])
 def test_race_median_not_horse_weighted(self):
  q=[race(1,'2026-05-01','900',count=5),race(2,'2026-05-03','1000',count=18),race(3,'2026-05-10','1100',count=18)]
  self.assertEqual(benchmark(P,q)['median_clock_tenths'],'1000')
 def test_unknown_turf_is_limited(self):
  z=C|{'surface':'turf','rail':'UNKNOWN'}
  r=[race(i,f'2026-05-0{i}',condition=z) for i in range(1,4)]
  p=race(20,P['day'],condition=z)
  self.assertEqual(benchmark(p,r)['status'],'LIMITED_UNKNOWN_RAIL')
  self.assertEqual(benchmark(p,r+[race(4,'2026-05-05',condition=z|{'rail':'B'})])['races'],3)
 def test_duplicate_race_rejected(self):
  with self.assertRaises(ValueError):benchmark(P,R+[R[0]])
 def test_match_exact(self):
  _,idx=build_index([P]);oid=P['runners'][0]['official_horse_id']
  p=dict(date=P['day'],venue=C['venue'],surface=C['surface'],going=C['going'],distance=C['distance'],finish=1,field_size=10,time='1:40.1')
  self.assertEqual(match(p,oid,idx)[0][0]['race_id'],P['race_id'])
  for k,v in [('date','2026-05-21'),('venue','中山'),('time','1:40.2'),('going','重'),('finish',2),('field_size',11)]:
   self.assertEqual(match(p|{k:v},oid,idx)[1],'NO_UNIQUE_OFFICIAL_PRIOR_MATCH')
  self.assertEqual(match(p,None,idx)[1],'NO_PRIOR_CLOCK_OR_ID')
 def test_clock_parse(self):
  self.assertEqual(tenths('1:40.1'),1001)
  for x in ['1:60.1','-','',None,'1:40.12','0:11.0','中止']:
   self.assertIsNone(tenths(x))
 def test_duplicate_index_rejected(self):
  with self.assertRaises(ValueError):build_index([P,P])
 def test_rational_clock_conversion(self):
  self.assertEqual((Fraction('1000')-984)*Fraction(100,1600),1)
if __name__=='__main__':unittest.main()
