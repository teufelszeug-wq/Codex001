from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_forecast_batch import prepare, run, read_json, target

ROSTER = read_json(Path(__file__).resolve().parents[2] / 'data' / 'operations' / 'forecast_roster.json')['forecasters']

def complete_forecasts():
    return [{'name': person['name'], 'execution_id': f"run-{i}", 'tickets': []}
            for i, person in enumerate(ROSTER)]


class BatchForecastTests(unittest.TestCase):
    def test_nar_target_forwards_explicit_raw_directory(self):
        url = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
               'k_babaCode=31&k_raceDate=2030%2F11%2F14&k_raceNo=4')
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.fetch_nar', return_value={'card': True}) as fetch:
            raw_directory = Path(tmp)
            race_id, load = target(url, raw_dir=raw_directory)
            self.assertEqual(race_id, '20301114-NAR-KOCHI-04')
            self.assertEqual(load(), {'card': True})
            fetch.assert_called_once_with(url, raw_dir=raw_directory)

    def test_nar_target_keeps_legacy_url_only_fetcher_compatible(self):
        url = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
               'k_babaCode=32&k_raceDate=2030%2F11%2F14&k_raceNo=4')
        calls = []
        def old_fetch(source_url):
            calls.append(source_url)
            return {'legacy': True}
        with patch('run_forecast_batch.fetch_nar', side_effect=old_fetch):
            race_id, load = target(url, raw_dir=None)
            self.assertEqual(race_id, '20301114-NAR-SAGA-04')
            self.assertEqual(load(), {'legacy': True})
        self.assertEqual(calls, [url])

    def test_keeps_unframed_capture_until_numbered_card_is_available(self):
        early = {'race_id': 'TEST', 'entry_stage': 'DECLARATIONS', 'off_at': '2030-11-14T15:30:00+09:00'}
        numbered = {'race_id': 'TEST', 'off_at': early['off_at']}
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.target', side_effect=[
            ('TEST', None), ('TEST', lambda: early),
            ('TEST', None), ('TEST', lambda: early),
            ('TEST', None), ('TEST', lambda: numbered),
            ('TEST', lambda: self.fail('unexpected request for frozen card')),
        ]):
            directory = Path(tmp)
            self.assertEqual(prepare(directory, 'url'), ('TEST', early))
            self.assertEqual(prepare(directory, 'url'), ('TEST', early))
            (directory / 'TEST' / 'declarations-roundtable-v1.json').touch()
            self.assertEqual(prepare(directory, 'url'), ('TEST', numbered))
            self.assertEqual(prepare(directory, 'url'), ('TEST', numbered))

    def test_new_initial_cards_retain_raw_before_panel_and_existing_cards_do_not_fetch(self):
        import hashlib
        for authority, url, race in (
            ('NAR', 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=31&k_raceDate=2030%2F11%2F14&k_raceNo=4', '20301114-NAR-KOCHI-04'),
            ('JRA', 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-initial-source', '20301114-JRA-KYOTO-11'),
        ):
            with self.subTest(authority=authority), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                body = b'synthetic raw input only; no real forecast'
                digest = hashlib.sha256(body).hexdigest()
                fetched = []
                def select(source_url, *, raw_dir=None):
                    self.assertEqual(source_url, url)
                    def fetch():
                        self.assertEqual(raw_dir, folder / race / 'official-sources')
                        raw_dir.mkdir(parents=True, exist_ok=True)
                        path = raw_dir / (digest + '.html')
                        path.write_bytes(body)
                        fetched.append(path)
                        return {'race_id': race, 'authority': authority, 'source_sha256': digest,
                                'source_evidence': {'body_path': str(path)}}
                    return race, fetch
                with patch('run_forecast_batch.target', side_effect=select):
                    _, card = prepare(folder, url)
                    raw = Path(card['source_evidence']['body_path'])
                    self.assertEqual(hashlib.sha256(raw.read_bytes()).hexdigest(), card['source_sha256'])
                    before = (folder / race / 'racecard.json').read_bytes()
                    self.assertEqual(prepare(folder, url), (race, card))
                    self.assertEqual(len(fetched), 1)
                    self.assertEqual((folder / race / 'racecard.json').read_bytes(), before)

    def test_initial_capture_cannot_change_the_selected_race(self):
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.target', side_effect=[
            ('ORIGINAL', None), ('OTHER', lambda: self.fail('mismatched capture must not fetch')),
        ]):
            with self.assertRaisesRegex(ValueError, 'capture race identity changed'):
                prepare(Path(tmp), 'synthetic-url')

    def test_rejects_successful_command_without_forecasts(self):
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}, {}, {}]}
        response = '{"phase":"FINAL","publication_window":"PRE_DAY","runners":3,"forecasts":[],"roundtable":null,"saved_at":"2026-01-01T00:00:00Z"}'
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = response
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 0)
        self.assertEqual(report['races'], [])
        self.assertEqual(report['errors'][0]['race_id'], 'TEST')
        self.assertIn('no forecaster records', report['errors'][0]['error'])

    def test_batches_in_off_time_order_and_keeps_successes_on_input_failure(self):
        def prepared(_, url):
            if url == 'broken':
                raise ValueError('missing official identity')
            return url, {'race_name': url, 'off_at': '2030-11-14T' + ('06:30:00Z' if url == 'late' else '15:15:00+09:00'), 'runners': [{}, {}, {}]}
        import json
        response = json.dumps({'phase': 'FINAL', 'publication_window': 'PRE_DAY', 'runners': 3,
                               'race_id': 'early', 'forecasts': complete_forecasts(),
                               'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'})
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', side_effect=prepared), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.side_effect = [
                type('Result', (), {'returncode': 0, 'stdout': response})(),
                type('Result', (), {'returncode': 0, 'stdout': json.dumps({**json.loads(response), 'race_id': 'late'})})(),
            ]
            report = run(Path(tmp), ['late', 'broken', 'early'])
        self.assertEqual([row['race_id'] for row in report['races']], ['early', 'late'])
        self.assertEqual(report['finalized'], 2)
        self.assertEqual([row['model_backend'] for row in report['races']], ['unverified', 'unverified'])
        self.assertEqual(report['model_backend_counts'], {'unverified': 2})
        self.assertEqual(report['external_model_races'], 0)
        self.assertEqual(report['local_or_unverified_races'], 2)
        self.assertEqual(report['errors'], [{'source': 'broken', 'error': 'missing official identity'}])

    def test_rejects_mismatched_race_id_and_post_start_timestamp(self):
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        base = {'race_id': 'WRONG', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                'runners': 1, 'forecasts': [{'execution_id': 'run-1', 'tickets': []}],
                'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'}
        import json
        for record, expected in [(base, 'race_id mismatch'),
                                 ({**base, 'race_id': 'TEST', 'saved_at': '2030-11-14T07:00:00Z'}, 'not saved before')]:
            with self.subTest(expected=expected), TemporaryDirectory() as tmp, \
                    patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                    patch('run_forecast_batch.subprocess.run') as command:
                command.return_value.returncode = 0
                command.return_value.stdout = json.dumps(record)
                report = run(Path(tmp), ['official-url'])
                self.assertEqual(report['finalized'], 0)
                self.assertIn(expected, report['errors'][0]['error'])

    def test_rejects_future_saved_at_and_wrong_phase(self):
        import json
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        future = (now + timedelta(hours=1)).isoformat()
        off = (now + timedelta(days=2)).isoformat()
        past = (now - timedelta(hours=1)).isoformat()
        card = {'race_name': 'test', 'off_at': off, 'runners': [{}]}
        base = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                'runners': 1, 'forecasts': [{'execution_id': 'run-1', 'tickets': []}],
                'roundtable': None}
        for record, expected in [
            ({**base, 'saved_at': future}, 'saved_at is in the future'),
            ({**base, 'saved_at': past, 'phase': 'DECLARATIONS'}, 'phase does not match')
        ]:
            with self.subTest(expected=expected), TemporaryDirectory() as tmp, \
                    patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                    patch('run_forecast_batch.subprocess.run') as command:
                command.return_value.returncode = 0
                command.return_value.stdout = json.dumps(record)
                report = run(Path(tmp), ['official-url'])
                self.assertEqual(report['finalized'], 0)
                self.assertIn(expected, report['errors'][0]['error'])

    def test_malformed_ticket_list_is_reported_without_aborting_batch(self):
        import json
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        record = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                  'runners': 1, 'forecasts': [{'execution_id': 'run-1'}],
                  'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'}
        with TemporaryDirectory() as tmp, \
                patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = json.dumps(record)
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 0)
        self.assertEqual(report['races'], [])
        self.assertIn('missing tickets list', report['errors'][0]['error'])

    def test_incomplete_roster_cannot_be_counted_as_finalized(self):
        import json
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        record = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                  'runners': 1, 'forecasts': complete_forecasts()[:-1],
                  'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'}
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = json.dumps(record)
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 0)
        self.assertIn('incomplete forecaster roster', report['errors'][0]['error'])

    def test_malformed_forecaster_record_is_reported_without_aborting_batch(self):
        import json
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        record = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                  'runners': 1, 'forecasts': [None],
                  'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'}
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = json.dumps(record)
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 0)
        self.assertEqual(report['races'], [])
        self.assertIn('malformed forecaster record', report['errors'][0]['error'])

    def test_final_count_rejects_non_pre_day_edition(self):
        import json
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        record = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'RACE_DAY',
                  'runners': 1, 'forecasts': complete_forecasts(),
                  'roundtable': None, 'saved_at': '2026-01-01T00:00:00Z'}
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = json.dumps(record)
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 0)
        self.assertEqual(report['races'], [])
        self.assertIn('not a PRE_DAY edition', report['errors'][0]['error'])

    def test_pre_day_requires_actual_prior_race_local_date(self):
        import json
        from run_forecast_batch import validate_panel_output
        card = {'off_at': '2026-01-01T15:15:00+09:00', 'runners': [{}]}
        base = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                'runners': 1, 'forecasts': complete_forecasts(),
                'saved_at': '2026-01-01T00:00:00Z'}
        with self.assertRaisesRegex(ValueError, 'not before race-local calendar day'):
            validate_panel_output(base, 'TEST', card, 'FINAL')
        prior = {**base, 'saved_at': '2025-12-31T14:59:00Z'}
        validate_panel_output(prior, 'TEST', card, 'FINAL')

    def test_pre_day_uses_japan_date_when_off_at_is_utc(self):
        from run_forecast_batch import validate_panel_output
        card = {'off_at': '2026-01-02T06:15:00Z', 'runners': [{}]}
        base = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                'runners': 1, 'forecasts': complete_forecasts()}
        # Jan 1 at 15:30 UTC is already Jan 2 in Japan.
        with self.assertRaisesRegex(ValueError, 'not before race-local calendar day'):
            validate_panel_output({**base, 'saved_at': '2026-01-01T15:30:00Z'}, 'TEST', card, 'FINAL')
        # A genuinely previous-day save must still pass.
        validate_panel_output({**base, 'saved_at': '2025-12-31T14:30:00Z'}, 'TEST', card, 'FINAL')

    def test_same_day_first_final_is_retained_with_explicit_honest_window(self):
        from run_forecast_batch import validate_panel_output
        card = {'off_at': '2026-01-02T06:15:00Z', 'runners': [{}]}
        base = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'RACE_DAY_PRE',
                'runners': 1, 'forecasts': complete_forecasts(), 'saved_at': '2026-01-02T00:00:00Z'}
        validate_panel_output(base, 'TEST', card, 'FINAL')
        with self.assertRaisesRegex(ValueError, 'not on race-local calendar day'):
            validate_panel_output({**base, 'saved_at': '2025-12-31T14:30:00Z'}, 'TEST', card, 'FINAL')

    def test_forecaster_ids_cannot_be_swapped_between_names(self):
        from run_forecast_batch import validate_panel_output
        card = {'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        forecasts = [{**row, 'forecaster_id': agent['id']}
                     for row, agent in zip(complete_forecasts(), ROSTER)]
        record = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                  'runners': 1, 'forecasts': forecasts, 'saved_at': '2026-01-01T00:00:00Z'}
        validate_panel_output(record, 'TEST', card, 'FINAL')
        swapped = [dict(row) for row in forecasts]
        swapped[0]['forecaster_id'], swapped[1]['forecaster_id'] = (
            swapped[1]['forecaster_id'], swapped[0]['forecaster_id'])
        with self.assertRaisesRegex(ValueError, 'forecaster ID/name mismatch'):
            validate_panel_output({**record, 'forecasts': swapped}, 'TEST', card, 'FINAL')

    def test_malformed_backend_is_unverified_not_a_batch_crash(self):
        import json
        card = {'race_name': 'test', 'off_at': '2030-11-14T15:15:00+09:00', 'runners': [{}]}
        response = {'race_id': 'TEST', 'phase': 'FINAL', 'publication_window': 'PRE_DAY',
                    'runners': 1, 'forecasts': complete_forecasts(), 'roundtable': None,
                    'saved_at': '2026-01-01T00:00:00Z', 'model_backend': None}
        with TemporaryDirectory() as tmp, patch('run_forecast_batch.prepare', return_value=('TEST', card)), \
                patch('run_forecast_batch.subprocess.run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = json.dumps(response)
            report = run(Path(tmp), ['official-url'])
        self.assertEqual(report['finalized'], 1)
        self.assertEqual(report['model_backend_counts'], {'unverified': 1})
        self.assertEqual(report['external_model_races'], 0)
        self.assertEqual(report['errors'], [])
