import copy,json,unittest,os,sqlite3
from pathlib import Path
from datetime import datetime
from hashlib import sha256
from daily_preissue import active_projection,execute,weight
from prism_beta.core import digest,validate
from generic_paper import preflight,read,mark_map
class TestPreissue(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.root=Path(os.environ['PRISM_PREISSUE_ROOT'])
  cls.summary=read(cls.root/'summary.json')
  cls.cfgpath=Path(__file__).with_name('mpaper_editorial_20261230.json')
 def test_all_cards_and_forecasts(self):
  self.assertEqual(self.summary['official_races'],59);self.assertEqual(self.summary['official_entries'],615);self.assertEqual(self.summary['active_entries'],612)
  self.assertEqual(self.summary['counts'],{'FORECAST_PREOFF':58,'HOLD_INSUFFICIENT_COMPARABLE_EVIDENCE':1})
  self.assertEqual(self.summary['raw_cache_status'],['CACHE_HIT','CACHE_HIT'])
  for e in self.summary['races']:
   p=self.root/'forecasts'/f"{e['venue']}_{e['race_no']:02}"; cp,rp,sp=(p/'card.json',p/'forecast.json',p/'snapshot.json')
   c,r,s=map(read,(cp,rp,sp));hs=preflight(c,r,s,cp,rp,read(self.cfgpath))
   self.assertEqual(len(hs),e['field']);self.assertEqual(len(r['readers']),7);self.assertEqual(r['tickets'],[])
   self.assertTrue(all(q['date']<'2026-12-30' for h in hs for q in h['past_runs']))
   self.assertTrue(all('odds' not in h and h['weight'] is not None for h in hs))
   self.assertEqual(len(r['readers']['ability']['rows']),len(hs))
   self.assertLess(datetime.fromisoformat(s['saved_at']),datetime.fromisoformat(c['post_time']))
 def test_scratched_projections(self):
  for v,rn,no in [('園田',2,7),('園田',6,7),('高知',11,1)]:
   p=self.root/'forecasts'/f'{v}_{rn:02}';c=read(p/'card.json');r=read(p/'forecast.json');a=active_projection(c)
   validate(a);self.assertIn(no,c['official_cancelled_numbers'])
   self.assertNotIn(no,[h['number'] for h in a['horses']]);self.assertNotIn(no,mark_map(r['editor_rankings']))
   self.assertEqual(digest(a),r['active_card_hash']);self.assertEqual(digest(c),r['common_card_hash'])
   for reader in r['readers'].values():self.assertNotIn(no,[x['number'] for x in reader['ranking']])
   q=copy.deepcopy(a);q.pop('official_cancelled_source')
   with self.assertRaises(ValueError):validate(q)
 def test_repeat_prediction_same_input(self):
  p=self.root/'forecasts'/'大井_10';c=read(p/'card.json');r=read(p/'forecast.json')
  q=execute(c,r['annual_context'])
  self.assertEqual(r['editor_rankings'],q['editor_rankings'])
  self.assertEqual(r['readers']['nvalue']['ranking'],q['readers']['nvalue']['ranking'])
  self.assertEqual(digest(c),q['common_card_hash'])
 def test_weight_symbols(self):
  for a,b in [('☆53',53),('◇52',52),('▲51',51),('54.5',54.5)]:self.assertEqual(weight(a),b)
 def test_real_hold_and_registry_fix(self):
  self.assertTrue(all(e['status']=='FORECAST_PREOFF' for e in self.summary['races'] if e['grade']=='重賞'))
  self.assertEqual(read(self.root/'forecasts'/'大井_01'/'forecast.json')['editor_rankings'],[])
  for k in ('大井_07','高知_11'):
   first=read(self.root/'forecasts_v1'/k/'forecast.json');current=read(self.root/'forecasts'/k/'forecast.json')
   self.assertEqual(first['editor_rankings'],[]);self.assertTrue(current['editor_rankings'])
if __name__=='__main__':unittest.main()
