import unittest
from unittest.mock import patch
from reconcile import raw_tenths,examine,race_key
import json
from pathlib import Path
class GapTests(unittest.TestCase):
 def setup(self):
  return dict(race_id='20270104-JRA-NAKAYAMA-01',horse_id='JRA:1234567890',name='検証馬',prior=dict(date='2026-10-17',venue='新潟',distance=1000,surface='turf',going='良',field_size=18,finish=8,race_type='flat'),raw_clock='56.6',result_url='https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1004202604011220261017/E9')
 def src(self,a):
  q=a['prior']
  return (dict(day=q['date'],venue=q['venue'],distance=q['distance'],surface=q['surface'],going=q['going'],starters=q['field_size'],race_type='flat'),{a['horse_id']:dict(name=a['name'],finish=8,status='8',time='0:56.6')})
 def test_subminute(self):
  self.assertEqual(raw_tenths('56.6'),566);self.assertEqual(raw_tenths('0:56.6'),566);self.assertEqual(raw_tenths('1:00.0'),600)
  for s in ('60.0','1.0','0.0','1:60.0','56',None,'中止'):self.assertIsNone(raw_tenths(s))
 def test_exact_clock(self):
  a=self.setup()
  with patch('reconcile.get_source',return_value=self.src(a)):
   r=examine(a);self.assertEqual(r['classification'],'OFFICIAL_SUBMINUTE_CLOCK_CONFIRMED');self.assertEqual(r['verified_clock_tenths'],566)
 def test_not_id(self):
  a=self.setup();r,rows=self.src(a)
  with patch('reconcile.get_source',return_value=(r,{})):self.assertEqual(examine(a)['classification'],'OFFICIAL_ID_NOT_IN_LINKED_RESULT')
 def test_wrong_time(self):
  a=self.setup();r,rows=self.src(a);rows[a['horse_id']]['time']='0:56.7'
  with patch('reconcile.get_source',return_value=(r,rows)):self.assertEqual(examine(a)['classification'],'OFFICIAL_LINK_PRESENT_BUT_FIELD_MISMATCH')
 def test_wrong_headcount(self):
  a=self.setup();r,rows=self.src(a);r['starters']=17
  with patch('reconcile.get_source',return_value=(r,rows)):self.assertEqual(examine(a)['classification'],'OFFICIAL_LINK_PRESENT_BUT_FIELD_MISMATCH')
 def test_jump_exclude(self):
  a=self.setup();r,rows=self.src(a);r['race_type']='jump'
  with patch('reconcile.get_source',return_value=(r,rows)):self.assertEqual(examine(a)['classification'],'OFFICIAL_JUMP_CONFIRMED_EXCLUDE_FLAT')
 def test_nonfinish_not_zero(self):
  a=self.setup();a['prior'].update(finish=None,status='中止');a['raw_clock']='';r,rows=self.src(a);rows[a['horse_id']].update(finish=None,status='中止',time='')
  with patch('reconcile.get_source',return_value=(r,rows)):
   x=examine(a);self.assertEqual(x['classification'],'OFFICIAL_NONFINISH_CONFIRMED_NO_CLOCK');self.assertIsNone(x['verified_clock_tenths'])
 def test_link_missing(self):
  a=self.setup();a['result_url']=None;self.assertEqual(examine(a)['classification'],'NAR_OR_NON_JRA_LINK_MISSING')
 def test_future(self):
  a=self.setup();a['prior']['date']='2027-01-04'
  with self.assertRaises(AssertionError):examine(a)
 def test_cname_encoded(self):
  a=self.setup();u=a['result_url'];self.assertEqual(race_key(u),race_key(u.replace('/E9','%2FE9').replace('sde10','sde01')))
  with self.assertRaises(AssertionError):race_key(u.replace('www.jra.go.jp','example.org'))
if __name__=='__main__':unittest.main()
