"""Synthetic beta routing/action checks, never live forecasts or purchases."""
from contextlib import closing
from datetime import datetime
from email.message import Message
from html import escape
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from prism_beta.app import BetaApp, make_server, today


class Actions(unittest.TestCase):
    def test_checkout_launcher_and_package_import_with_scripts_first(self):
        root = Path(__file__).resolve().parents[2]
        env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1',
               'PYTHONPATH': os.pathsep.join(str(root / part) for part in ['scripts', 'src', '.'])}
        for args in [
            ['-c', 'from prism_beta.app import VERSION; print(VERSION)'],
            [str(root / 'scripts' / 'run_prism_beta.py'), '--version'],
        ]:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, '-B', *args], env=env,
                                        cwd=root.parent, text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('0.1.0b12', result.stdout)

    def app(self, free=15_000_000, allow=True):
        app = BetaApp.__new__(BetaApp)
        app.allow_run = allow; app.jobs = {}; app.last_job = None
        app.lock = threading.RLock(); app.refresh = Mock()
        app.paths = {'history': Path('/SYNTHETIC/history')}
        app.policy = {'reserve_bytes': 20_000_000, 'new_forecast_bytes': 20_000_000}
        app.csrf = 'synthetic-token'
        return app

    def test_capacity_refuses_before_thread_or_official_fetch(self):
        app = self.app()
        with patch('prism_beta.app.shutil.disk_usage', return_value=SimpleNamespace(free=15_000_000)), patch('prism_beta.app.threading.Thread') as thread:
            result = app.submit('2030-11-15', 'forecast')
        self.assertEqual(result['status'], 'DEFERRED_INSUFFICIENT_STORAGE')
        self.assertFalse(result['summary']['official_fetch_started'])
        self.assertEqual(result['summary']['required_free_bytes'], 40_000_000)
        thread.assert_not_called()

    def test_settlement_is_not_globally_blocked_by_forecast_capacity(self):
        app = self.app()
        with patch('prism_beta.app.shutil.disk_usage', return_value=SimpleNamespace(free=15_000_000)), patch('prism_beta.app.threading.Thread') as thread:
            self.assertEqual(app.submit('2030-11-15', 'settle')['status'], 'RUNNING')
        thread.return_value.start.assert_called_once()

    def test_low_capacity_combined_work_delegates_all_and_preserves_incomplete(self):
        app = self.app()
        app.config = {'schema': 'SYNTHETIC'}
        app.config_path = Path('/SYNTHETIC/config')
        report = {'preflight': {'readiness': 'READY'}, 'forecast_execution': {'status': 'NOT_REQUESTED'}}

        def controlled_common_work(value):
            value['forecast_execution'].update(status='INCOMPLETE', returncode=1, storage_deferred_count=2)

        def controlled_thread(*, target, args, daemon):
            self.assertTrue(daemon)
            return SimpleNamespace(start=lambda: target(*args))

        app.runtime = SimpleNamespace(preflight=Mock(return_value=report),
                                      execute_report=Mock(side_effect=controlled_common_work))
        with patch('prism_beta.app.shutil.disk_usage', return_value=SimpleNamespace(free=15_000_000)), \
                patch('prism_beta.app.threading.Thread', side_effect=controlled_thread) as thread:
            result = app.submit('2030-11-15', 'all')

        thread.assert_called_once()
        app.runtime.preflight.assert_called_once_with(app.config, app.config_path, execute=True,
                                                      dates=['2030-11-15'], mode='all')
        app.runtime.execute_report.assert_called_once_with(report)
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['summary']['forecast_execution'], 'INCOMPLETE')
        self.assertEqual(result['summary']['returncode'], 1)
        self.assertEqual(result['summary']['storage_deferred_count'], 2)
        self.assertFalse(result['summary']['production_certified'])
        self.assertNotIn('settlement_success', result['summary'])
        self.assertEqual(app.public_job(result['id'])['status'], 'INCOMPLETE')

    def test_explicit_readonly_cannot_invoke_runtime(self):
        app = self.app(allow=False)
        with self.assertRaises(PermissionError): app.submit('2030-11-15', 'forecast')
        app.refresh.assert_not_called()

    def test_invalid_mode_or_date_cannot_invoke_runtime(self):
        for day, mode in [('2030-02-30', 'forecast'), ('2030-1-1', 'forecast'), ('2030-11-15', 'shell')]:
            app = self.app()
            with self.assertRaises(ValueError): app.submit(day, mode)
            self.assertFalse(app.jobs)

    def test_competing_beta_job_stays_busy(self):
        app = self.app(); app.jobs['existing'] = {'status': 'RUNNING'}
        with self.assertRaises(BlockingIOError): app.submit('2030-11-15', 'forecast')
        app.refresh.assert_not_called()

    def test_public_job_never_exposes_worker_private_report(self):
        app = self.app(); app.jobs['x'] = {'id': 'x', 'status': 'FAILED', '_private_report': {'stdout': 'PRIVATE'}}
        self.assertEqual(app.public_job('x'), {'id': 'x', 'status': 'FAILED'})
        app.last_job = app.jobs['x']
        with patch('prism_beta.app.shutil.disk_usage', return_value=SimpleNamespace(free=15_000_000)):
            self.assertNotIn('PRIVATE', json.dumps(app.status()))

    def test_status_snapshot_serializes_with_job_writer_and_filters_private_fields(self):
        app = self.app()
        reader_paused = threading.Event()
        resume_reader = threading.Event()
        writer_attempted = threading.Event()
        writer_mutated = threading.Event()
        observed, errors = {}, {}

        class PausedJob(dict):
            def items(self):
                iterator = iter(super().items())
                first = next(iterator)
                if not reader_paused.is_set():
                    reader_paused.set()
                    if not resume_reader.wait(5):
                        raise AssertionError('status reader was not released')
                yield first
                yield from iterator

        class ObservedRLock:
            def __init__(self):
                self.lock = threading.RLock()

            def __enter__(self):
                if threading.current_thread() is writer:
                    acquired = self.lock.acquire(blocking=False)
                    observed['writer_waited_for_reader'] = not acquired
                    writer_attempted.set()
                    if not acquired:
                        self.lock.acquire()
                else:
                    self.lock.acquire()
                return self

            def __exit__(self, *_):
                self.lock.release()

        app.lock = ObservedRLock()
        app.last_job = PausedJob(id='SYNTHETIC-job', status='RUNNING', summary={})

        def read_status():
            try:
                observed['initial'] = app.status()
            except Exception as error:
                errors['reader'] = type(error).__name__

        def write_job():
            try:
                with app.lock:
                    app.last_job.update(status='INCOMPLETE', summary={'forecast_execution': 'INCOMPLETE'})
                    app.last_job['_private_report'] = {'stdout': 'SYNTHETIC_PRIVATE_REPORT'}
                    writer_mutated.set()
            except Exception as error:
                errors['writer'] = type(error).__name__

        reader = threading.Thread(target=read_status)
        writer = threading.Thread(target=write_job)
        with patch('prism_beta.app.shutil.disk_usage', return_value=SimpleNamespace(free=15_000_000)):
            reader.start()
            try:
                self.assertTrue(reader_paused.wait(5), 'status did not reach the controlled iterator')
                writer.start()
                self.assertTrue(writer_attempted.wait(5), 'writer did not attempt the shared lock')
                self.assertTrue(observed.get('writer_waited_for_reader'))
                self.assertFalse(writer_mutated.is_set())
            finally:
                resume_reader.set()
                reader.join(5)
                if writer.ident is not None:
                    writer.join(5)
            self.assertFalse(reader.is_alive())
            self.assertFalse(writer.is_alive())
            self.assertFalse(errors)
            self.assertTrue(writer_mutated.is_set())
            self.assertEqual(observed['initial']['job']['status'], 'RUNNING')
            self.assertEqual(observed['initial']['job']['summary'], {})
            final = app.status()
        self.assertEqual(final['job']['status'], 'INCOMPLETE')
        self.assertEqual(final['job']['summary'], {'forecast_execution': 'INCOMPLETE'})
        self.assertNotIn('_private_report', final['job'])
        self.assertNotIn('SYNTHETIC_PRIVATE_REPORT', json.dumps(observed['initial']))
        self.assertNotIn('SYNTHETIC_PRIVATE_REPORT', json.dumps(final))

    def test_worker_uses_common_preflight_explicit_date_and_mode(self):
        app = self.app(); app.config = {'schema': 'SYNTHETIC'}; app.config_path = Path('/SYNTHETIC/config')
        report = {'preflight': {'readiness': 'READY'}, 'forecast_execution': {'status': 'INCOMPLETE', 'returncode': 1, 'storage_deferred_count': 2}}
        app.runtime = SimpleNamespace(preflight=Mock(return_value=report), execute_report=Mock())
        job = {'date': '2030-11-15', 'mode': 'forecast'}; app._execute(job)
        self.assertEqual(job['status'], 'INCOMPLETE'); self.assertEqual(job['summary']['storage_deferred_count'], 2)
        app.runtime.preflight.assert_called_once_with(app.config, app.config_path, execute=True, dates=['2030-11-15'], mode='forecast')
        app.runtime.execute_report.assert_called_once_with(report)
        datetime.fromisoformat(job['finished_at'])


