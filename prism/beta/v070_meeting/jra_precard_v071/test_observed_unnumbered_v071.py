import copy,unittest,json,os
from pathlib import Path
from jra_precard_gate_v070 import *
from parse_official_jra_precard_v070 import parse_source
class ObservedGate(unittest.TestCase):
 def setUp(self):
  root=Path(os.environ.get('PRISM_JRA_RAW_ROOT','/tmp/jan5_raw'));self.p=read(root/'jan5_jra_programme_visible.json');self.r=root/'raw/20270105-JRA-NAKAYAMA-04.html'
  self.meta=read(self.r.with_suffix('.capture.json'));self.c,self.rec=parse_source(self.r,self.meta,self.p);self.now=dt(self.meta['observed_at'])
 def test_unknown_numbered_gate(self):
  self.assertEqual(plan_check(self.p,self.now)[1]['status'],'NUMBERED_RELEASE_UNCONFIRMED')
  self.assertFalse(plan_check(self.p,self.now)[1]['forecast_allowed'])
  c=copy.deepcopy(self.c);c['stage']=DRAW
  with self.assertRaisesRegex(ValueError,'numbered release unconfirmed'):normalize(c,self.p,self.now,'a'*64)
 def test_unproven_gate_fails(self):
  p=copy.deepcopy(self.p);p.pop('release_basis')
  with self.assertRaises(ValueError):plan_check(p,self.now)
  p=copy.deepcopy(self.p);p['unnumbered_release_not_before']='2027-01-02T00:00:00+09:00'
  with self.assertRaises(ValueError):plan_check(p,self.now)
 def test_prior_nonfinish(self):
  h=next(h for h in self.c['horses'] if h['name']=='ラプユフラット')
  z=next(z for z in h['past_runs'] if z.get('status')=='中止')
  self.assertIsNone(z['finish']);self.assertNotIn('time',z)
  self.assertEqual(z['date'],'2026-07-05')
 def test_full_field_no_guess(self):
  self.assertEqual(self.rec['heads'],13)
  self.assertTrue(all(h['number'] is None and h['frame'] is None for h in self.c['horses']))
  c,_=normalize(self.c,self.p,self.now,'a'*64)
  self.assertEqual(c['stage'],'REGISTRATION_UNNUMBERED')
  self.assertEqual(len(c['horses']),13)
