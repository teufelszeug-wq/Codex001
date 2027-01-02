import unittest,tempfile,copy,os
from pathlib import Path
from hashlib import sha256
from test_numbered_card_v074 import fixture
from build_verified_catalog_v075 import baseline
from bind_verified_priors_v075 import bind,run,dt,raw,sha,load
from numbered_card_v074 import parse,normalize
ROOT=Path(os.environ.get('PRISM_CANDIDATE30_ROOT','/tmp/jra31'))
CAT=Path(os.environ.get('PRISM_CANDIDATE31_CATALOG','/tmp/jra31/catalog'))
NOW=dt('2027-01-03T10:35:00+09:00')
RID='20270104-JRA-NAKAYAMA-11'
class PriorBind(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.r=Path(self.temp.name);self.p,self.mp,self.old=baseline(ROOT,RID)
  self.cat=load(CAT/(RID+'.json'));self.plan=load(ROOT/'c24'/'jan4_jra_programme_visible.json');self.plan['classification']='SYNTHETIC_TEST'
  sp=self.r/'fixture.html';sp.write_bytes(fixture(self.p,changes=False));self.meta=dict(load(self.mp),classification='SYNTHETIC_TEST',observed_at='2027-01-03T10:31:00+09:00',sha256=sha(sp))
  cap,self.side=parse(sp,self.meta,self.plan,NOW,'SYNTHETIC_TEST');self.card,_=normalize(cap,self.plan,NOW,sha256(raw(cap)).hexdigest(),mode='SYNTHETIC_TEST');self.card['stage']='NUMBERED_SYNTHETIC_TEST'
  self.sp=sp;self.a=self.r/'meta.json';self.a.write_bytes(raw(self.meta));self.b=self.r/'plan.json';self.b.write_bytes(raw(self.plan))
 def tearDown(self):self.temp.cleanup()
 def binding(self,c=None,s=None,cat=None,at=NOW,classification='SYNTHETIC_TEST'):
  return bind(c or self.card,s or self.side,cat or self.cat,at,classification=classification)
 def first(self):
  for h in self.cat['horses']:
   for p in h['prior_records']:
    if p['classification']=='VERIFIED_2026_EXACT':return h,p
  self.fail('no exact proof')
 def test_exact(self):
  q=self.binding();self.assertEqual(q['counts']['VERIFIED_2026_EXACT'],self.cat['counts']['VERIFIED_2026_EXACT']);self.assertFalse(q['publication_authorized']);self.assertFalse(q['forecast']);self.assertEqual(q['history_transferred'],0)
 def test_no_print_synthetic_numbers(self):
  q=self.binding();self.assertTrue(all('number' not in h for h in q['rows']));self.assertEqual(q['classification'],'SYNTHETIC_FACT_BINDING_TEST_NOT_DRAW')
 def test_changed_cell_hold(self):
  h,p=self.first();s=copy.deepcopy(self.side);x=next(z for z in s if z['official_horse_id']==h['official_horse_id'])
  v=next(z for z in x['prior_facts'] if z.get('date')==p['date']);v['raw_card_cell']+=' changed'
  q=self.binding(s=s);self.assertEqual(q['counts']['VERIFIED_2026_EXACT'],self.cat['counts']['VERIFIED_2026_EXACT']-1);self.assertGreater(q['counts']['HOLD_CHANGED_OR_MISSING_EXACT_PRIOR_CELL'],0)
 def test_same_cell_forged_current_finish_reject(self):
  h,p=self.first();s=copy.deepcopy(self.side);x=next(z for z in s if z['official_horse_id']==h['official_horse_id']);v=next(z for z in x['prior_facts'] if z.get('date')==p['date']);v['observed_prior']['finish']=99
  with self.assertRaises(ValueError):self.binding(s=s)
 def test_wrong_id_reject(self):
  d=copy.deepcopy(self.cat);h,p=next((h,p) for h in d['horses'] for p in h['prior_records'] if p['classification']=='VERIFIED_2026_EXACT');p['proof']['official_horse_id']='JRA:0000000000'
  with self.assertRaises(ValueError):self.binding(cat=d)
 def test_wrong_clock_reject(self):
  d=copy.deepcopy(self.cat);h,p=next((h,p) for h in d['horses'] for p in h['prior_records'] if p['classification']=='VERIFIED_2026_EXACT');p['proof']['horse']['time']='0:33.3'
  with self.assertRaises(ValueError):self.binding(cat=d)
 def test_result_capture_future_reject(self):
  d=copy.deepcopy(self.cat);h,p=next((h,p) for h in d['horses'] for p in h['prior_records'] if p['classification']=='VERIFIED_2026_EXACT');p['proof']['observed_at']='2027-01-05T12:00:00+09:00'
  with self.assertRaises(ValueError):self.binding(cat=d)
 def test_future_benchmark_observation_reject(self):
  d=copy.deepcopy(self.cat);h,p=next((h,p) for h in d['horses'] for p in h['prior_records'] if p['classification']=='VERIFIED_2026_EXACT');p['condition_sample']['latest_observed_at']='2027-01-05T12:00:00+09:00'
  with self.assertRaises(ValueError):self.binding(cat=d)
 def test_duplicate_observation_reject(self):
  h,p=self.first();s=copy.deepcopy(self.side);x=next(z for z in s if z['official_horse_id']==h['official_horse_id']);x['prior_facts'].append(copy.deepcopy(next(z for z in x['prior_facts'] if z.get('date')==p['date'])))
  with self.assertRaises(ValueError):self.binding(s=s)
 def test_tampered_benchmark_reject(self):
  d=copy.deepcopy(self.cat);h,p=next((h,p) for h in d['horses'] for p in h['prior_records'] if p['classification']=='VERIFIED_2026_EXACT');d['benchmarks'][p['condition_sample']['benchmark_id']]['finishers']=999
  with self.assertRaises(ValueError):self.binding(cat=d)
 def test_synthetic_live_reject(self):
  with self.assertRaises(ValueError):self.binding(classification='LIVE_FACT')
 def test_postoff_live_reject(self):
  c=copy.deepcopy(self.card);c['stage']='NUMBERED_CONFIRMED';c['official_source_kind']='OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION'
  with self.assertRaisesRegex(ValueError,'postoff'):self.binding(c=c,classification='LIVE_FACT',at=dt('2027-01-04T17:00:00+09:00'))
 def test_cancelled_no_binding(self):
  sp=self.r/'cancel_test.html';sp.write_bytes(fixture(self.p,changes=True));m=dict(self.meta,sha256=sha(sp));cap,s=parse(sp,m,self.plan,NOW,'SYNTHETIC_TEST');c,_=normalize(cap,self.plan,NOW,sha256(raw(cap)).hexdigest(),mode='SYNTHETIC_TEST');c['stage']='NUMBERED_SYNTHETIC_TEST'
  q=self.binding(c=c,s=s);self.assertEqual(q['counts']['cancelled_horses'],1);cancelled=[x for x in q['rows'] if x['status']=='CANCELLED_NO_PRIOR_ATTACHMENT'];self.assertEqual(len(cancelled),1);self.assertEqual(cancelled[0]['prior_facts'],[])
 def test_older_not_benchmark(self):
  q=self.binding()
  for h in q['rows']:
   for r in h['prior_facts']:
    if r['status']=='OLDER_OFFICIAL_FACT_ONLY':self.assertNotIn('condition_sample',r);self.assertEqual(r['verified_fact']['day'][:4],'2025')
 def test_id_conflict_hold(self):
  h,p=self.first();c=copy.deepcopy(self.card);s=copy.deepcopy(self.side)
  a=next(z for z in c['horses'] if z['official_horse_id']==h['official_horse_id']);b=next(z for z in s if z['official_horse_id']==h['official_horse_id']);a['official_horse_id']=b['official_horse_id']='JRA:0000000000'
  q=self.binding(c=c,s=s);self.assertGreater(q['counts']['HOLD_NEW_OR_NAME_CONFLICT'],0)
 def test_entry_immutable_and_manifest(self):
  f=self.r/'out.json';a=run(self.sp,self.a,self.b,self.old,CAT/(RID+'.json'),CAT/'coverage.json',f,NOW,'SYNTHETIC_TEST')
  self.assertEqual(a,run(self.sp,self.a,self.b,self.old,CAT/(RID+'.json'),CAT/'coverage.json',f,NOW,'SYNTHETIC_TEST'))
  q=self.r/'bad_catalog.json';q.write_bytes(raw(dict(self.cat,forecast=True)))
  with self.assertRaises(ValueError):run(self.sp,self.a,self.b,self.old,q,CAT/'coverage.json',f,NOW,'SYNTHETIC_TEST')
if __name__=='__main__':unittest.main()
