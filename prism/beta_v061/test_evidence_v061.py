import json,unittest,copy,tempfile,os,zipfile
from pathlib import Path
from datetime import datetime,timezone
from evidence_v061 import sectional_evidence,workout_video,rider_features,local_rider_index,pair_rate
from incident_store import for_forecast,ingest_incidents
from shared_store import SharedStore
ROOT=Path(__file__).resolve().parent.parent
class TestEvidence(unittest.TestCase):
 def setUp(self):
    self.card=json.loads((ROOT/'v060_final_a/card.json').read_text())
    self.source=json.loads((ROOT/'evidence_1030/cinderella_sources.json').read_text())
    self.ctx=json.loads((ROOT/'v060_final_a/forecast.json').read_text())['annual_context']
 def test_full_field_source_and_nonfinisher(self):
    r=sectional_evidence(self.card,self.source,self.ctx)
    a=r['entries'][0]['complete_sectional_evidence'][0]
    self.assertEqual(a['observed_rivals'],13);self.assertEqual(a['nonfinish_excluded'],1);self.assertAlmostEqual(a['percentile'],9/12)
    self.assertEqual(r['entries'][5]['complete_sectional_evidence'][0]['observed_rivals'],14)
    self.assertEqual(r['entries'][12]['complete_sectional_evidence'][0]['observed_rivals'],9)
 def test_future_rejection(self):
    bad=copy.deepcopy(self.source);bad['sectionals'][0]['date']='2026-12-30'
    with self.assertRaises(ValueError):sectional_evidence(self.card,bad,self.ctx)
 def test_identity_mismatch(self):
    bad=copy.deepcopy(self.source);bad['sectionals'][0]['rows'][4][1]='別馬'
    with self.assertRaises(ValueError):sectional_evidence(self.card,bad,self.ctx)
 def test_workout_partial_not_synthetic(self):
    d=workout_video(self.card,self.source);self.assertEqual(sum(bool(x['workout']) for x in d['entries']),5)
    self.assertEqual(sum(bool(x['observed_motion']) for x in d['entries']),0)
    self.assertEqual(len(d['published_clock_comparisons']),3)
    self.assertEqual(d['video_analysis_status'],'NOT_VIEWED_LINK_ONLY')
 def test_workout_future(self):
    s=copy.deepcopy(self.source);s['workouts'][0]['date']='2026-12-30'
    with self.assertRaises(ValueError):workout_video(self.card,s)
 def test_rider_missing_and_official(self):
    d=rider_features(self.card,[],[])
    self.assertEqual(len(d['rows']),13);self.assertEqual(d['rows'][7]['official_pair']['wins'],4)
    self.assertIsNone(d['rows'][7]['condition_observations']['all']['top3_pct'])
    self.assertFalse(d['weighted_in_main'])
 def test_readonly_month_date(self):
    paths=list((ROOT/'annual_1030/sources').glob('*.zip'))
    if not paths:self.skipTest('cached monthly fixture absent')
    rows,sources=local_rider_index(paths,'2026-06-01')
    self.assertTrue(rows);self.assertTrue(all(x['day']<'20260601' for x in rows))
    self.assertTrue(all(x['finish']>0 for x in rows))
 def test_incident_scope(self):
    r=json.loads((ROOT/'evidence_1030/incident_20260919_nakayama11.json').read_text())
    with tempfile.TemporaryDirectory() as td:
       st=SharedStore(td);a=ingest_incidents(st,r);b=ingest_incidents(st,r);self.assertEqual(a.digest,b.digest)
    self.assertEqual(for_forecast(r,self.card['post_time'],r['observed_at'],'JRA:2020100761')[0]['role'],'AFFECTED')
    self.assertFalse(for_forecast(r,r['race_post_time'],'2026-09-19T15:00:00+09:00','JRA:2020100761'))
if __name__=='__main__':unittest.main()
