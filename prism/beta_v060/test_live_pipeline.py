"""Integration test with the saved official card, optional annual snapshot."""
import os,json,unittest,tempfile
from pathlib import Path
from live_pipeline import pull,local_reports,card_parse
from shared_store import SharedStore
class TestLivePipeline(unittest.TestCase):
 def test_cache_and_full_field(self):
    p=Path(os.environ['PRISM_NAR_FIXTURE']).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        s=SharedStore(tmp);url='https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=20&k_raceDate=2026/12/30&k_raceNo=10'
        a,first=pull(s,'20261230-NAR-OI-10','test',url,'2026-12-30','大井',10,p)
        b,second=pull(s,'20261230-NAR-OI-10','test',url,'2026-12-30','大井',10,None)
        self.assertEqual(a.digest,b.digest)
        self.assertEqual(second['network_requests'],0)
        self.assertEqual(second['raw'],'CACHE_HIT');self.assertEqual(second['normalized'],'CACHE_HIT')
        card=json.loads(a.payload);self.assertEqual(card['expected_count'],13)
        self.assertEqual(sum(len(h['past_runs']) for h in card['horses']),65)
        self.assertTrue(all('odds' not in h for h in card['horses']))
        r=local_reports(card);q=local_reports(card)
        self.assertEqual(len(r['readers']),7)
        for key in ['ability','course','rio','nvalue']:
            self.assertEqual(len(r['readers'][key]['ranking']),13)
        for key in r['readers']:
            self.assertEqual([x['score'] for x in r['readers'][key]['rows']],[x['score'] for x in q['readers'][key]['rows']])
        self.assertEqual(r['editor_rankings'],q['editor_rankings'])
        self.assertEqual(len(r['jockey_pair_evidence']),13)
 def test_wrong_day_rejected(self):
    p=Path(os.environ['PRISM_NAR_FIXTURE'])
    with self.assertRaises(ValueError):card_parse(p.read_bytes(),'https://www.keiba.go.jp/','2026-12-29T00:00:00+00:00','2026-12-29','大井',10)
if __name__=='__main__':unittest.main()
