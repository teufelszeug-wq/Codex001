import unittest,tempfile,copy,os
from pathlib import Path
from check_shared_48_v076 import paths
from shared_jra_evidence_v076 import *
from test_numbered_card_v074 import fixture
ROOT=Path(os.getenv('PRISM_CANDIDATE32_ROOT','/tmp/jra32'))
AT=dt('2027-01-02T20:35:00+09:00');NOW=dt('2027-01-03T10:35:00+09:00');RID='20270105-JRA-NAKAYAMA-12'
class TestShared(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.t=Path(self.tmp.name);self.p,self.m,self.c,self.cat,self.cov,self.plan=paths(ROOT,RID);self.z=unnumbered(self.p,self.m,self.c,self.cat,self.cov,AT)
 def tearDown(self):self.tmp.cleanup()
 def packet(self):
  p=self.t/'shared.json';h=put(p,self.z);return p,h
 def synth(self,changes=False):
  hp=self.t/'s.html';hp.write_bytes(fixture(self.p,changes=changes));mp=self.t/'m.json';put(mp,dict(load(self.m),classification='SYNTHETIC_TEST',sha256=sha(hp),observed_at='2027-01-03T10:31:00+09:00'));pp=self.t/'plan.json';pl=load(self.plan);pl.update(classification='SYNTHETIC_TEST',numbered_release_not_before='2027-01-03T10:00:00+09:00');put(pp,pl);return hp,mp,pp
 def test_three_views_one_hash(self):
  p,h=self.packet();v=[projection(p,h,n) for n in SPECIALISTS];self.assertEqual({x['shared_input_sha'] for x in v},{h});self.assertTrue(all(len(x['rows'])==len(self.z['rows']) for x in v));self.assertEqual(len({raw(x) for x in v}),3)
 def test_numberless(self):
  self.assertTrue(all('number' not in h and 'frame' not in h for h in self.z['rows']))
 def test_immutable(self):
  p,h=self.packet();put(p,self.z)
  q=copy.deepcopy(self.z);q['current_rail']='A'
  with self.assertRaises(ValueError):put(p,q)
 def test_tamper_input(self):
  p,h=self.packet();p.write_bytes(raw(dict(self.z,current_rail='A')))
  with self.assertRaises(ValueError):projection(p,h,SPECIALISTS[0])
 def test_bad_catalogue(self):
  cp=self.t/'catalog.json';put(cp,dict(load(self.cat),forecast=True))
  with self.assertRaises(ValueError):unnumbered(self.p,self.m,self.c,cp,self.cov,AT)
 def test_raw_mismatch(self):
  cp=self.t/'raw.html';cp.write_bytes(self.p.read_bytes()+b' ')
  with self.assertRaises(ValueError):unnumbered(cp,self.m,self.c,self.cat,self.cov,AT)
 def test_future_cutoff(self):
  with self.assertRaises(ValueError):unnumbered(self.p,self.m,self.c,self.cat,self.cov,dt('2027-01-02T18:00:00+09:00'))
 def test_postoff_cutoff(self):
  with self.assertRaises(ValueError):unnumbered(self.p,self.m,self.c,self.cat,self.cov,dt('2027-01-05T20:00:00+09:00'))
 def test_synthetic_live_reject(self):
  a,b,c=self.synth()
  with self.assertRaises(ValueError):numbered(a,b,c,self.c,self.cat,self.cov,NOW)
 def test_synthetic_equal_no_draw(self):
  a,b,c=self.synth();z=numbered(a,b,c,self.c,self.cat,self.cov,NOW,synthetic=True);self.assertEqual(z['rows'],self.z['rows']);self.assertTrue(all('number' not in h for h in z['rows']))
 def test_cancel_no_analysis(self):
  a,b,c=self.synth(True);z=numbered(a,b,c,self.c,self.cat,self.cov,NOW,synthetic=True);r=[h for h in z['rows'] if h['status']=='CANCELLED_NO_ANALYSIS'];self.assertEqual(len(r),1);self.assertEqual(r[0]['prior_facts'],[])
 def test_low_sample_no_difference(self):
  p,h=self.packet();v=projection(p,h,SPECIALISTS[0]);rr=[z for r in v['rows'] for z in r['historical_clock_references']]
  self.assertTrue(any(z['sample_status']=='MATCHED_CONDITION_REFERENCE' for z in rr))
  for r in rr:self.assertEqual('difference_tenths' in r,r['sample_status']=='MATCHED_CONDITION_REFERENCE')
 def test_agari_not_sectional(self):
  p,h=self.packet();v=projection(p,h,SPECIALISTS[2]);rr=[z for r in v['rows'] for z in r['clock_observations']];self.assertTrue(rr)
  self.assertTrue(all(z['individual_sectional']=='NOT_OBSERVED' for z in rr));self.assertTrue(all(z['agari_provenance']=='OBSERVED_CARD_CELL_NOT_INDEPENDENT_RESULT_VERIFIED' for z in rr if 'card_observed_agari_seconds' in z))
 def test_no_prediction(self):
  p,h=self.packet()
  for n in SPECIALISTS:
   v=projection(p,h,n);self.assertFalse(v['forecast']);self.assertEqual(v['tickets'],[]);self.assertFalse(v['publication_authorized'])
 def test_jump_target_fact_only(self):
  p,m,c,cat,cov,_=paths(ROOT,'20270104-JRA-NAKAYAMA-04');z=unnumbered(p,m,c,cat,cov,AT);sp=self.t/'jump.json';h=put(sp,z);v=projection(sp,h,SPECIALISTS[0]);self.assertEqual(v['target_scope'],'UNSUPPORTED_JUMP_TARGET_FACT_ONLY');self.assertFalse(any('difference_tenths' in x for r in v['rows'] for x in r['historical_clock_references']))
 def test_older_separate(self):
  p,h=self.packet();v=projection(p,h,SPECIALISTS[1])
  self.assertTrue(all('course_visible_OLDER_FACT_ONLY_counts' in h and 'course_visible_2026_counts' in h for h in v['rows']))
 def test_duplicate_id_reject(self):
  c=load(self.c);cat=load(self.cat);c['horses'].append(c['horses'][0]);cells=visible_cells(self.p,load(self.m),cat['date'])
  with self.assertRaises(ValueError):common(c,cat,cells,AT,'UNNUMBERED_FACTS',source={})
 def test_sample_future_reject(self):
  cat=load(self.cat);r=next(z for h in cat['horses'] for z in h['prior_records'] if z.get('condition_sample'));sm=copy.deepcopy(r['condition_sample']);sm['latest_observed_at']='2027-01-10T00:00:00+09:00'
  with self.assertRaises(ValueError):sample_check(r['proof'],sm,cat['benchmarks'][sm['benchmark_id']],AT)
if __name__=='__main__':unittest.main()
