from pathlib import Path
from copy import deepcopy
from hashlib import sha256
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

from lxml import html

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_official_result as official_results
from fetch_official_result import fetch, main, parse_jra, parse_nar, result_record, verify_source_snapshot
from fetch_jra_racecard import racecard_identity as jra_identity
from fetch_nar_racecard import racecard_identity as nar_identity

JRA_URL = 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1003202603021120261108/0A'
NAR_URL = 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RaceMarkTable?k_babaCode=27&k_raceDate=2026%2F11%2F13&k_raceNo=11'
JRA = """
<div class="race_header"><div class="date">2026年11月8日（日曜） 3回福島2日</div><img alt="11レース"></div>
<table><thead><tr><th class="place">着順</th><th class="horse">馬名</th></tr></thead><tbody>
<tr><td class="place">1</td><td class="num">2</td><td class="horse">架空馬甲</td></tr>
<tr><td class="place">1</td><td class="num">4</td><td class="horse">架空馬乙</td></tr>
<tr><td class="place">取消</td><td class="num">6</td><td class="horse">架空馬丙</td></tr>
</tbody></table>
<div class="refund_unit"><ul><li><dl><dt>単勝</dt><dd>
<div class="line"><div class="num">2</div><div class="yen">260円</div></div>
<div class="line"><div class="num">4</div><div class="yen">340円</div></div>
</dd></dl></li></ul></div>
"""
NAR = """
<div><h4>2026年11月13日（金） 園 田 第11競走 競走成績</h4><section class="raceTitle"></section></div>
<div class="gradeTable"><table><tbody>
<tr><td>1</td><td>2</td><td>2</td><td>架空馬甲</td></tr>
<tr><td>2</td><td>4</td><td>4</td><td>架空馬乙</td></tr>
</tbody></table></div>
<div class="newRefundTable"><table><tbody>
<tr><td class="title">単勝</td><td>2</td><td class="refundMoney">260円</td></tr>
<tr><td class="title" rowspan="2">複勝</td><td>2</td><td class="refundMoney">120円</td></tr>
<tr><td>4</td><td class="refundMoney">140円</td></tr>
</tbody></table></div>
"""


