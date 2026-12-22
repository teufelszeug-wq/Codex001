"""Private local beta: canonical archive and explicit common-runtime actions."""
import argparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
from urllib.parse import parse_qs, quote, urlsplit

from .archive import list_races, race_detail, resolve_asset
from .ui import render_error, render_index, render_race

VERSION = '0.1.0b12'
JST = timezone(timedelta(hours=9))


def today():
    return datetime.now(JST).date().isoformat()


def load_runtime():
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'operations_runtime.py'
    spec = importlib.util.spec_from_file_location('_prism_beta_common_runtime', script)
    if spec is None or spec.loader is None:
        raise ValueError('common runtime unavailable')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BetaApp:
    def __init__(self, config=None, *, allow_run=False, runtime=None):
        self.runtime = runtime or load_runtime()
        self.config_path = self.runtime.config_path(config)
        self.config = self.runtime.load_config(self.config_path)
        self.allow_run = allow_run
        self.csrf = secrets.token_urlsafe(32)
        self.jobs = {}
        self.lock = threading.RLock()
        self.last_job = None
        self.refresh()

    def refresh(self):
        self.config = self.runtime.load_config(self.config_path)
        report = self.runtime.preflight(self.config, self.config_path, execute=False,
                                         dates=[today()], mode='forecast')
        if report['preflight']['readiness'] != 'READY':
            raise ValueError('common preflight is blocked; inspect operations_runtime first')
        self.report = report
        self.paths = {key: Path(value) for key, value in report['paths'].items()}
        policy_command = [str(self.paths['python']), '-B', '-S',
                          str(self.paths['source_root'] / 'prism/scripts/storage_policy.py'),
                          '--stdout-policy', '--config', str(self.config_path)]
        child = subprocess.run(policy_command, capture_output=True, timeout=15, check=False,
                               env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        policy = json.loads(child.stdout)
        if (child.returncode or child.stderr or policy.get('schema') != 'prism.storage_policy/v1' or
                any(type(policy.get(key)) is not int or policy[key] < 0
                    for key in ('reserve_bytes', 'new_forecast_bytes')) or
                policy.get('config_path') != str(self.config_path) or policy.get('policy_source') != 'operations_config'):
            raise ValueError('common storage policy unavailable')
        self.policy = policy
        return report

    def status(self):
        free = shutil.disk_usage(self.paths['history']).free
        required = self.policy['reserve_bytes'] + self.policy['new_forecast_bytes']
        with self.lock:
            job = ({key: value for key, value in self.last_job.items()
                    if not key.startswith('_')} if self.last_job else None)
        return {'date': today(), 'beta_version': VERSION, 'preflight': 'READY',
                'free_bytes': free, 'required_free_bytes': required,
                'storage_admitted': free >= required, 'allow_run': self.allow_run,
                'csrf': self.csrf, 'job': job,
                'production_certified': False}

    def submit(self, day, mode):
        if not self.allow_run:
            raise PermissionError('runtime actions disabled')
        if mode not in {'forecast', 'settle', 'all'}:
            raise ValueError('invalid mode')
        from datetime import date
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError('invalid date')
        with self.lock:
            if any(job['status'] == 'RUNNING' for job in self.jobs.values()):
                raise BlockingIOError('another beta job is running')
            if len(self.jobs) >= 100:
                raise ValueError('session job limit reached; restart after reviewing results')
            self.refresh()
            status = self.status()
            job = {'id': secrets.token_hex(12), 'date': day, 'mode': mode,
                   'started_at': datetime.now(timezone.utc).isoformat(), 'status': 'RUNNING',
                   'summary': {}, 'error': None}
            self.jobs[job['id']] = job
            self.last_job = job
            if mode == 'forecast' and not status['storage_admitted']:
                job.update(status='DEFERRED_INSUFFICIENT_STORAGE', summary={
                    'free_bytes': status['free_bytes'], 'required_free_bytes': status['required_free_bytes'],
                    'forecast_execution': 'NOT_STARTED', 'official_fetch_started': False})
            else:
                threading.Thread(target=self._execute, args=(job,), daemon=True).start()
            return dict(job)

    def _execute(self, job):
        # The common worker owns the existing .race-day.lock and every writer.
        try:
            report = self.runtime.preflight(self.config, self.config_path, execute=True,
                                            dates=[job['date']], mode=job['mode'])
            self.runtime.execute_report(report)
            execution = report['forecast_execution']
            with self.lock:
                job.update(status=execution['status'], summary={
                    'preflight': report['preflight']['readiness'],
                    'forecast_execution': execution['status'],
                    'returncode': execution.get('returncode'),
                    'storage_deferred_count': execution.get('storage_deferred_count', 0),
                    'production_certified': False})
                # Keep full command/output only in private session RAM; never
                # echo arbitrary worker errors or provide a raw-file endpoint.
                job['_private_report'] = report
        except Exception as error:
            with self.lock:
                job.update(status='FAILED', error=type(error).__name__)
        finally:
            with self.lock:
                job['finished_at'] = datetime.now(timezone.utc).isoformat()

    def detail(self, race_id, version=None):
        detail = race_detail(self.paths['history'], self.paths['papers'], race_id, version=version)
        command = [os.environ.get('NODE') or 'node',
                   str(self.paths['source_root'] / 'prism/scripts/qa_paper_handoff.mjs'),
                   '--history', str(self.paths['history']), '--race', race_id]
        try:
            child = subprocess.run(command, capture_output=True, timeout=30, check=False,
                                   env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            receipt = json.loads(child.stdout) if child.returncode == 0 and not child.stderr else {}
            if (receipt.get('schema') != 'prism.saved_paper_handoff/v1' or
                    receipt.get('race_id') != race_id or receipt.get('status') != 'VERIFIED_SAVED_HANDOFF_CONTRACT'):
                raise ValueError('saved contract not verified')
            detail['verification'].update(saved_contract=receipt['status'],
                contract_scope='SAVED_INITIAL_MEETING_V2_FINAL_ONLY',
                official_source='SAVED_CLAIM_ONLY', release='UNVERIFIED')
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            detail['verification']['saved_contract'] = 'UNVERIFIED'
        return detail

    def public_job(self, identifier):
        with self.lock:
            return {key: value for key, value in self.jobs[identifier].items() if not key.startswith('_')}


def make_server(app, *, host='127.0.0.1', port=8787):
    if host not in {'127.0.0.1', '::1', 'localhost'}:
        raise ValueError('beta serves loopback only; private data must stay local')

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # URLs may contain private race search text.

        def valid_host(self):
            return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',
                     f'localhost:{self.server.server_port}', f'[::1]:{self.server.server_port}'}

        def send_body(self, body, kind='text/html; charset=utf-8', status=200, *, filename=None):
            if isinstance(body, str):
                body = body.encode('utf-8')
            disposition = "inline; filename*=UTF-8''" + quote(filename, safe='') if filename is not None else None
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            if disposition is not None:
                self.send_header('Content-Disposition', disposition)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'same-origin')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self.valid_host():
                self.send_body('Local access required', status=403); return
            url = urlsplit(self.path)
            args = parse_qs(url.query)
            try:
                if url.path == '/':
                    query, day = args.get('q', [''])[0][:100], args.get('date', [''])[0]
                    listing = list_races(app.paths['history'], query=query, date=day or None,
                                         offset=int(args.get('offset', ['0'])[0]))
                    self.send_body(render_index(app.status(), listing, query, day))
                elif url.path == '/race':
                    version = args.get('version', [None])[0]
                    detail = app.detail(args.get('id', [''])[0], version=int(version) if version else None)
                    self.send_body(render_race(detail))
                elif url.path == '/asset':
                    path = resolve_asset(app.paths['papers'], args.get('token', [''])[0])
                    self.send_body(path.read_bytes(), 'application/pdf' if path.suffix.lower() == '.pdf' else 'image/png',
                                   filename=path.name)
                elif url.path == '/job':
                    job = app.public_job(args.get('id', [''])[0])
                    status = app.status(); status['job'] = job
                    self.send_body(render_index(status, list_races(app.paths['history']), '', ''))
                elif url.path == '/health':
                    status = app.status()
                    self.send_body(json.dumps({key: status[key] for key in (
                        'beta_version', 'preflight', 'free_bytes', 'required_free_bytes', 'storage_admitted',
                        'production_certified')}).encode(), 'application/json')
                else:
                    self.send_body(render_error('ページがありません。', 404), status=404)
            except (OSError, ValueError, TypeError, KeyError):
                self.send_body(render_error('保存記録を確認できません。レースと版を選び直してください。', 404), status=404)

        def do_POST(self):
            if not self.valid_host() or urlsplit(self.path).path != '/run':
                self.send_body('Local action required', status=403); return
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host', ''):
                self.send_body('Origin refused', status=403); return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 2048 or self.headers.get('Content-Type', '').split(';')[0] != 'application/x-www-form-urlencoded':
                    raise ValueError('invalid request')
                args = parse_qs(self.rfile.read(length).decode('utf-8'), strict_parsing=True)
                if any(len(values) != 1 for values in args.values()) or set(args) != {'csrf', 'date', 'mode'}:
                    raise ValueError('invalid form')
                if not secrets.compare_digest(args['csrf'][0], app.csrf):
                    self.send_body('Action token refused', status=403); return
                job = app.submit(args['date'][0], args['mode'][0])
                self.send_response(303); self.send_header('Location', '/job?id=' + job['id']); self.end_headers()
            except BlockingIOError:
                self.send_body('実行中の処理があります。完了後に再試行してください。', status=409)
            except PermissionError:
                self.send_body('閲覧モードです。処理を実行するには --allow-run で起動してください。', status=403)
            except (OSError, ValueError, TypeError, KeyError):
                self.send_body('日付と処理を確認してください。', status=400)

    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description='PRISM local beta reader and common-runtime launcher')
    parser.add_argument('--config')
    parser.add_argument('--port', type=int, default=8787)
    parser.add_argument('--allow-run', action='store_true', help='enable explicit local form actions')
    parser.add_argument('--check', action='store_true', help='verify beta startup without serving or writing')
    parser.add_argument('--version', action='version', version='PRISM Beta ' + VERSION)
    args = parser.parse_args(argv)
    try:
        app = BetaApp(args.config, allow_run=args.allow_run)
        if args.check:
            status = app.status(); listing = list_races(app.paths['history'])
            print(json.dumps({key: status[key] for key in ('beta_version', 'date', 'preflight', 'free_bytes',
                'required_free_bytes', 'storage_admitted', 'production_certified')} | {'saved_races': listing['total']}, ensure_ascii=False))
            return 0
        server = make_server(app, port=args.port)
        print(f'PRISM Beta {VERSION}: http://127.0.0.1:{server.server_port} (private local archive)', flush=True)
        try:
            server.serve_forever()
        finally:
            server.server_close()
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        print('PRISM beta startup failed. Run operations_runtime preflight with the selected configuration.', file=sys.stderr)
        return 2
    return 0
