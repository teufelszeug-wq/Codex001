import unittest,json,copy
from pathlib import Path
from debut_evidence import build
ROOT=Path(__file__).resolve().parent.parent
class TestDebut(unittest.TestCase):
 def setUp(self):
    self.card=json.loads((ROOT/'flat_20261230/forecasts/園田_02/card.json').read_text())
    self.src=json.loads((ROOT/'evidence_1030/sonoda_debut.json').read_text())
 def test_all_facts_no_ranking(self):
    d=build(self.card,self.src,self.src['observed_at'])
    self.assertEqual(sum(bool(x['observed_tests']) for x in d['entries']),5)
    self.assertEqual(d['comparable_groups'],[])
    self.assertEqual(d['editor_rankings'],[])
 def test_future_trial_rejected(self):
    s=copy.deepcopy(self.src);s['rows'][0]['date']='2026-12-30'
    with self.assertRaises(ValueError):build(self.card,s,self.src['observed_at'])
 def test_after_off_label(self):
    d=build(self.card,self.src,'2026-12-30T11:11:00+09:00')
    self.assertEqual(d['classification'],'POSTOFF_RESEARCH_PRIOR_FACTS_ONLY')
if __name__=='__main__':unittest.main()
