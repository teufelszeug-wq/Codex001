"""Offline orchestration contracts using synthetic data, not official acceptance.

Run acceptance_saved_official_card explicitly with PRISM_NAR_FIXTURE for the
preserved private-card acceptance tests. These contracts make no real card,
forecast, specialist-quality or publication claim.
"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from live_pipeline import pull, card_parse
from shared_store import SharedStore


class TestLivePipelineContract(unittest.TestCase):
    def test_cached_revision_never_recollects_or_reparses(self):
        raw = b'<h4>SYNTHETIC orchestration fixture, not an official card</h4>'
        card = {'race_id': 'SYNTHETIC-RACE', 'classification': 'SYNTHETIC_TEST_ONLY',
                'expected_count': 2, 'horses': [{'number': 1}, {'number': 2}]}
        market = [{'number': 1, 'odds': 2.0}, {'number': 2, 'odds': 3.0}]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root/'synthetic.html'
            archive.write_bytes(raw)
            store = SharedStore(root/'store')
            with patch('live_pipeline.card_parse', return_value=(card, market)) as parse, \
                 patch('live_pipeline.urllib.request.urlopen', side_effect=AssertionError('No network in offline tests')):
                first, first_status = pull(store, 'SYNTHETIC-RACE', 'fixture-v1',
                                           'https://fixture.invalid/card', '2026-12-30', '大井', 10, archive)
                calls = parse.call_count
                second, second_status = pull(store, 'SYNTHETIC-RACE', 'fixture-v1',
                                             'https://fixture.invalid/card', '2026-12-30', '大井', 10)
                self.assertEqual(parse.call_count, calls)
            self.assertEqual(first.digest, second.digest)
            self.assertEqual(first.payload, second.payload)
            self.assertEqual(second_status['network_requests'], 0)
            for layer in ['raw', 'normalized', 'market']:
                self.assertEqual(first_status[layer], 'COLLECTED')
                self.assertEqual(second_status[layer], 'CACHE_HIT')
            self.assertTrue(all('odds' not in h for h in json.loads(second.payload)['horses']))
            saved_market = store.get('SYNTHETIC-RACE/market', 'fixture-v1')
            self.assertEqual(json.loads(saved_market.payload)['entries'], market)
            self.assertEqual(store.stats()['versions'], 3)

    def test_wrong_day_is_rejected_before_any_horsecard_claim(self):
        header = '<h4>2026年12月30日 大井 第10競走 16:30発走</h4>'.encode()
        with self.assertRaisesRegex(ValueError, '開催・場・R不一致'):
            card_parse(header, 'https://fixture.invalid/card', '2026-12-29T00:00:00+00:00',
                       '2026-12-29', '大井', 10)


if __name__ == '__main__':
    unittest.main()
