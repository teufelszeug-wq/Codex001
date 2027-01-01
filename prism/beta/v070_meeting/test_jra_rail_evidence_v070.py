import unittest,copy
from jra_rail_evidence_v070 import *
from jra_clock_reference_v070 import benchmark
from test_jra_clock_reference_v070 import race,C
H='（2026年3京都）第11日\n5月30日（土曜日）\n晴\n馬場（芝Dコース）\n（ダート）\n良\n良'
def ev(day='2026-05-30',rail='D',meet=3,md=11):
 return dict(schema=SCHEMA,day=day,venue='京都',rail=rail,meeting=meet,meeting_day=md)
def rr(day='2026-05-30',rail='UNKNOWN',surface='turf',meet=3,md=11):
 r=race(1,day,condition=C|{'venue':'京都','surface':surface,'rail':rail})
 d=day.replace('-','');r['race_id']=f'{d}-JRA-KYOTO-01';r['source_url']=f'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde10082026{meet:02d}{md:02d}01{d}/AA'
 return r
class Tests(unittest.TestCase):
 def test_parse_exact(self):
  self.assertEqual({k:v for k,v in parse_daily_header(H).items() if k!='printed_header'},dict(day='2026-05-30',venue='京都',meeting=3,meeting_day=11,rail='D'))
 def test_missing_ambiguous(self):
  for s in [H.replace('芝Dコース','芝コース'),H+'\n馬場（芝Bコース）',H+'\n'+H,H.replace('5月30日','5月日')]:
   with self.subTest(s=s),self.assertRaises(ValueError):parse_daily_header(s)
 def test_a_b_c_d_distinct(self):
  for x in 'ABCD':self.assertEqual(parse_daily_header(H.replace('芝D','芝'+x))['rail'],x)
 def test_same_day_meeting_only_immutable(self):
  r=rr();original=copy.deepcopy(r);q,proof=enrich_library([r],[ev()])
  self.assertEqual(q[0]['condition']['rail'],'D');self.assertEqual(r,original);self.assertEqual(proof[r['race_id']]['status'],'VERIFIED_DAILY_PDF_RAIL')
 def test_unrelated_date_ignored(self):
  r=rr();q,p=enrich_library([r],[ev(day='2026-05-29')]);self.assertEqual(q,[r]);self.assertFalse(p)
 def test_dirt_never_assigned(self):
  r=rr(rail='NOT_APPLICABLE',surface='dirt');self.assertEqual(enrich_library([r],[ev()]),([r],{}))
 def test_duplicate_conflict_keeps_unknown(self):
  r=rr();q,p=enrich_library([r],[ev(),ev(rail='A')]);self.assertEqual(q[0]['condition']['rail'],'UNKNOWN');self.assertEqual(p[r['race_id']]['status'],'CONFLICTING_DAILY_PDFS');self.assertEqual(q[0]['classification'],'RAIL_EVIDENCE_CONFLICT_HOLD')
 def test_meeting_mismatch(self):
  r=rr();q,p=enrich_library([r],[ev(md=10)]);self.assertEqual(q[0]['condition']['rail'],'UNKNOWN');self.assertEqual(p[r['race_id']]['status'],'MEETING_MISMATCH')
 def test_result_rail_conflict(self):
  q,p=enrich_library([rr(rail='C')],[ev()]);self.assertEqual(q[0]['condition']['rail'],'UNKNOWN');self.assertEqual(p[q[0]['race_id']]['status'],'RESULT_PDF_RAIL_CONFLICT')
 def test_different_rail_not_mixed(self):
  p=rr();a=[rr('2026-05-01'),rr('2026-05-02'),rr('2026-05-03')];records=[ev(),ev('2026-05-01','A'),ev('2026-05-02','B'),ev('2026-05-03','C')]
  self.assertEqual(benchmark(p,a)['status'],'LIMITED_UNKNOWN_RAIL')
  q,_=enrich_library([p]+a,records);b=benchmark(q[0],q[1:]);self.assertEqual(b['status'],'HOLD_LOW_SAMPLE');self.assertEqual(b['races'],0)
 def test_same_rail_positive(self):
  p=rr();a=[rr('2026-05-01'),rr('2026-05-02'),rr('2026-05-03')];records=[ev(),ev('2026-05-01','D'),ev('2026-05-02','D'),ev('2026-05-03','D')]
  q,_=enrich_library([p]+a,records);self.assertEqual(benchmark(q[0],q[1:])['status'],'MATCHED_CONDITION_REFERENCE')
 def test_key_mismatch(self):
  r=rr();r['day']='2026-05-29'
  with self.assertRaises(ValueError):enrich_library([r],[ev()])
if __name__=='__main__':unittest.main()
