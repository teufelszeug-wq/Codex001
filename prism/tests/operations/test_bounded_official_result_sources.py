from email.message import Message
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_jra_racecard as jra_sources
import fetch_official_result as result_sources


JRA_URL = 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1003202603021120261108/0A'
NAR_URL = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RaceMarkTable'
           '?k_babaCode=27&k_raceDate=2026%2F11%2F13&k_raceNo=11')
PENDING_RAW = ('<html><body><p>ご指定のレース成績の情報がありません</p>'
               '</body></html>').encode('utf-8')


def http_response(opener, url, raw):
    response = opener.return_value.open.return_value.__enter__.return_value
    response.geturl.return_value = url
    response.read.side_effect = lambda length: raw[:length]
    response.headers = Message()
    return response


class BoundedOfficialResultSourceTests(unittest.TestCase):
    def test_invalid_limits_are_rejected_before_either_network_path(self):
        for limit in (True, False, 0, -1, 3_000_001, 1.0, '1000', None):
            for url in (JRA_URL, NAR_URL):
                with self.subTest(limit=limit, url=url), \
                     patch('fetch_official_result.build_opener') as opener, \
                     patch('fetch_official_result.read_jra') as reader:
                    with self.assertRaisesRegex(ValueError, 'max_source_bytes'):
                        result_sources.fetch(url, max_source_bytes=limit)
                    opener.assert_not_called()
                    reader.assert_not_called()

    def test_invalid_jra_reader_limit_is_rejected_before_network(self):
        for limit in (True, False, 0, -1, 3_000_001, 1.0, '1000', None):
            with self.subTest(limit=limit), patch('fetch_jra_racecard.build_opener') as opener:
                with self.assertRaisesRegex(ValueError, 'max_source_bytes'):
                    jra_sources.read_jra(JRA_URL, max_source_bytes=limit)
                opener.assert_not_called()

    def test_jra_reader_accepts_exact_limit_and_keeps_default_three_million(self):
        raw = b'<html>bounded</html>'
        for kwargs, limit in (({'max_source_bytes': len(raw)}, len(raw)), ({}, 3_000_000)):
            with self.subTest(kwargs=kwargs), patch('fetch_jra_racecard.build_opener') as opener:
                response = http_response(opener, JRA_URL, raw)
                self.assertEqual(jra_sources.read_jra(JRA_URL, **kwargs),
                                 (JRA_URL, raw, raw.decode('cp932')))
                response.read.assert_called_once_with(limit + 1)

    def test_jra_reader_rejects_limit_plus_one_before_decoding(self):
        with patch('fetch_jra_racecard.build_opener') as opener:
            response = http_response(opener, JRA_URL, b'\xff' * 33)
            response.headers = None  # Any charset access would violate the size gate.
            with self.assertRaisesRegex(ValueError, 'source too large'):
                jra_sources.read_jra(JRA_URL, max_source_bytes=32)
            response.read.assert_called_once_with(33)

    def test_nar_oversize_is_rejected_before_capture_decode_or_parse(self):
        with TemporaryDirectory() as temporary, \
             patch('fetch_official_result.build_opener') as opener, \
             patch('fetch_official_result._source_snapshot') as capture, \
             patch('fetch_official_result.html.fromstring') as parse:
            directory = Path(temporary) / 'not-created'
            response = http_response(opener, NAR_URL, b'\xff' * 33)
            with self.assertRaisesRegex(ValueError, 'result source too large'):
                result_sources.fetch(NAR_URL, raw_dir=directory, max_source_bytes=32)
            response.read.assert_called_once_with(33)
            capture.assert_not_called()
            parse.assert_not_called()
            self.assertFalse(directory.exists())

    def test_exact_limit_pending_response_keeps_verified_raw_evidence(self):
        for kwargs, limit in (({'max_source_bytes': len(PENDING_RAW)}, len(PENDING_RAW)),
                              ({}, 3_000_000)):
            with self.subTest(kwargs=kwargs), TemporaryDirectory() as temporary, \
                 patch('fetch_official_result.build_opener') as opener:
                response = http_response(opener, NAR_URL, PENDING_RAW)
                with self.assertRaises(result_sources.OfficialResultPending) as caught:
                    result_sources.fetch(NAR_URL, raw_dir=temporary, **kwargs)
                response.read.assert_called_once_with(limit + 1)
                self.assertTrue(result_sources.verify_pending_source(caught.exception))
                self.assertEqual(Path(caught.exception.source_snapshot['raw_path']).read_bytes(),
                                 PENDING_RAW)

    def test_oversized_pending_is_not_captured_or_reported_as_pending(self):
        with TemporaryDirectory() as temporary, patch('fetch_official_result.build_opener') as opener:
            directory = Path(temporary) / 'not-created'
            http_response(opener, NAR_URL, PENDING_RAW)
            with self.assertRaisesRegex(ValueError, 'result source too large') as caught:
                result_sources.fetch(NAR_URL, raw_dir=directory,
                                     max_source_bytes=len(PENDING_RAW) - 1)
            self.assertNotIsInstance(caught.exception, result_sources.OfficialResultPending)
            self.assertFalse(directory.exists())

    def test_jra_result_forwards_only_a_nondefault_limit(self):
        for kwargs, expected_kwargs in (({}, {}),
                                        ({'max_source_bytes': 3_000_000}, {}),
                                        ({'max_source_bytes': 1_000_000},
                                         {'max_source_bytes': 1_000_000})):
            with self.subTest(kwargs=kwargs), \
                 patch('fetch_official_result.read_jra', side_effect=ValueError('reader stop')) as reader:
                with self.assertRaisesRegex(ValueError, 'reader stop'):
                    result_sources.fetch(JRA_URL, 7, None, **kwargs)
                reader.assert_called_once_with(JRA_URL, 7, **expected_kwargs)

    def test_jra_result_actual_reader_rejects_before_capture_or_parse(self):
        with TemporaryDirectory() as temporary, \
             patch('fetch_jra_racecard.build_opener') as opener, \
             patch('fetch_official_result._source_snapshot') as capture, \
             patch('fetch_official_result.html.fromstring') as parse:
            directory = Path(temporary) / 'not-created'
            response = http_response(opener, JRA_URL, b'x' * 33)
            with self.assertRaisesRegex(ValueError, 'source too large'):
                result_sources.fetch(JRA_URL, raw_dir=directory, max_source_bytes=32)
            response.read.assert_called_once_with(33)
            capture.assert_not_called()
            parse.assert_not_called()
            self.assertFalse(directory.exists())

    def test_jra_result_checks_reader_return_again_before_capture(self):
        with TemporaryDirectory() as temporary, \
             patch('fetch_official_result.read_jra', return_value=(JRA_URL, b'x' * 33, 'x' * 33)), \
             patch('fetch_official_result._source_snapshot') as capture, \
             patch('fetch_official_result.html.fromstring') as parse:
            directory = Path(temporary) / 'not-created'
            with self.assertRaisesRegex(ValueError, 'result source too large'):
                result_sources.fetch(JRA_URL, raw_dir=directory, max_source_bytes=32)
            capture.assert_not_called()
            parse.assert_not_called()
            self.assertFalse(directory.exists())


if __name__ == '__main__':
    unittest.main()
