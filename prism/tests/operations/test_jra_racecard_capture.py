from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from fetch_jra_racecard import fetch_for_forecast
from jra_forecast_card import parse_forecast_card as original_parser
from test_official_forecast_cards import CAPTURED, JRA, JRA_URL


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return CAPTURED.astimezone(tz) if tz else CAPTURED.replace(tzinfo=None)


class JraRacecardCaptureTests(unittest.TestCase):
    def test_capture_is_immutable_and_complete_before_card_parsing(self):
        raw = JRA.encode('cp932')
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            def parse(*args, **kwargs):
                # A parser failure must still leave the exact response bytes.
                files = list(directory.glob('*.html'))
                self.assertEqual(len(files), 1)
                self.assertEqual(files[0].read_bytes(), raw)
                self.assertEqual(len(list(directory.glob('*.json'))), 1)
                return original_parser(*args, **kwargs)
            with patch('fetch_jra_racecard.read_jra', return_value=(JRA_URL, raw, JRA)), \
                 patch('fetch_jra_racecard.datetime', FrozenDatetime), \
                 patch('jra_forecast_card.parse_forecast_card', side_effect=parse):
                card = fetch_for_forecast(JRA_URL, raw_dir=directory)
                self.assertEqual(card['source_sha256'], sha256(raw).hexdigest())

    def test_retrieval_keeps_raw_and_metadata_and_rejects_prior_conflict(self):
        from fetch_jra_racecard import verify_racecard_source
        raw = JRA.encode('cp932')
        with TemporaryDirectory() as temporary, \
             patch('fetch_jra_racecard.read_jra', return_value=(JRA_URL, raw, JRA)), \
             patch('fetch_jra_racecard.datetime', FrozenDatetime):
            card = fetch_for_forecast(JRA_URL, raw_dir=temporary)
            self.assertTrue(verify_racecard_source(card))
            raw_path = Path(card['raw_source_path'])
            self.assertEqual(raw_path.read_bytes(), raw)
            self.assertEqual(card['source_sha256'], sha256(raw).hexdigest())
            metadata = json.loads(Path(card['raw_source_metadata_path']).read_text())
            self.assertEqual(metadata['captured_at'], card['captured_at'])
            self.assertEqual(metadata['official_url'], JRA_URL)
            second = fetch_for_forecast(JRA_URL, raw_dir=temporary)
            self.assertEqual(second, card)
            raw_path.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'source bytes'):
                verify_racecard_source(card)
            with self.assertRaisesRegex(ValueError, 'different bytes'):
                fetch_for_forecast(JRA_URL, raw_dir=temporary)


if __name__ == '__main__':
    unittest.main()
