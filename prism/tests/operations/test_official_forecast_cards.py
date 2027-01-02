from datetime import datetime, timezone
from email.message import Message
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from fetch_jra_racecard import racecard_identity as jra_identity
from fetch_nar_racecard import parse_card as parse_nar, racecard_identity as nar_identity
import fetch_nar_racecard
from jra_forecast_card import parse_forecast_card as parse_jra

CAPTURED = datetime(2026, 11, 13, 10, tzinfo=timezone.utc)
JRA_URL = 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0108202605041120261115/4C'
NAR_URL = 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=32&k_raceDate=2026%2F11%2F14&k_raceNo=4'
JRA = """
<div class="race_header">
  <div class="date">2026年11月15日（日曜）5回京都4日</div><div class="time">15時40分</div>
  <div class="race_number"><img alt="11レース"></div><span class="race_name">架空特別</span>
  <div class="course">コース：2,200メートル（芝・右）</div>
</div>
<table><thead><tr><th class="waku">枠</th><th class="horse">馬名</th></tr></thead><tbody>
<tr><td class="waku" rowspan="2"><img alt="枠1白"></td><td class="num">1</td>
<td class="horse"><div class="name_line"><div class="name">架空馬甲</div><div class="odds"><span class="num">6.0</span></div></div></td>
<td class="jockey"><p class="jockey">架空騎手</p></td>
<td class="past p1"><div class="date_line"><span class="date">2026年10月11日</span><span class="rc">京都</span></div>
<div class="place">2着</div><span class="max">10頭</span><span class="dist">2200芝</span>
<div class="corner_list"><li title="4コーナー通過順位">3</li></div><div class="f3">3F 34.1</div></td></tr>
<tr class="cancel"><td class="num">2</td><td class="horse"><div class="name_line"><div class="name">架空馬乙</div></div></td>
<td class="jockey"></td></tr>
</tbody></table>
<table><thead><tr><th class="horse">無関係の表</th></tr></thead></table>
"""
NAR = """
<div><h4>2026年11月14日（土）　佐　賀　第4競走　17:00発走</h4>
<section class="raceTitle"><h3>架空特別</h3><ul class="dataArea"><li>ダート 1860ｍ（右）</li></ul></section></div>
<table><tbody><tr><td class="courseNum">1</td><td class="horseNum">1</td>
<td><a class="horseName" href="?k_lineageLoginCode=1234">架空馬</a></td>
<td><a class="jockeyName">架空騎手<span>（佐賀）</span></a></td><td class="odds_weight"></td>
<td>通算成績</td><td>2 26.11.01 稍重 11頭 佐賀 右1800 5番</td><td></td><td></td><td></td><td></td></tr>
<tr><td>牡6</td><td>鹿毛</td><td>03.09生</td><td>56.0</td><td>架空の前走</td><td></td><td></td><td></td><td></td></tr>
<tr><td>架空父</td><td>架空厩舎</td><td>3人 478 架空騎手 56.0</td><td></td><td></td><td></td><td></td></tr>
<tr><td>架空母</td><td>架空馬主</td><td>1:55.0 2-2-1-2 39.2</td><td></td><td></td><td></td><td></td></tr>
<tr><td>（架空母父）</td><td>架空牧場</td><td class="info"></td><td></td><td></td><td></td><td></td><td></td></tr></tbody></table>
<table class="sample"><tr><td class="horseNum">馬番</td></tr></table>
"""


