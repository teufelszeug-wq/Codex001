import unittest,copy
from lxml import html
from prior_evidence_v073 import clock,canonical,visible_prior,classify_verified,official_result_key
class PriorEvidenceTests(unittest.TestCase):
 def setUp(self):
  self.src='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106202701011120270104/73'
  self.url='/JRADB/accessS.html?CNAME=pw01sde1004202604011220261017/E9'
  self.cell=f'<td><div class="date">2026年10月17日</div><div class="rc">新潟</div><div class="race_line"><div class="name"><a href="{self.url}">1勝クラス</a></div><div class="r_class"></div></div><p class="time">56.6</p></td>'
  self.prior=dict(date='2026-10-17',venue='新潟',distance=1000,surface='turf',going='良',field_size=18,finish=8,race_type='flat')
  self.proof=dict(race_id='20261017-JRA-NIIGATA-12',source_url='https://www.jra.go.jp'+self.url,official_horse_id='JRA:1234567890',race_type='flat',category='3歳以上',day='2026-10-17',venue='新潟',distance=1000,surface='turf',going='良',starters=18,horse=dict(finish=8,time='0:56.6',status='8'))
 def visible(self,s=None):
  return visible_prior(html.fromstring(s or self.cell),self.src,'2027-01-04')
 def classify(self,proof=None,prior=None,v=None):
  return classify_verified(v or self.visible(),prior or self.prior,'JRA:1234567890',proof or self.proof)
 def test_seconds(self):
  self.assertEqual(clock('56.6'),566);self.assertEqual(clock('0:56.6'),566);self.assertEqual(canonical(566),'0:56.6')
  self.assertEqual(self.visible()['normalized_clock'],'0:56.6')
 def test_no_invalid_zero(self):
  for q in (None,'','--','中止','60.0','29.9','0:60.1','1.2','56','0.0'):self.assertIsNone(clock(q))
 def test_written_short_valid(self):
  v=self.visible();self.assertEqual(v['raw_clock'],'56.6');self.assertEqual(v['clock_representation'],'SECONDS_ONLY')
 def test_full_clock(self):
  q=self.visible(self.cell.replace('56.6','1:10.2'));self.assertEqual(q['clock_tenths'],702);self.assertEqual(q['clock_representation'],'MINUTES_SECONDS')
 def test_current_draw_independence(self):
  # Current number or frame columns never enter the prior cell function.
  self.assertEqual(self.visible(),visible_prior(html.fromstring(self.cell),self.src,'2027-01-05'))
  self.assertEqual(self.classify(),'FLAT_2026_CLOCK_REFERENCE_ELIGIBLE')
 def test_future(self):
  with self.assertRaises(ValueError):visible_prior(html.fromstring(self.cell),self.src,'2026-10-17')
 def test_link(self):
  self.assertEqual(official_result_key('https://www.jra.go.jp'+self.url),'20261017-JRA-NIIGATA-12')
  self.assertIsNone(official_result_key('https://invalid.example'+self.url))
  with self.assertRaises(ValueError):self.visible(self.cell.replace('20261017/E9','20261018/E9'))
 def test_missing_link(self):
  v=self.visible(self.cell.replace('href="'+self.url+'"',''));self.assertIsNone(v['official_result_key']);self.assertEqual(classify_verified(v,self.prior,'JRA:1234567890',None),'UNRESOLVED_NO_OFFICIAL_RESULT')
 def test_wrong_id(self):
  p=copy.deepcopy(self.proof);p['official_horse_id']='JRA:0000000000'
  with self.assertRaises(ValueError):self.classify(p)
 def test_clock_mismatch(self):
  p=copy.deepcopy(self.proof);p['horse']['time']='0:56.7'
  with self.assertRaises(ValueError):self.classify(p)
 def test_condition_mismatch(self):
  p=copy.deepcopy(self.proof);p['starters']=17
  with self.assertRaises(ValueError):self.classify(p)
 def test_jump_even_turf(self):
  p=copy.deepcopy(self.proof);p.update(category='障害3歳以上',race_type='jump')
  self.assertEqual(self.classify(p),'OFFICIAL_JUMP_EXCLUDED')
  p['race_type']='flat'
  with self.assertRaises(ValueError):self.classify(p)
 def test_nonfinish(self):
  p=copy.deepcopy(self.proof);p['horse'].update(finish=None,time='',status='中止')
  pr=dict(self.prior,finish=None,status='中止')
  v=self.visible(self.cell.replace('56.6',''))
  self.assertEqual(self.classify(p,pr,v),'OFFICIAL_NONFINISH_EXCLUDED')
 def test_older_not_benchmark(self):
  c=self.cell.replace('2026年','2025年').replace('20261017','20251017').replace('04202604','04202504')
  v=self.visible(c);p=copy.deepcopy(self.proof);p.update(day='2025-10-17',race_id=v['official_result_key'],source_url=v['result_url'])
  self.assertEqual(self.classify(p,dict(self.prior,date='2025-10-17'),v),'OLDER_OFFICIAL_FACT_ONLY')
if __name__=='__main__':unittest.main()
