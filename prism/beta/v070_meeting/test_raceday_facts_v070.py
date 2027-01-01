"""Actual official fact supplement fixture (separate private archive), plus source guards."""
from pathlib import Path
from datetime import datetime,timezone
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json,unittest,os,hashlib
from raceday_facts_v070 import facts,load_odds,index

class TestFacts(unittest.TestCase):
    def test_duplicate_rows(self):
        with self.assertRaises(ValueError):index([{'k':1},{'k':1}],lambda x:x['k'])
    def test_wrong_odds_url_or_hash(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);z=p/'x.zip';cap=p/'x.txt'
            with ZipFile(z,'w') as f:f.writestr('20270101_odds.csv','競馬場,競走年月日,レース番号\n')
            h=hashlib.sha256(z.read_bytes()).hexdigest()
            cap.write_text(f'2027-01-01T01:32:00+00:00\nhttps://example.com/odds.zip\n{h}\n')
            with self.assertRaises(ValueError):load_odds(z,cap)
            cap.write_text('2027-01-01T01:32:00+00:00\nhttps://www.keiba.go.jp/KeibaWeb/DataDownload/OddsDataDownload?type=daily\n'+'0'*64)
            with self.assertRaises(ValueError):load_odds(z,cap)
    def test_actual_fixture(self):
        t=Path(os.environ.get('PRISM_RACEDAY_FACTS_FIXTURE','/tmp/prism_jan1_1035'))
        prev=t/'prev/jan1_raceday_0940';r=Path('v070_receipt_inputs')
        if not (t/'official_daily_odds.zip').exists() or not prev.exists():self.skipTest('private official fixture not mounted')
        args=(r/'jan1_issued_archive_selection_v1.json',r,prev/'official_daily_race.zip',prev/'official_daily_race.capture.txt',prev/'delta/delta_receipt.json',t/'official_daily_race.zip',t/'official_daily_race.capture.txt',t/'official_daily_odds.zip',t/'official_daily_odds.capture.txt')
        with TemporaryDirectory() as tmp:
            o=Path(tmp)
            v=facts(*args,o/'current')
            self.assertEqual((v['race_count'],v['registered'],v['active'],v['cancellations'],v['new_cancellations_since_previous'],v['bodyweight_published'],v['positive_single_odds'],v['zero_single_odds'],v['odds_rows'],v['original_points'],v['affected_points'],v['new_registered_points'],v['reference_prediction_updates']),(36,402,388,14,0,24,364,24,51338,127,5,0,0))
            self.assertEqual(v['bodyweight_races'],['20270101-NAR-川崎-01','20270101-NAR-川崎-02'])
            self.assertEqual(v,json.loads((t/'facts/day_facts.json').read_bytes()))
            with self.assertRaises(ValueError):facts(*args,o/'future',now=datetime(2026,12,31,tzinfo=timezone.utc))
            with self.assertRaises(ValueError):facts(*args,o/'current')
            with self.assertRaises(ValueError):facts(*args[:4],t/'facts/day_facts.json',*args[5:],o/'wrong')
if __name__=='__main__':unittest.main()