class OfficialForecastCards(unittest.TestCase):
    def nar_response(self, body, *, final_url=None):
        """Synthetic HTTP response; no official raw or network request is used."""
        headers = Message()
        headers['Content-Type'] = 'text/html; charset=utf-8'
        url = NAR_URL.replace('2026%2F11%2F14', '2030%2F11%2F14')

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def geturl(self): return final_url or url
            def read(self, limit): return body[:limit]

        response = Response()
        response.headers = headers
        return url, SimpleNamespace(open=Mock(return_value=response))

    def raw_snapshot(self, directory):
        metadata = [json.loads(path.read_text()) for path in Path(directory).rglob('*.json')]
        self.assertEqual(len(metadata), 1)
        source, = metadata
        self.assertEqual(source['schema'], 'prism.official_source_snapshot/v1')
        self.assertEqual(source['authority'], 'NAR')
        return source

    def test_nar_retains_identity_checked_raw_and_metadata_before_parsing(self):
        body = NAR.replace('2026年11月14日', '2030年11月14日').encode()
        url, opener = self.nar_response(body)
        with TemporaryDirectory() as tmp:
            def parse_after_capture(raw, identity, captured_at):
                source = self.raw_snapshot(tmp)
                self.assertEqual(Path(source['body_path']).read_bytes(), body)
                self.assertEqual(source['source_sha256'], sha256(body).hexdigest())
                self.assertEqual(source['official_url'], url)
                self.assertEqual(datetime.fromisoformat(source['captured_at']), captured_at)
                self.assertEqual(raw, body)
                self.assertEqual(identity, nar_identity(url))
                return parse_nar(raw, identity, captured_at)

            with patch('fetch_nar_racecard.build_opener', return_value=opener), \
                    patch('prism_ops.official.build_opener', return_value=opener), \
                    patch('fetch_nar_racecard.parse_card', side_effect=parse_after_capture) as parser:
                card = fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
            parser.assert_called_once()
            source = self.raw_snapshot(tmp)
            self.assertEqual(card['source_evidence'], source)
            self.assertEqual(card['captured_at'], source['captured_at'])
            self.assertEqual(card['source_sha256'], source['source_sha256'])
            self.assertEqual(card['official_url'], source['official_url'])
            self.assertEqual(card['race_id'], '20301114-NAR-SAGA-04')
            self.assertEqual([h['horse_name'] for h in card['runners']], ['架空馬'])

    def test_nar_retains_raw_when_later_normalization_fails(self):
        body = b'<html>synthetic unsupported racecard layout</html>'
        url, opener = self.nar_response(body)
        with TemporaryDirectory() as tmp, \
                patch('fetch_nar_racecard.build_opener', return_value=opener), \
                patch('prism_ops.official.build_opener', return_value=opener), \
                patch('fetch_nar_racecard.parse_card', side_effect=ValueError('unsupported test markup')):
            with self.assertRaisesRegex(ValueError, 'unsupported test markup'):
                fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
            source = self.raw_snapshot(tmp)
            self.assertEqual(Path(source['body_path']).read_bytes(), body)
            self.assertEqual(source['source_sha256'], sha256(body).hexdigest())

    def test_nar_response_identity_change_is_rejected_before_retaining_raw(self):
        body = b'<html>synthetic response for an incorrect selection</html>'
        url, opener = self.nar_response(body, final_url=NAR_URL.replace(
            '2026%2F11%2F14', '2030%2F11%2F14').replace('k_raceNo=4', 'k_raceNo=5'))
        with TemporaryDirectory() as tmp, \
                patch('fetch_nar_racecard.build_opener', return_value=opener), \
                patch('prism_ops.official.build_opener', return_value=opener), \
                patch('fetch_nar_racecard.parse_card') as parser:
            with self.assertRaisesRegex(ValueError, 'identity'):
                fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
            self.assertEqual([path for path in Path(tmp).rglob('*') if path.is_file()], [])
            parser.assert_not_called()

    def test_nar_url_only_fetch_remains_compatible_without_raw_capture(self):
        body = NAR.replace('2026年11月14日', '2030年11月14日').encode()
        url, opener = self.nar_response(body)
        with patch('fetch_nar_racecard.build_opener', return_value=opener), \
                patch('prism_ops.official.build_opener', return_value=opener):
            card = fetch_nar_racecard.fetch_for_forecast(url)
        self.assertEqual(card['race_id'], '20301114-NAR-SAGA-04')
        self.assertEqual(card['source_sha256'], sha256(body).hexdigest())
        self.assertNotIn('source_evidence', card)

    def test_nar_source_size_limit_precedes_capture_and_parse(self):
        url, opener = self.nar_response(b'x' * (fetch_nar_racecard.MAX_SOURCE_BYTES + 1))
        with TemporaryDirectory() as tmp, \
                patch('fetch_nar_racecard.build_opener', return_value=opener), \
                patch('fetch_nar_racecard.parse_card') as parser:
            response = opener.open.return_value
            with patch.object(response, 'read', wraps=response.read) as read:
                with self.assertRaisesRegex(ValueError, 'too large'):
                    fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
                read.assert_called_once_with(fetch_nar_racecard.MAX_SOURCE_BYTES + 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            parser.assert_not_called()

    def test_nar_redirect_rejects_intermediate_race_change(self):
        changed = NAR_URL.replace('k_raceNo=4', 'k_raceNo=5')
        with self.assertRaisesRegex(ValueError, 'redirect changed race identity'):
            fetch_nar_racecard.OfficialRedirect().redirect_request(
                Request(NAR_URL), None, 302, 'Found', {}, changed)
        for invalid in (NAR_URL.replace('www.keiba.go.jp', 'example.com'),
                        NAR_URL.replace('www.keiba.go.jp', 'user:pass@www.keiba.go.jp'),
                        NAR_URL + '#different-selection', NAR_URL + '&k_raceNo='):
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                nar_identity(invalid)

    def test_nar_raw_evidence_cannot_be_replaced_on_later_capture(self):
        body = NAR.replace('2026年11月14日', '2030年11月14日').encode()
        url, opener = self.nar_response(body)
        with TemporaryDirectory() as tmp, patch('fetch_nar_racecard.build_opener', return_value=opener):
            card = fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
            raw_path = Path(card['raw_source_path'])
            raw_path.write_bytes(b'earlier evidence must not be overwritten')
            before = {path.name: path.read_bytes() for path in Path(tmp).iterdir()}
            with patch('fetch_nar_racecard.parse_card') as parser:
                with self.assertRaisesRegex(ValueError, 'evidence already exists'):
                    fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
                parser.assert_not_called()
            self.assertEqual({path.name: path.read_bytes() for path in Path(tmp).iterdir()}, before)
            with self.assertRaisesRegex(ValueError, 'source bytes'):
                fetch_nar_racecard.verify_racecard_source(card)

    def test_nar_capture_metadata_and_source_evidence_must_match_exact_raw(self):
        body = NAR.replace('2026年11月14日', '2030年11月14日').encode()
        url, opener = self.nar_response(body)
        with TemporaryDirectory() as tmp, patch('fetch_nar_racecard.build_opener', return_value=opener):
            card = fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
            self.assertTrue(fetch_nar_racecard.verify_racecard_source(card))
            for field, value in [('authority', 'JRA'), ('source_sha256', '0' * 64),
                                 ('official_url', url.replace('k_raceNo=4', 'k_raceNo=5'))]:
                changed = json.loads(json.dumps(card))
                changed['source_evidence'][field] = value
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'metadata mismatch'):
                    fetch_nar_racecard.verify_racecard_source(changed)
            metadata_path = Path(card['raw_source_metadata_path'])
            metadata_path.write_text(json.dumps({**card['source_evidence'], 'authority': 'JRA'}))
            with self.assertRaisesRegex(ValueError, 'metadata mismatch'):
                fetch_nar_racecard.verify_racecard_source(card)

    def test_nar_does_not_capture_through_existing_raw_symlink(self):
        body = NAR.replace('2026年11月14日', '2030年11月14日').encode()
        url, opener = self.nar_response(body)
        with TemporaryDirectory() as tmp, patch('fetch_nar_racecard.build_opener', return_value=opener):
            original = Path(tmp) / 'existing-evidence'
            original.write_bytes(body)
            (Path(tmp) / (sha256(body).hexdigest() + '.html')).symlink_to(original)
            with patch('fetch_nar_racecard.parse_card') as parser:
                with self.assertRaisesRegex(ValueError, 'symlink'):
                    fetch_nar_racecard.fetch_for_forecast(url, raw_dir=Path(tmp))
                parser.assert_not_called()
            self.assertEqual(original.read_bytes(), body)
            self.assertEqual(list(Path(tmp).glob('*.json')), [])
            destination = Path(tmp) / 'destination'
            destination.mkdir()
            alias = Path(tmp) / 'alias'
            alias.symlink_to(destination, target_is_directory=True)
            with patch('fetch_nar_racecard.parse_card') as parser:
                with self.assertRaisesRegex(ValueError, 'directory symlink'):
                    fetch_nar_racecard.fetch_for_forecast(url, raw_dir=alias / 'new-raw')
                parser.assert_not_called()
            self.assertEqual(list(destination.iterdir()), [])

    def test_jra_uses_name_cell_and_carries_rowspan_frame(self):
        card = parse_jra(JRA, jra_identity(JRA_URL), CAPTURED)
        first, second = card['runners']
        self.assertEqual(card['race_id'], '20261115-JRA-KYOTO-11')
        self.assertEqual(first['horse_name'], '架空馬甲')
        self.assertEqual(first['win_odds'], 6.0)
        self.assertEqual(first['history'][0]['fourth_corner'], 3)
        self.assertEqual(second['frame_no'], 1)
        self.assertEqual(second['status'], 'SCRATCHED')

    def test_card_must_match_header_and_reject_target_history(self):
        with self.assertRaisesRegex(ValueError, 'does not match'):
            parse_jra(JRA.replace('5回京都4日', '5回東京4日'), jra_identity(JRA_URL), CAPTURED)
        with self.assertRaisesRegex(ValueError, 'prior start'):
            parse_jra(JRA.replace('2026年10月11日', '2026年11月15日'), jra_identity(JRA_URL), CAPTURED)

    def test_jra_recovers_the_only_hidden_number_for_a_marked_scratch(self):
        scratch = JRA.replace('<td class="num">2', '<td class="num">取消')
        card = parse_jra(scratch, jra_identity(JRA_URL), CAPTURED)
        self.assertEqual(card['runners'][1]['horse_no'], 2)
        self.assertEqual(card['runners'][1]['horse_no_source'], 'SOLE_UNDISPLAYED_RACECARD_SLOT')
        ambiguous = scratch.replace('<td class="num">1', '<td class="num">取消')
        with self.assertRaisesRegex(ValueError, 'cannot be uniquely resolved'):
            parse_jra(ambiguous, jra_identity(JRA_URL), CAPTURED)

    def test_unframed_card_requires_explicit_mode_and_never_infers_horse_numbers(self):
        declarations = (JRA.replace('<img alt="枠1白">', '')
                        .replace('<td class="num">1', '<td class="num">')
                        .replace('<td class="num">2', '<td class="num">')
                        .replace('>架空馬甲</div>', '><a href="?CNAME=pw01dud002021000001/FF">架空馬甲</a></div>')
                        .replace('>架空馬乙</div>', '><a href="?CNAME=pw01dud002021000002/FF">架空馬乙</a></div>'))
        with self.assertRaisesRegex(ValueError, 'missing official horse number'):
            parse_jra(declarations, jra_identity(JRA_URL), CAPTURED)
        card = parse_jra(declarations, jra_identity(JRA_URL), CAPTURED, allow_unframed=True)
        self.assertEqual(card['entry_stage'], 'DECLARATIONS')
        self.assertTrue(all(row['horse_no'] is None and row['frame_no'] is None for row in card['runners']))
        self.assertEqual([row['horse_id'] for row in card['runners']], ['2021000001', '2021000002'])

    def test_nar_ignores_sample_and_keeps_absent_odds(self):
        card = parse_nar(NAR.encode(), nar_identity(NAR_URL), CAPTURED)
        self.assertEqual(card['race_id'], '20261114-NAR-SAGA-04')
        first, = card['runners']
        self.assertEqual(first['horse_name'], '架空馬')
        self.assertIsNone(first['win_odds'])
        self.assertEqual(first['history'][0]['last_3f'], 39.2)
        self.assertEqual(first['history'][0]['jockey_name'], '架空騎手')

    def test_nar_blocks_post_off_and_mismatched_course(self):
        with self.assertRaisesRegex(ValueError, 'captured before'):
            parse_nar(NAR.encode(), nar_identity(NAR_URL), datetime(2026, 11, 14, 9, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, 'does not match'):
            parse_nar(NAR.encode(), nar_identity(NAR_URL.replace('=32', '=31')), CAPTURED)


if __name__ == '__main__':
    unittest.main()
