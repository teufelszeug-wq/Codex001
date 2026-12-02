from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from unittest.mock import patch

from lxml import html

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from discover_official_races import jra_links, nar_racecard_links
from run_race_day import export_history, race_day_changes, restore_history, refresh_one, settle_one
from run_forecast_batch import validate_panel_output


class RaceDayTests(unittest.TestCase):
    def test_unpublished_official_result_is_saved_as_pending_without_settlement_or_learning(self):
        race = '20261113-NAR-SONODA-11'
        url = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RaceMarkTable?'
               'k_babaCode=27&k_raceDate=2026%2F11%2F13&k_raceNo=11')
        raw = ('<html><head><title>エラー</title></head><body>'
               '<p>ご指定のレース成績の情報がありません</p></body></html>').encode('utf-8')
        forecast = {'race_id': race, 'version': 2, 'source_refs': [], 'content_sha256': 'a' * 64,
                    'metadata': {'phase': 'FINAL'}, 'off_at': '2026-11-13T15:00:00+09:00'}
        with TemporaryDirectory() as temp:
            history = Path(temp)
            directory = history / race
            directory.mkdir()
            original = directory / 'v2.json'
            original.write_text(json.dumps(forecast), encoding='utf-8')
            original_bytes = original.read_bytes()
            with patch('fetch_official_result.build_opener') as opener, \
                 patch('run_race_day.subprocess.run') as settle, \
                 patch('run_race_day.ingest_feedback') as feedback:
                response = opener.return_value.open.return_value.__enter__.return_value
                response.geturl.return_value = url
                response.read.return_value = raw
                row = settle_one(directory, forecast, url)
            self.assertEqual((row['race_id'], row['version'], row['status']),
                             (race, 2, 'PENDING_OFFICIAL_RESULT'))
            pending_path = directory / row['pending_file']
            self.assertTrue(pending_path.is_file())
            pending = json.loads(pending_path.read_text(encoding='utf-8'))
            self.assertEqual(pending['race_id'], race)
            self.assertEqual(pending['forecast_sha256'], forecast['content_sha256'])
            self.assertEqual(pending['forecast_version'], 2)
            self.assertFalse(pending['settlement_created'])
            self.assertFalse(pending['learning_feedback_created'])
            snapshot = pending['source_snapshot']
            self.assertEqual(Path(snapshot['raw_path']).read_bytes(), raw)
            self.assertEqual(snapshot['sha256'], sha256(raw).hexdigest())
            self.assertEqual(snapshot['official_url'], url)
            metadata = json.loads(Path(snapshot['metadata_path']).read_text(encoding='utf-8'))
            self.assertEqual(metadata, {key: value for key, value in snapshot.items() if key != 'metadata_path'})
            self.assertEqual(original.read_bytes(), original_bytes)
            self.assertEqual(sorted(path.name for path in directory.glob('v*.json')), ['v2.json'])
            self.assertEqual(list(directory.glob('official-result-*.json')), [pending_path])
            self.assertFalse((directory / 'official-result.json').exists())
            for pattern in ('settlement*.json', 'post-race-review*.json', 'learning-feedback*.json'):
                self.assertEqual(list(directory.glob(pattern)), [])
            self.assertFalse((history / 'learning.sqlite').exists())
            settle.assert_not_called()
            feedback.assert_not_called()

    def test_unknown_official_result_parse_error_is_not_classified_as_pending(self):
        forecast = {'race_id': '20261113-NAR-SONODA-11', 'version': 2}
        with TemporaryDirectory() as temp, \
             patch('run_race_day._load_result', side_effect=ValueError('official NAR result header required')):
            directory = Path(temp) / forecast['race_id']
            directory.mkdir()
            with self.assertRaisesRegex(ValueError, 'header required'):
                settle_one(directory, forecast, 'synthetic-official-url')
            self.assertEqual(list(directory.iterdir()), [])

    def test_refresh_retains_old_articles_and_partial_observations_and_fetches_current_track(self):
        import json
        race = '20301129-JRA-TOKYO-12'
        runner = {'horse_no': 1, 'horse_name': '架空馬', 'status': 'DECLARED', 'jockey_name': '架空騎手', 'win_odds': 7.5}
        old_card = {'race_id': race, 'runners': [runner], 'supplementary_facts': {'fixture': 'prior original'}}
        card = {'race_id': race, 'authority': 'JRA', 'race_date': '2030-11-29', 'venue': '東京',
                'off_at': '2030-11-29T15:40:00+09:00', 'runners': [{**runner, 'win_odds': 8}]}
        previous = {'version': 2, 'runners': [runner], 'off_at': card['off_at'], 'metadata': {
            'win_odds': {'1': 7.5}, 'model_backend': 'local_program',
            'unscored_video_observations': [{'horse_no': 1, 'fixture': 'previously observed sample'}]}}
        for unavailable in (False, True):
            with self.subTest(unavailable=unavailable), TemporaryDirectory() as temp:
                history = Path(temp); directory = history / race; directory.mkdir()
                original = directory / 'racecard.json'
                original.write_text(json.dumps(old_card))
                before = original.read_bytes()
                track = {'race_id': race, 'status': 'PARTIAL', 'cushion': {
                    'status': 'AVAILABLE', 'measured_at': '2030-11-29T07:00:00+09:00', 'turf_value': 9.5}}
                with patch('run_race_day.target', return_value=(race, lambda: card)), \
                     patch('run_race_day.fetch_track_observations', side_effect=OSError('synthetic offline') if unavailable else None, return_value=track), \
                     patch('run_race_day.run_panel', return_value={'version': 3, 'saved_at': '2030-11-29T09:00:00+09:00', 'changes': {'fixture': True}}) as panel, \
                     patch('run_race_day.validate_panel_output'):
                    result = refresh_one(history, directory, previous, 'synthetic-official-url')
                saved = json.loads((directory / 'racecard-v3.json').read_text())
                assert result['status'] == 'UPDATED'
                assert original.read_bytes() == before
                assert saved['supplementary_facts'] == old_card['supplementary_facts']
                assert saved['video_observations'] == previous['metadata']['unscored_video_observations']
                assert panel.call_args.args[2] == 'specialists'
                if unavailable:
                    assert (directory / 'track-observations-unavailable-v3.json').is_file()
                    assert 'official_track_observations' not in saved
                else:
                    assert saved['official_track_observations'] == track

    def test_jra_catalog_uses_official_navigation(self):
        page = html.fromstring("""
          <div id="contentsBody">
          <a href="/JRADB/accessD.html?CNAME=pw01dde0108202605041120261115/4C">11R</a>
          <a href="#" onclick="return doAction('/JRADB/accessD.html', 'pw01drl00052026050420261115/BD');">メニュー</a>
          <a href="https://example.test/JRADB/accessD.html?CNAME=pw01dde0108202605041020261115/97">外部</a>
          </div>
        """)
        self.assertEqual([key for key, _, _ in jra_links(page)],
                         [('20261115', 'KYOTO', 11), ('20261115', None, None)])

    def test_nar_does_not_count_the_runner_change_table_as_a_race(self):
        page = html.fromstring("""
          <div><section class="raceTable"><table><tbody>
            <tr><th colspan="13">2026年11月15日（日） 高知競馬 当日メニュー</th></tr>
            <tr class="data"><td>1R</td><td>14:55</td><td></td><td></td>
            <td><a href="/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=31&amp;k_raceDate=2026%2F11%2F15&amp;k_raceNo=1">架空</a></td>
            <td></td><td></td><td></td><td></td><td></td></tr>
            <tr class="data"><td>1R</td><td>2</td><td>架空馬</td><td>騎手変更</td><td>疾病</td><td>変更前→変更後</td></tr>
          </tbody></table></section></div>
        """)
        self.assertEqual(list(nar_racecard_links(page, date(2026, 11, 15), 31)), ['20261115-NAR-KOCHI-01'])

    def test_refresh_only_for_a_material_change(self):
        horse = {'horse_no': 1, 'horse_name': '架空馬', 'status': 'DECLARED', 'jockey_name': '架空騎手', 'win_odds': 7.5}
        previous = {'runners': [horse], 'metadata': {'win_odds': {'1': 7.5}},
                    'off_at': '2026-11-15T15:40:00+09:00'}
        card = {'runners': [horse], 'off_at': '2026-11-15T06:40:00Z'}
        self.assertFalse(race_day_changes(previous, card))
        self.assertFalse(race_day_changes(previous, {**card, 'runners': [{**horse, 'win_odds': None}]}))
        self.assertTrue(race_day_changes(previous, {**card, 'runners': [{**horse, 'win_odds': 7.6}]}))
        self.assertTrue(race_day_changes(previous, {**card, 'runners': [{**horse, 'status': 'SCRATCHED'}]}))
        self.assertTrue(race_day_changes(previous, {**card, 'runners': [{**horse, 'body_weight': 480}]}))

    def test_batch_completion_counts_active_runners(self):
        card = {'runners': [{'status': 'DECLARED'}, {'status': 'SCRATCHED'}],
                'off_at': '2020-11-15T15:40:00+09:00'}
        roster_path = Path(__file__).resolve().parents[2] / 'data' / 'operations' / 'forecast_roster.json'
        from run_forecast_batch import read_json
        roster = read_json(roster_path)['forecasters']
        forecasts = [{'name': person['name'], 'execution_id': f'id-{index}', 'tickets': []}
                     for index, person in enumerate(roster)]
        value = {'race_id': '20261115-JRA-KYOTO-11', 'runners': 1, 'phase': 'FINAL',
                 'saved_at': '2020-11-14T12:00:00Z', 'publication_window': 'PRE_DAY', 'forecasts': forecasts}
        validate_panel_output(value, value['race_id'], card, 'FINAL')
        with self.assertRaisesRegex(ValueError, 'runner count'):
            validate_panel_output({**value, 'runners': 2}, value['race_id'], card, 'FINAL')

    def test_archive_round_trip_preserves_bytes_and_refuses_a_conflict(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            history = root / 'history'
            verified = '20261115-JRA-KYOTO-11/v2.json'
            (history / verified).parent.mkdir(parents=True)
            (history / verified).write_bytes(b'{ "forecast":1 }\n')
            checkpoint = Path('20261115-JRA-KYOTO-11/executions') / ('a' * 64) / 'HONSHI.json'
            (history / checkpoint).parent.mkdir(parents=True)
            (history / checkpoint).write_bytes(b'{ "record":"retained-provider-response" }\n')
            archive = root / 'run.zip'
            export_history(history, archive, {'phase': 'FINAL'})
            restored = root / 'restored'
            restored.mkdir()
            restore_history(restored, archive)
            self.assertEqual((restored / verified).read_bytes(), (history / verified).read_bytes())
            self.assertEqual((restored / checkpoint).read_bytes(), (history / checkpoint).read_bytes())
            restore_history(restored, archive)
            conflict = root / 'other.zip'
            with ZipFile(conflict, 'w') as package:
                package.writestr('../outside/v2.json', '{}')
                package.writestr(verified, b'{}')
            with self.assertRaisesRegex(ValueError, 'disagrees'):
                restore_history(restored, conflict)
            self.assertFalse((root / 'outside').exists())
            self.assertEqual((restored / verified).read_bytes(), (history / verified).read_bytes())