class Routes(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(paths={'history': Path('/SYNTHETIC/history'), 'papers': Path('/SYNTHETIC/papers')}, csrf='synthetic-token',
            status=lambda: {'date': today(), 'beta_version': '0.1.0b8', 'preflight': 'READY', 'free_bytes': 15_000_000,
                            'required_free_bytes': 40_000_000, 'storage_admitted': False, 'allow_run': True,
                            'csrf': 'synthetic-token', 'job': None, 'production_certified': False},
            submit=Mock(return_value={'id': 'synthetic-job'}))
        self.server = make_server(self.app, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown)

    def request(self, method, path, data=None, **headers):
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request(method, path, data, headers); r=conn.getresponse(); body=r.read(); result=(r.status, dict(r.getheaders()), body); conn.close(); return result

    def assert_home_recovery_404(self, response):
        status, headers, body = response
        self.assertEqual(status, 404)
        self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
        page = body.decode('utf-8')
        self.assertIn('ページを表示できません', page)
        self.assertRegex(page, r'<a\b[^>]*\bhref="/"[^>]*>\s*レース一覧へ戻る\s*</a>')
        self.assertIn('レース一覧へ戻る', page)
        return page

    def test_saved_time_overflow_keeps_index_and_detail_http_available(self):
        race = '20301115-NAR-TEST-01'
        for stamp, expected in [
            ('2030-01-01T00:00:00Z', '2030/01/01 09:00 JST'),
            ('9999-12-31T23:59:59-12:00', '9999-12-31T23:59:59-12:00'),
            ('0001-01-01T00:00:00+14:00', '0001-01-01T00:00:00+14:00'),
            ('<script>SYNTHETIC_TIME</script>', '&lt;script&gt;SYNTHETIC_TIME&lt;/script&gt;'),
        ]:
            listing = {'races': [{'race_id': race, 'race_name': '保存一覧の本文',
                                 'off_at': stamp, 'versions': [{'version': 2}]}], 'total': 1}
            self.app.detail = Mock(return_value={'race_id': race, 'race_name': '保存詳細の本文',
                'off_at': stamp, 'selected_version': 2, 'versions': [{'version': 2}],
                'forecast': {'version': 2, 'saved_at': stamp, 'records': []}})
            with patch('prism_beta.app.list_races', return_value=listing):
                for path, title in [('/', '保存一覧の本文'), ('/race?' + urlencode({'id': race}), '保存詳細の本文')]:
                    with self.subTest(stamp=stamp, path=path):
                        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as conn:
                            conn.request('GET', path)
                            response = conn.getresponse()
                            body = response.read().decode('utf-8')
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.getheader('Content-Type'), 'text/html; charset=utf-8')
                            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                            self.assertEqual(response.getheader('Referrer-Policy'), 'same-origin')
                        self.assertIn('<time>' + expected + '</time>', body)
                        self.assertIn(title, body)
                        if '<script>' in stamp:
                            self.assertNotIn(stamp, body)
                            self.assertIn(escape(stamp), body)
        self.app.submit.assert_not_called()

    def test_saved_large_integer_detail_keeps_http_response_and_other_saved_content(self):
        race, value = '20301115-NAR-TEST-01', 10 ** 400
        for stake in (value, -value):
            with self.subTest(stake=stake):
                self.app.detail = Mock(return_value={'race_id': race, 'race_name': '保存詳細の本文',
                    'selected_version': 2, 'versions': [{'version': 2}],
                    'forecast': {'version': 2, 'records': [{'forecaster_id': 'SYNTHETIC-1',
                        'display_name': '保存担当', 'tickets': [{'type': 'WIN', 'horse_nos': [1], 'stake_yen': stake}],
                        'diagnoses': [{'horse_no': 1, 'reason': '保存全頭診断の本文'}],
                        'win_probabilities': {'1': value, '2': 0.25}}]},
                    'roundtable': {'topics': [{'title': '保存議題', 'turns': [{'name': '保存発言者',
                        'text': '末尾の保存発言'}]}]}})
                status, headers, body = self.request('GET', '/race?' + urlencode({'id': race, 'version': 2}))
                page = body.decode('utf-8')
                self.assertEqual(status, 200)
                self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
                self.assertEqual(headers['Content-Length'], str(len(body)))
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertEqual(headers['Referrer-Policy'], 'same-origin')
                self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
                self.assertIn(f'{stake:,}円', page)
                self.assertIn('参考勝率の表示範囲外・未確認（保存値：' + str(value) + '）', page)
                self.assertIn('2番 25.00%', page)
                self.assertIn('保存全頭診断の本文', page)
                self.assertIn('末尾の保存発言', page)
                self.app.detail.assert_called_once_with(race, version=2)
        self.app.submit.assert_not_called()

    def test_health_has_no_private_paths_or_action_token(self):
        status, headers, body = self.request('GET', '/health')
        self.assertEqual(status, 200); value=json.loads(body)
        self.assertFalse(value['storage_admitted']); self.assertNotIn(b'SYNTHETIC', body)
        self.assertNotIn(b'csrf', body); self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['Referrer-Policy'], 'same-origin')

    def test_host_header_refuses_remote_rebinding(self):
        self.assertEqual(self.request('GET', '/health', Host='attacker.invalid')[0], 403)

    def test_unknown_route_does_not_expose_raw_files(self):
        page = self.assert_home_recovery_404(self.request('GET', '/artifact?path=learning.sqlite'))
        self.assertNotIn('learning.sqlite', page)
        self.app.submit.assert_not_called()

    def test_unavailable_saved_version_has_safe_home_recovery(self):
        race = '20301115-NAR-TEST-01'
        private_path = '/PRIVATE/canonical-history/' + race + '/v99.json'
        self.app.detail = Mock(side_effect=ValueError(private_path))
        page = self.assert_home_recovery_404(self.request('GET', '/race?' + urlencode({'id': race, 'version': 99})))
        self.assertIn('レースと版を選び直してください', page)
        self.assertNotIn(private_path, page)
        self.assertNotIn('ValueError', page)
        self.app.detail.assert_called_once_with(race, version=99)
        self.app.submit.assert_not_called()

    def test_rejected_paper_asset_has_safe_home_recovery_without_download(self):
        private_path = '/PRIVATE/papers/private-evidence.pdf'
        with patch('prism_beta.app.resolve_asset', side_effect=ValueError(private_path)) as resolve:
            page = self.assert_home_recovery_404(self.request('GET', '/asset?' + urlencode({
                'token': 'rejected-token', 'path': 'learning.sqlite'})))
        resolve.assert_called_once_with(self.app.paths['papers'], 'rejected-token')
        self.assertNotIn(private_path, page)
        self.assertNotIn('learning.sqlite', page)
        self.assertNotIn('%PDF', page)
        self.app.submit.assert_not_called()

    def test_verified_asset_response_keeps_bytes_type_security_and_saved_basename(self):
        """RAM-only HTTP contract after a resolver fake; not archive admission or PDF rendering."""
        with tempfile.TemporaryDirectory(prefix='prism-beta-SYNTHETIC-assets-', dir='/dev/shm') as directory:
            folder = Path(directory) / 'private-edition'
            folder.mkdir()
            for basename, payload, mime in [
                ('PRISM_M_PAPER.pdf', b'%PDF-1.7\nSYNTHETIC exact bytes\x00\xff', 'application/pdf'),
                ('PRISM_M_PAPER_01.png', b'\x89PNG\r\n\x1a\nSYNTHETIC exact bytes\x00\xff', 'image/png'),
            ]:
                with self.subTest(basename=basename):
                    path = folder / basename
                    path.write_bytes(payload)
                    token = 'synthetic-verified-token'
                    with patch('prism_beta.app.resolve_asset', return_value=path) as resolve:
                        status, headers, body = self.request('GET', '/asset?' + urlencode({'token': token}))
                    resolve.assert_called_once_with(self.app.paths['papers'], token)
                    self.assertEqual(status, 200)
                    self.assertEqual(body, payload)
                    self.assertEqual(headers['Content-Type'], mime)
                    self.assertEqual(headers['Content-Length'], str(len(payload)))
                    self.assertEqual(headers['Cache-Control'], 'no-store')
                    self.assertEqual(headers['Referrer-Policy'], 'same-origin')
                    self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
                    self.assertEqual(headers['Content-Security-Policy'],
                        "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
                    disposition = headers.get('Content-Disposition', '')
                    message = Message()
                    message['Content-Disposition'] = disposition
                    self.assertEqual(message.get_content_disposition(), 'inline')
                    self.assertEqual(message.get_filename(), basename)
                    self.assertNotIn(token, disposition)
                    self.assertNotIn(directory, disposition)
                    self.assertNotIn('private-edition', disposition)
        self.app.submit.assert_not_called()

    def test_verified_asset_filename_encodes_unicode_quotes_and_crlf_without_header_injection(self):
        """Exercise filename transport through real HTTP using only a fake-resolved RAM asset."""
        basename = '競馬 "原本\';%\r\nX-Injected: yes.pdf'
        payload = b'%PDF-1.7\nSYNTHETIC filename transport\n'
        with tempfile.TemporaryDirectory(prefix='prism-beta-SYNTHETIC-name-', dir='/dev/shm') as directory:
            path = Path(directory) / basename
            path.write_bytes(payload)
            with patch('prism_beta.app.resolve_asset', return_value=path) as resolve:
                status, headers, body = self.request('GET', '/asset?token=synthetic-name-token')
        resolve.assert_called_once_with(self.app.paths['papers'], 'synthetic-name-token')
        self.assertEqual(status, 200)
        self.assertEqual(body, payload)
        self.assertNotIn('X-Injected', headers)
        disposition = headers.get('Content-Disposition', '')
        self.assertTrue(disposition.startswith("inline; filename*=UTF-8''"))
        self.assertTrue(disposition.isascii())
        for unsafe in ('\r', '\n', '"'):
            self.assertNotIn(unsafe, disposition)
        for encoded in ('%0D%0A', '%22', '%27', '%25'):
            self.assertIn(encoded, disposition)
        message = Message()
        message['Content-Disposition'] = disposition
        self.assertEqual(message.get_filename(), basename)
        self.assertNotIn(directory, disposition)
        self.assertNotIn('synthetic-name-token', disposition)
        self.app.submit.assert_not_called()

    def test_asset_filename_is_absent_for_rejected_asset_host_and_health(self):
        private_basename = 'private-evidence.pdf'
        with patch('prism_beta.app.resolve_asset', side_effect=ValueError('/PRIVATE/' + private_basename)) as resolve:
            rejected = self.request('GET', '/asset?token=rejected-token')
        resolve.assert_called_once_with(self.app.paths['papers'], 'rejected-token')
        with patch('prism_beta.app.resolve_asset') as resolve:
            refused = self.request('GET', '/asset?token=host-token', Host='attacker.invalid')
            health = self.request('GET', '/health')
        resolve.assert_not_called()
        for response, expected in [(rejected, 404), (refused, 403), (health, 200)]:
            with self.subTest(status=expected):
                status, headers, body = response
                self.assertEqual(status, expected)
                self.assertNotIn('Content-Disposition', headers)
                self.assertNotIn(private_basename.encode(), body)
                self.assertNotIn(private_basename, str(headers))
        self.app.submit.assert_not_called()

    def test_valid_local_post_redirects_to_job(self):
        data=urlencode({'csrf':'synthetic-token','date':'2030-11-15','mode':'forecast'})
        status, headers, _=self.request('POST','/run',data, **{'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status,303); self.assertEqual(headers['Location'],'/job?id=synthetic-job')
        self.app.submit.assert_called_once_with('2030-11-15','forecast')

    def test_explicit_self_origin_and_valid_token_start_local_action(self):
        data=urlencode({'csrf':'synthetic-token','date':'2030-11-15','mode':'forecast'})
        status, headers, _=self.request('POST','/run',data, **{
            'Content-Type':'application/x-www-form-urlencoded',
            'Origin':f'http://127.0.0.1:{self.server.server_port}'})
        self.assertEqual(status,303); self.assertEqual(headers['Location'],'/job?id=synthetic-job')
        self.app.submit.assert_called_once_with('2030-11-15','forecast')

    def test_null_origin_with_valid_token_does_not_start_action(self):
        data=urlencode({'csrf':'synthetic-token','date':'2030-11-15','mode':'forecast'})
        status, _, body=self.request('POST','/run',data, **{
            'Content-Type':'application/x-www-form-urlencoded','Origin':'null'})
        self.assertEqual(status,403); self.assertEqual(body,b'Origin refused')
        self.app.submit.assert_not_called()

    def test_bad_token_and_cross_origin_do_not_start_action(self):
        for token, origin in [('bad',None),('synthetic-token','http://attacker.invalid')]:
            data=urlencode({'csrf':token,'date':'2030-11-15','mode':'forecast'})
            headers={'Content-Type':'application/x-www-form-urlencoded'}
            if origin: headers['Origin']=origin
            self.assertEqual(self.request('POST','/run',data,**headers)[0],403)
        self.app.submit.assert_not_called()

    def test_duplicate_or_oversized_form_is_rejected(self):
        for body in ['csrf=synthetic-token&csrf=x&date=2030-11-15&mode=forecast','x='+'a'*2100]:
            self.assertEqual(self.request('POST','/run',body,**{'Content-Type':'application/x-www-form-urlencoded'})[0],400)
        self.app.submit.assert_not_called()

    def test_no_public_bind(self):
        with self.assertRaises(ValueError): make_server(self.app,host='0.0.0.0',port=0)


if __name__ == '__main__': unittest.main()
