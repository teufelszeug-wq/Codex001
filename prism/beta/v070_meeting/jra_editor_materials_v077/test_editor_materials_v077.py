import unittest,os,tempfile,copy,json,shutil
from pathlib import Path
from editor_materials_v077 import *
SRC=Path(os.environ['PRISM_SHARED_SOURCE']);OUT=Path(os.environ['PRISM_EDITOR_PACKETS'])
C=load(SRC/'coverage.json');R=next(r for r in C['receipts'] if r['race_id']=='20270104-JRA-KYOTO-08');D=SRC/R['race_id'];P=OUT/R['race_id']
class Gates(unittest.TestCase):
 def test_actual_batch(self):
  c=load(OUT/'coverage.json')
  self.assertEqual((c['races'],c['specialist_materials'],c['counts']['horses'],c['counts']['strict'],c['counts']['verified_total_clocks'],c['counts']['card_agari']),(48,144,722,30,1818,1818))
  for r in C['receipts']:verify_material_packet(SRC/r['race_id'],r,OUT/r['race_id'])
 def test_source_receipt_sha(self):
  r=copy.deepcopy(R);r['shared_sha']='0'*64
  with self.assertRaises(ValueError):verified_bundle(D,r)
 def test_view_receipt_sha(self):
  r=copy.deepcopy(R);r['views'][0]['sha']='0'*64
  with self.assertRaises(ValueError):verified_bundle(D,r)
 def test_fabricated_view_even_if_rehashed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'race';shutil.copytree(D,p);r=copy.deepcopy(R);v=load(p/'view_1.json');v['rows'][0]['name']='架空';(p/'view_1.json').write_bytes(raw(v));r['views'][0]['sha']=sha(p/'view_1.json')
   with self.assertRaisesRegex(ValueError,'projection'):verified_bundle(p,r)
 def test_synthetic_rejected(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'race';shutil.copytree(D,p);s=load(p/'shared.json');s['classification']='SYNTHETIC_BINDING_TEST_NOT_DRAW';(p/'shared.json').write_bytes(raw(s));r=copy.deepcopy(R);r.update(classification=s['classification'],shared_sha=sha(p/'shared.json'))
   with self.assertRaisesRegex(ValueError,'actual'):verified_bundle(p,r)
 def test_unnumbered_reject_draw(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'race';shutil.copytree(D,p);s=load(p/'shared.json');s['rows'][0]['number']=1;(p/'shared.json').write_bytes(raw(s));r=copy.deepcopy(R);r.update(shared_sha=sha(p/'shared.json'))
   with self.assertRaisesRegex(ValueError,'draw'):verified_bundle(p,r)
 def test_future_proof(self):
  s,vs=verified_bundle(D,R);f=next(z for h in s['rows'] for z in h['prior_facts'] if 'verified_result' in z);f['verified_result']['observed_at']='2027-01-05T00:00:00+09:00'
  with self.assertRaises(ValueError):source_index(s)
 def test_wrong_source_race_link(self):
  s,vs=verified_bundle(D,R);f=next(z for h in s['rows'] for z in h['prior_facts'] if 'verified_result' in z);f['verified_result']['source_url']='https://example.com'
  with self.assertRaises(ValueError):source_index(s)
 def test_duplicate_reference(self):
  s,vs=verified_bundle(D,R);h=next(h for h in s['rows'] if h['prior_facts']);h['prior_facts'].append(h['prior_facts'][0])
  with self.assertRaisesRegex(ValueError,'duplicate'):source_index(s)
 def test_missing_course_denominator(self):
  s,vs=verified_bundle(D,R);vs[1]['rows'][0]['course_visible_2026_counts'][3]+=1
  with self.assertRaisesRegex(ValueError,'denominator'):derive(s,vs,R)
 def test_fake_sectional(self):
  s,vs=verified_bundle(D,R);h=next(h for h in vs[2]['rows'] if h['clock_observations']);h['clock_observations'][0]['individual_sectional']='12.0'
  with self.assertRaisesRegex(ValueError,'sectional'):derive(s,vs,R)
 def test_cross_specialist_finish(self):
  s,vs=verified_bundle(D,R);m,idx=derive(s,vs,R);r=next(r for r in m[0]['rows'] if any('difference_tenths' in x for x in r['observations']));x=next(x for x in r['observations'] if 'difference_tenths' in x);x['finish']+=1
  with self.assertRaisesRegex(ValueError,'proof discrepancy'):editor(s,m,idx,R)
 def test_difference_arithmetic(self):
  s,vs=verified_bundle(D,R);ms,idx=derive(s,vs,R);r=next(r for r in ms[0]['rows'] if any('difference_tenths' in x for x in r['observations']));x=next(x for x in r['observations'] if 'difference_tenths' in x);x['difference_tenths']='999'
  with self.assertRaisesRegex(ValueError,'median/difference'):editor(s,ms,idx,R)
 def test_agari_provenance_changed(self):
  s,vs=verified_bundle(D,R);h=next(h for h in vs[2]['rows'] if h['clock_observations']);h['clock_observations'][0]['agari_provenance']='INDEPENDENT_RESULT'
  with self.assertRaisesRegex(ValueError,'agari proof mismatch'):derive(s,vs,R)
 def test_count_distribution(self):
  s,vs=verified_bundle(D,R);h=next(h for h in vs[1]['rows'] if sum(h['course_visible_2026_counts']));counts=h['course_visible_2026_counts'];i=next(i for i,n in enumerate(counts) if n);counts[i]-=1;counts[(i+1)%4]+=1
  with self.assertRaisesRegex(ValueError,'denominator'):derive(s,vs,R)
 def test_material_changed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'pack';shutil.copytree(P,p);m=load(p/'material_2.json');m['rows'][0]['name']='架空';(p/'material_2.json').write_bytes(raw(m))
   with self.assertRaisesRegex(ValueError,'material mismatch'):verify_material_packet(D,R,p)
 def test_index_changed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'pack';shutil.copytree(P,p);m=load(p/'source_index.json');m.pop(next(iter(m)));(p/'source_index.json').write_bytes(raw(m))
   with self.assertRaisesRegex(ValueError,'source index mismatch'):verify_material_packet(D,R,p)
 def test_gate_changed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'pack';shutil.copytree(P,p);m=load(p/'editor_gate.json');m['publication_authorized']=True;(p/'editor_gate.json').write_bytes(raw(m))
   with self.assertRaisesRegex(ValueError,'editor gate mismatch'):verify_material_packet(D,R,p)
 def test_jump_two_fact_only(self):
  js=[r for r in C['receipts'] if load(SRC/r['race_id']/'shared.json')['target']['race_type']=='jump']
  self.assertEqual(len(js),2)
  for r in js:
   x=verify_material_packet(SRC/r['race_id'],r,OUT/r['race_id'])
   self.assertEqual(x['strict_historical_examples'],[]);self.assertEqual(x['counts']['course_distance_matches'],0)
 def test_coverage_sha(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaisesRegex(ValueError,'coverage source SHA'):batch(SRC,Path(td)/'new',expected_coverage_sha='0'*64)
 def test_source_overlap(self):
  with self.assertRaisesRegex(ValueError,'overlap'):batch(SRC,SRC/'bad',expected_coverage_sha=sha(SRC/'coverage.json'))
if __name__=='__main__':unittest.main()
