"""Synthetic tests for the preoff guard and exact issued binding."""
import tempfile,unittest,json,zipfile,io,csv
from pathlib import Path
from datetime import datetime,timezone
from race_day_delta_v070 import compare,sha,weight
class DeltaTest(unittest.TestCase):
 def test_weight_claimed_only(self):
  self.assertEqual(weight('▲52'),52)
  with self.assertRaises(ValueError):weight('不明')
 def test_capture_gates_and_actual_archive(self):
  root=Path('v070_receipt_inputs');p=Path('/tmp/prism_jan1_0935')
  if not (p/'official_daily_race.zip').exists():self.skipTest('actual source separately preserved')
  with tempfile.TemporaryDirectory() as tmp:
   t=Path(tmp);s=root/'jan1_issued_archive_selection_v1.json'
   v=compare(s,root,p/'official_daily_race.zip',p/'official_daily_race.capture.txt',t/'actual')
   self.assertEqual((v['race_count'],v['original_points'],v['new_scratch_count'],v['affected_ticket_count'],v['new_registered_points']),(36,127,3,5,0))
   self.assertEqual(v,json.loads((p/'delta/delta_receipt.json').read_text()))
   with self.assertRaises(ValueError):compare(s,root,p/'official_daily_race.zip',p/'official_daily_race.capture.txt',t/'future',now=datetime(2026,1,1,tzinfo=timezone.utc))
   bad=t/'wrong.capture.txt';bad.write_text((p/'official_daily_race.capture.txt').read_text().splitlines()[0]+'\nhttps://www.keiba.go.jp/KeibaWeb/DataDownload/RaceDataDownload?type=daily\n'+'0'*64)
   with self.assertRaises(ValueError):compare(s,root,p/'official_daily_race.zip',bad,t/'wrong')
   with self.assertRaises(FileExistsError):compare(s,root,p/'official_daily_race.zip',p/'official_daily_race.capture.txt',t/'actual')
if __name__=='__main__':unittest.main()