class OfficialResultTests(unittest.TestCase):
    def test_unpublished_nar_result_retains_raw_evidence_and_has_a_distinct_pending_error(self):
        raw = ('<html><head><title>エラー</title></head><body>'
               '<p>ご指定のレース成績の情報がありません</p></body></html>').encode('utf-8')
        with tempfile.TemporaryDirectory() as directory, patch('fetch_official_result.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = NAR_URL
            response.read.return_value = raw
            with self.assertRaises(ValueError) as caught:
                fetch(NAR_URL, raw_dir=directory)
            pending = caught.exception
            self.assertEqual(type(pending).__name__, 'OfficialResultPending')
            self.assertEqual(pending.race_id, '20261113-NAR-SONODA-11')
            snapshot = pending.source_snapshot
            self.assertEqual(Path(snapshot['raw_path']).read_bytes(), raw)
            self.assertEqual(snapshot['sha256'], sha256(raw).hexdigest())
            self.assertEqual(snapshot['race_id'], pending.race_id)
            self.assertEqual(snapshot['official_url'], NAR_URL)
            self.assertEqual(snapshot['timestamp_basis'], 'observed_at_collection')
            metadata = json.loads(Path(snapshot['metadata_path']).read_text(encoding='utf-8'))
            self.assertEqual(metadata, {key: value for key, value in snapshot.items() if key != 'metadata_path'})
            self.assertTrue(official_results.verify_pending_source(pending))
            raw_path = Path(snapshot['raw_path'])
            raw_path.write_bytes(b'changed official bytes')
            with self.assertRaisesRegex(ValueError, 'raw source hash mismatch'):
                official_results.verify_pending_source(pending)
            raw_path.write_bytes(raw)
            Path(snapshot['metadata_path']).write_text('{}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'capture metadata mismatch'):
                official_results.verify_pending_source(pending)

    def test_unknown_missing_nar_header_remains_a_parse_error(self):
        raw = '<html><head><title>エラー</title></head><body>予期しない応答</body></html>'.encode('utf-8')
        with tempfile.TemporaryDirectory() as directory, patch('fetch_official_result.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = NAR_URL
            response.read.return_value = raw
            with self.assertRaisesRegex(ValueError, 'header required') as caught:
                fetch(NAR_URL, raw_dir=directory)
            self.assertIs(type(caught.exception), ValueError)

    def test_accepts_both_official_jra_result_routes(self):
        identity = jra_identity(JRA_URL, result=True)
        self.assertEqual(jra_identity(JRA_URL.replace('pw01sde10', 'pw01sde01'), result=True), identity)

    def test_keeps_all_dead_heat_winners_and_scratch(self):
        race, finishers, payouts = parse_jra(html.fromstring(JRA), jra_identity(JRA_URL, result=True))
        result = result_record(race, finishers, payouts, JRA_URL, JRA.encode(), '2026-11-08T08:00:00Z')
        self.assertEqual(race, '20261108-JRA-FUKUSHIMA-11')
        self.assertEqual(result['refunded_horse_nos'], [6])
        self.assertEqual(result['complete_payout_types'], ['WIN'])
        self.assertEqual([row['horse_nos'] for row in result['payouts']], [[2], [4]])
        with self.assertRaisesRegex(ValueError, 'all first-place'):
            result_record(race, finishers, payouts[:-1], JRA_URL, JRA.encode(), '2026-11-08T08:00:00Z')

    def test_jra_restoration_notice_is_separate_from_the_payout_table(self):
        # JRA uses refund_unit for both dividends and a separate scratch notice.
        notice = ('<div class="refund_unit restoration mt15"><div><ul><li><dl>'
                  '<dt>返還</dt><dd><p>返還馬番 6番 返還同枠 2枠</p></dd>'
                  '</dl></li></ul></div></div>')
        body = JRA + notice
        raw = body.encode('cp932')
        with tempfile.TemporaryDirectory() as directory, patch(
                'fetch_official_result.read_jra', return_value=(JRA_URL, raw, body)):
            result = fetch(JRA_URL, raw_dir=directory)
            self.assertEqual(result['refunded_horse_nos'], [6])
            self.assertEqual([row['horse_nos'] for row in result['payouts']], [[2], [4]])
            self.assertTrue(verify_source_snapshot(result))
        with self.assertRaisesRegex(ValueError, 'finish and payout tables required'):
            parse_jra(html.fromstring(JRA + JRA[JRA.index('<div class="refund_unit">'):]),
                      jra_identity(JRA_URL, result=True))
        with self.assertRaisesRegex(ValueError, 'unrecognized JRA restoration notice'):
            parse_jra(html.fromstring(JRA + notice.replace('返還</dt>', '単勝</dt>')),
                      jra_identity(JRA_URL, result=True))

    def test_reads_nar_multirow_dividend_and_verifies_race(self):
        identity = nar_identity(NAR_URL, result=True)
        race, _, payouts = parse_nar(html.fromstring(NAR), identity)
        self.assertEqual(race, '20261113-NAR-SONODA-11')
        self.assertEqual([(row['type'], row['payout_per_100_yen']) for row in payouts],
                         [('WIN', 260), ('PLACE', 120), ('PLACE', 140)])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            parse_nar(html.fromstring(NAR.replace('第11競走', '第10競走')), identity)

    def test_nar_blank_rank_uses_only_explicit_official_nonfinisher_status(self):
        for status in ('中止', '競走中止', '失格'):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                row = ('<tr><td></td><td>6</td><td>6</td><td>架空馬丙</td>'
                       f'<td class="l">{status}</td></tr>')
                body = NAR.replace('</tbody></table></div>', row + '</tbody></table></div>', 1)
                raw = body.encode('utf-8')
                with patch('fetch_official_result.build_opener') as opener:
                    response = opener.return_value.open.return_value.__enter__.return_value
                    response.geturl.return_value = NAR_URL
                    response.read.return_value = raw
                    result = fetch(NAR_URL, raw_dir=directory)
                self.assertEqual(result['finishers'][-1], {
                    'horse_no': 6, 'horse_name': '架空馬丙', 'finish': None,
                    'status': status, 'frame_no': 6,
                })
                self.assertNotIn(6, result['refunded_horse_nos'])
                self.assertTrue(verify_source_snapshot(result))
                self.assertEqual(Path(result['source_snapshot']['raw_path']).read_bytes(), raw)

        for status in ('', '調査中'):
            with self.subTest(status=status):
                row = ('<tr><td></td><td>6</td><td>6</td><td>架空馬丙</td>'
                       f'<td class="l">{status}</td></tr>')
                body = NAR.replace('</tbody></table></div>', row + '</tbody></table></div>', 1)
                with self.assertRaisesRegex(ValueError, 'incomplete official finisher identity'):
                    parse_nar(html.fromstring(body), nar_identity(NAR_URL, result=True))

    def test_raw_snapshot_preserves_original_bytes_and_observation_basis(self):
        raw = JRA.encode('cp932')
        with tempfile.TemporaryDirectory() as directory, patch('fetch_official_result.read_jra', return_value=(JRA_URL, raw, JRA)):
            result = fetch(JRA_URL, raw_dir=directory)
            snapshot = result['source_snapshot']
            self.assertEqual(Path(snapshot['raw_path']).read_bytes(), raw)
            self.assertEqual(snapshot['sha256'], sha256(raw).hexdigest())
            self.assertEqual(snapshot['sha256'], result['source_sha256'])
            self.assertEqual(snapshot['official_url'], JRA_URL)
            self.assertEqual(result['published_at'], result['observed_at'])
            self.assertEqual(result['published_at_basis'], 'observed_at_collection')
            self.assertIsNone(result['actual_publication_time'])
            self.assertTrue(verify_source_snapshot(result))
            # A repeat capture deduplicates identical raw bytes, preserving both observations.
            second = fetch(JRA_URL, raw_dir=directory)
            self.assertEqual(second['source_snapshot']['raw_path'], snapshot['raw_path'])
            self.assertEqual(Path(snapshot['raw_path']).read_bytes(), raw)
            self.assertTrue(verify_source_snapshot(second))

    def test_snapshot_revalidation_rejects_raw_result_and_metadata_tampering(self):
        raw = JRA.encode('utf-8')
        with tempfile.TemporaryDirectory() as directory, patch('fetch_official_result.read_jra', return_value=(JRA_URL, raw, JRA)):
            result = fetch(JRA_URL, raw_dir=directory)
            changed = deepcopy(result)
            changed['payouts'][0]['payout_per_100_yen'] += 100
            with self.assertRaisesRegex(ValueError, 'captured raw source'):
                verify_source_snapshot(changed)
            raw_path = Path(result['source_snapshot']['raw_path'])
            raw_path.write_bytes(b'changed official bytes')
            with self.assertRaisesRegex(ValueError, 'raw source hash mismatch'):
                verify_source_snapshot(result)
            with self.assertRaisesRegex(ValueError, 'different bytes'):
                fetch(JRA_URL, raw_dir=directory)
            raw_path.write_bytes(raw)
            metadata = Path(result['source_snapshot']['metadata_path'])
            metadata.write_text('{}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'metadata mismatch'):
                verify_source_snapshot(result)

    def test_legacy_fetch_without_raw_dir_remains_available(self):
        with patch('fetch_official_result.read_jra', return_value=(JRA_URL, JRA.encode('utf-8'), JRA)):
            result = fetch(JRA_URL)
        self.assertNotIn('source_snapshot', result)
        self.assertFalse(verify_source_snapshot(result))
        self.assertEqual(result['finishers'][0]['horse_no'], 2)

    def test_cli_raw_dir_creates_result_and_verified_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            out, raw_dir = Path(directory) / 'result.json', Path(directory) / 'raw'
            with patch.object(sys, 'argv', ['fetch_official_result.py', '--url', JRA_URL, '--out', str(out), '--raw-dir', str(raw_dir)]), patch('fetch_official_result.read_jra', return_value=(JRA_URL, JRA.encode('utf-8'), JRA)):
                main()
            result = json.loads(out.read_text(encoding='utf-8'))
            self.assertTrue(verify_source_snapshot(result))
            with self.assertRaises(FileExistsError):
                with patch.object(sys, 'argv', ['fetch_official_result.py', '--url', JRA_URL, '--out', str(out), '--raw-dir', str(raw_dir)]), patch('fetch_official_result.read_jra', return_value=(JRA_URL, JRA.encode('utf-8'), JRA)):
                    main()


class OfficialFrameResultTests(unittest.TestCase):
    @staticmethod
    def jra_frame_source():
        body = JRA
        for horse, frame in [(2, 1), (4, 1), (6, 2)]:
            body = body.replace(f'<td class="num">{horse}</td>', f'<td class="waku"><img alt="枠{frame}白"></td><td class="num">{horse}</td>')
        return body.replace('</ul></div>', '<li><dl><dt>枠連</dt><dd><div class="line"><div class="num">1-1</div><div class="yen">600円</div></div></dd></dl></li></ul></div>')

    def test_jra_same_frame_payout_and_legacy_raw_reparse_remain_distinct(self):
        body = self.jra_frame_source()
        raw = body.encode('utf-8')
        with tempfile.TemporaryDirectory() as directory, patch('fetch_official_result.read_jra', return_value=(JRA_URL, raw, body)):
            modern = fetch(JRA_URL, raw_dir=directory)
            self.assertEqual(modern['normalization_version'], 2)
            self.assertEqual(modern['finishers'][0]['frame_no'], 1)
            self.assertEqual(modern['payouts'][-1], {'type': 'FRAME', 'frame_nos': [1, 1], 'payout_per_100_yen': 600})
            self.assertTrue(verify_source_snapshot(modern))
            race, finishers, payouts = parse_jra(html.fromstring(body), jra_identity(JRA_URL, result=True), include_frames=False)
            legacy = result_record(race, finishers, payouts, JRA_URL, raw, modern['observed_at'], normalization_version=1)
            legacy['source_snapshot'] = modern['source_snapshot']
            original = json.dumps(legacy)
            self.assertTrue(verify_source_snapshot(legacy))
            self.assertEqual(json.dumps(legacy), original)
            self.assertNotIn('FRAME', legacy['complete_payout_types'])
            self.assertNotIn('frame_no', legacy['finishers'][0])
            self.assertEqual(legacy['source_sha256'], modern['source_sha256'])

    def test_nar_frame_quinella_is_never_read_as_horse_quinella(self):
        before, after = NAR.rsplit('</tbody></table></div>', 1)
        body = before + '<tr><td class="title">枠連複</td><td>2-4</td><td class="refundMoney">500円</td></tr></tbody></table></div>' + after
        race, finishers, payouts = parse_nar(html.fromstring(body), nar_identity(NAR_URL, result=True))
        result = result_record(race, finishers, payouts, NAR_URL, body.encode(), '2026-11-13T08:00:00Z')
        self.assertEqual(result['payouts'][-1], {'type': 'FRAME', 'frame_nos': [2, 4], 'payout_per_100_yen': 500})
        self.assertEqual([h['frame_no'] for h in result['finishers']], [2, 4])

    def test_duplicate_or_unavailable_same_frame_payouts_fail(self):
        body = self.jra_frame_source()
        race, finishers, payouts = parse_jra(html.fromstring(body), jra_identity(JRA_URL, result=True))
        with self.assertRaisesRegex(ValueError, 'duplicate equivalent'):
            result_record(race, finishers, payouts + [payouts[-1]], JRA_URL, body.encode(), '2026-11-08T08:00:00Z')
        finishers[1]['frame_no'] = 2
        with self.assertRaisesRegex(ValueError, 'unavailable starting frame'):
            result_record(race, finishers, payouts, JRA_URL, body.encode(), '2026-11-08T08:00:00Z')
