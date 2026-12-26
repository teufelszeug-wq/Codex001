"""Preflight private PRISM originals; explicitly delegate work to run_race_day.py.

This entry point never restores, publishes, or invents operational history.
Configuration and receipts belong outside the source checkout.
"""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile


SCHEMA = 'prism.operations_runtime/v1'
CONFIG_SCHEMA = 'prism.operations_config/v1'
SHA256 = re.compile(r'[0-9a-f]{64}')


def config_path(explicit=None, environ=None):
    """An explicit path wins over environment and the configured user location."""
    env = os.environ if environ is None else environ
    selected = explicit or env.get('PRISM_OPERATIONS_CONFIG')
    if not selected:
        base = Path(env.get('XDG_CONFIG_HOME') or Path.home() / '.config')
        selected = base / 'prism' / 'operations.json'
    # A standard-location symlink can select one private config without making
    # its relative data paths depend on the symlink's parent directory.
    return Path(selected).expanduser().resolve()


def _path(value, base):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('a nonempty configured path is required')
    path = Path(value).expanduser()
    return (base / path if not path.is_absolute() else path).absolute()


def _overlap(first, second):
    first, second = first.resolve(), second.resolve()
    return first == second or first in second.parents or second in first.parents


def load_config(path):
    config = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(config, dict) or config.get('schema') != CONFIG_SCHEMA:
        raise ValueError(f'configuration schema must be {CONFIG_SCHEMA}')
    return config


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _git(root, *arguments):
    return subprocess.run(['git', '-C', str(root), *arguments], check=True,
                          capture_output=True, text=True, timeout=30).stdout.rstrip('\n')


def _instant(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('assessment deadlines must include a timezone')
    return parsed.astimezone(timezone.utc)


def assess_items(items, *, audit_access, now):
    """Assess only supplied item evidence, independently of aggregate counts.

    A missed deadline requires an explicit confirmation and evidence reference.
    Missing audit access alone cannot establish a missed or unexecuted run.
    """
    if not isinstance(items, list):
        raise ValueError('assessments must be a list')
    assessed = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('item_id'), str) or not item['item_id']:
            raise ValueError('each assessment needs an item_id')
        execution = item.get('execution_state', 'UNKNOWN')
        if execution not in {'UNKNOWN', 'EXECUTED', 'CONFIRMED_NOT_EXECUTED'}:
            raise ValueError('invalid assessment execution_state')
        evidence = item.get('evidence_ref')
        has_evidence = isinstance(evidence, str) and bool(evidence.strip())
        reasons = []
        if execution == 'CONFIRMED_NOT_EXECUTED' and has_evidence:
            reasons.append('confirmed_not_executed')
        deadline = item.get('deadline')
        if (deadline and _instant(deadline) < now and
                item.get('deadline_missed_confirmed') is True and has_evidence):
            reasons.append('confirmed_deadline_missed')
        failure = item.get('environment_failure', {})
        if not isinstance(failure, dict):
            raise ValueError('environment_failure must be an object')
        if (failure.get('confirmed') is True and failure.get('severity') == 'MAJOR' and
                isinstance(failure.get('evidence_ref'), str) and failure['evidence_ref'].strip()):
            reasons.append('confirmed_major_environment_failure')
        status = ('CRITICAL' if reasons else 'EXECUTED'
                  if execution == 'EXECUTED' and has_evidence else 'UNVERIFIED')
        assessed.append({'item_id': item['item_id'], 'status': status,
                         'audit_access': audit_access, 'execution_state': execution,
                         'critical_basis': reasons, 'evidence_input': item})
    return assessed


def _initial_report(path, execute, now):
    return {'schema': SCHEMA, 'observed_at': now.isoformat(), 'config_path': str(path),
            'preflight': {'execution_status': 'EXECUTED', 'readiness': 'BLOCKED', 'issues': []},
            'audit_access': 'UNVERIFIED', 'originals': [],
            'forecast_execution': {'status': 'NOT_REQUESTED', 'requested': execute},
            'assessments': [],
            'long_term_operation': {'7_day': 'DESIGN', '30_day': 'DESIGN',
                                    'production_certified': False}}


def preflight(config, path, *, execute=False, dates=None, mode=None, now=None):
    now = now or datetime.now(timezone.utc)
    report = _initial_report(path, execute, now)
    issues = report['preflight']['issues']

    def issue(check, error):
        issues.append({'check': check, 'error': str(error)})

    paths = {}
    for key in ('source_root', 'python', 'history', 'catalog', 'papers', 'originals_root'):
        try:
            paths[key] = _path(config.get(key), path.parent)
        except (TypeError, ValueError) as error:
            issue(key, error)
    cache_value = config.get('source_cache') or os.environ.get('PRISM_SOURCE_CACHE')
    if not cache_value:
        cache_value = str(Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'prism' / 'source')
    try:
        paths['source_cache'] = _path(cache_value, path.parent)
    except (TypeError, ValueError) as error:
        issue('source_cache', error)
    report['paths'] = {key: str(value) for key, value in paths.items()}

    source = paths.get('source_root')
    if source:
        try:
            git_root = Path(_git(source, 'rev-parse', '--show-toplevel')).resolve()
            if git_root != source.resolve():
                raise ValueError('source_root must be the Git repository root')
            status = _git(source, 'status', '--porcelain=v1', '--untracked-files=all')
            report['source'] = {'git_root': str(git_root), 'head': _git(source, 'rev-parse', 'HEAD'),
                                'dirty': bool(status), 'status_porcelain': status.splitlines(),
                                'preservation_policy': 'existing_tree_untouched'}
            expected = config.get('source_commit')
            if expected and expected != report['source']['head']:
                raise ValueError('configured source_commit differs from existing HEAD; tree preserved')
            if not (source / 'prism' / 'scripts' / 'run_race_day.py').is_file():
                raise ValueError('run_race_day.py is missing')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            issue('source', error)

    for key in ('history', 'catalog', 'papers', 'originals_root'):
        target = paths.get(key)
        if target:
            try:
                if not target.is_dir():
                    raise ValueError('configured existing directory is unavailable; no replacement created')
                if not any(target.iterdir()):
                    raise ValueError('configured directory is empty; no replacement created')
            except OSError as error:
                issue(key, error)
            except ValueError as error:
                issue(key, error)

    for private in ('history', 'catalog', 'papers', 'originals_root'):
        if private not in paths:
            continue
        for code in ('source_root', 'source_cache'):
            if code in paths and _overlap(paths[private], paths[code]):
                issue('private_data_separation', f'{private} overlaps {code}; private originals must stay outside source/cache')

    python = paths.get('python')
    if python:
        try:
            # Keep the configured venv symlink for execution; record its real target separately.
            if not python.is_file() or not os.access(python, os.X_OK):
                raise ValueError('configured Python executable is unavailable')
            probe = subprocess.run([str(python), '-c',
                                    'import json,sys; print(json.dumps({"executable":sys.executable,"version":list(sys.version_info[:3])}))'],
                                   check=True, capture_output=True, text=True, timeout=30)
            identity = json.loads(probe.stdout)
            if tuple(identity['version']) < (3, 10):
                raise ValueError('Python 3.10 or later is required')
            report['python'] = {'configured': str(python), 'real_path': str(python.resolve()), **identity}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            issue('python', error)

    originals = config.get('originals')
    originals_ok = isinstance(originals, list) and bool(originals)
    if not originals_ok:
        issue('originals', 'a nonempty originals list of relpath/sha256 records is required')
    else:
        history_bound = False
        for original in originals:
            row = {'relpath': original.get('relpath') if isinstance(original, dict) else None,
                   'status': 'UNVERIFIED'}
            try:
                if not isinstance(original, dict):
                    raise ValueError('original record must be an object')
                rel = original.get('relpath')
                expected = original.get('sha256')
                if not isinstance(rel, str) or not rel or '\\' in rel:
                    raise ValueError('original relpath must be a portable relative path')
                name = PurePosixPath(rel)
                if name.is_absolute() or '..' in name.parts or not name.parts:
                    raise ValueError('original relpath must stay within originals_root')
                if not isinstance(expected, str) or not SHA256.fullmatch(expected):
                    raise ValueError('original requires its expected SHA-256')
                base = paths.get('originals_root')
                if base is None:
                    raise ValueError('originals_root is unavailable')
                original_path = base.joinpath(*name.parts)
                if not original_path.resolve().is_relative_to(base.resolve()):
                    raise ValueError('original symlink escapes originals_root')
                if not original_path.is_file():
                    raise ValueError('original is unavailable')
                actual = _sha256(original_path)
                row.update({'expected_sha256': expected, 'actual_sha256': actual,
                            'size_bytes': original_path.stat().st_size})
                if actual != expected:
                    row['status'] = 'MISMATCH'
                    raise ValueError('original SHA-256 mismatch')
                row['status'] = 'VERIFIED'
                history = paths.get('history')
                if history and original_path.resolve().is_relative_to(history.resolve()):
                    history_bound = True
            except (OSError, TypeError, ValueError) as error:
                originals_ok = False
                row['error'] = str(error)
                issue('originals', error)
            report['originals'].append(row)
        if not history_bound:
            originals_ok = False
            issue('history_original_binding', 'at least one verified original must belong to the configured history')
    if originals_ok:
        report['audit_access'] = 'VERIFIED'

    try:
        chosen_dates = dates if dates is not None else config.get('dates')
        if not isinstance(chosen_dates, list) or not chosen_dates:
            raise ValueError('explicit nonempty dates are required')
        chosen_dates = sorted({date.fromisoformat(str(value)).isoformat() for value in chosen_dates})
        chosen_mode = mode or config.get('mode', 'all')
        if chosen_mode not in {'all', 'forecast', 'settle'}:
            raise ValueError('mode must be all, forecast, or settle')
        if source and 'python' in paths and 'history' in paths:
            report['command'] = [str(paths['python']), str(source / 'prism' / 'scripts' / 'run_race_day.py'),
                                 '--out', str(paths['history']), '--mode', chosen_mode, '--model', 'specialists']
            for day in chosen_dates:
                report['command'].extend(['--date', day])
    except (TypeError, ValueError) as error:
        issue('execution_arguments', error)

    try:
        report['assessments'] = assess_items(config.get('assessments', []),
                                            audit_access=report['audit_access'], now=now)
    except (TypeError, ValueError) as error:
        issue('assessments', error)
    report['preflight']['readiness'] = 'BLOCKED' if issues else 'READY'
    if execute and issues:
        report['forecast_execution']['status'] = 'BLOCKED'
    return report


def execute_report(report):
    """The existing child owns .race-day.lock for its full operation."""
    execution = report['forecast_execution']
    if not execution['requested'] or report['preflight']['readiness'] != 'READY':
        return
    execution['started_at'] = datetime.now(timezone.utc).isoformat()
    try:
        child_env = dict(os.environ)
        if report.get('config_path'):
            # The wrapper's explicit selection must beat an older inherited
            # PRISM_OPERATIONS_CONFIG in the delegated writer.
            child_env['PRISM_OPERATIONS_CONFIG'] = report['config_path']
        child = subprocess.run(report['command'], cwd=report['paths']['source_root'],
                               capture_output=True, text=True, env=child_env)
        execution.update({'returncode': child.returncode, 'stdout': child.stdout, 'stderr': child.stderr,
                          'status': 'EXECUTED' if child.returncode == 0 else 'FAILED'})
        if child.returncode != 0:
            try:
                activity = json.loads(child.stdout)
                forecast = activity.get('forecast', {}) if isinstance(activity, dict) else {}
                deferred = forecast.get('deferred', []) if isinstance(forecast, dict) else None
                updates = activity.get('updates', []) if isinstance(activity, dict) else []
                if isinstance(deferred, list) and isinstance(updates, list):
                    deferred = [*deferred, *(row for row in updates if isinstance(row, dict)
                                            and row.get('status') == 'DEFERRED_INSUFFICIENT_STORAGE')]
                for field in ('settlements', 'restore_deferred'):
                    rows = activity.get(field, []) if isinstance(activity, dict) else []
                    if isinstance(deferred, list) and isinstance(rows, list):
                        deferred.extend(row for row in rows if isinstance(row, dict)
                                        and row.get('status') == 'DEFERRED_INSUFFICIENT_STORAGE')
                ordinary_errors = (activity.get('errors') or activity.get('discovery_errors')
                                   or forecast.get('errors')) if isinstance(activity, dict) and isinstance(forecast, dict) else True
                if (not ordinary_errors and isinstance(deferred, list) and deferred
                        and all(isinstance(row, dict) and row.get('status') == 'DEFERRED_INSUFFICIENT_STORAGE'
                                for row in deferred)):
                    execution.update({'status': 'INCOMPLETE',
                                      'storage_deferred_count': len(deferred),
                                      'failure_basis': 'capacity_deferred_work_remaining'})
            except (ValueError, TypeError):
                pass
        if child.returncode != 0 and 'BlockingIOError' in child.stderr:
            execution['status'] = 'BUSY'
            execution['failure_basis'] = 'existing_race_day_lock_refused_competing_worker'
    except OSError as error:
        execution.update({'status': 'FAILED', 'error': str(error)})
    execution['finished_at'] = datetime.now(timezone.utc).isoformat()


def save_receipt(path, report):
    """Store private audit metadata; never copy any original artifact."""
    path = Path(path)
    if not path.parent.is_dir():
        raise ValueError('receipt parent must already exist')
    if path.exists():
        raise ValueError('receipt already exists; choose a new receipt path')
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='.prism-runtime-',
                                     dir=path.parent, delete=False) as staged:
        temporary = Path(staged.name)
        json.dump(report, staged, ensure_ascii=False, indent=2)
        staged.write('\n')
    try:
        os.link(temporary, path)  # Exclusive creation: concurrent workers cannot overwrite receipts.
    finally:
        temporary.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--receipt', type=Path, help='new private receipt path; existing parent required')
    parser.add_argument('--execute', action='store_true', help='explicitly invoke the existing race-day worker')
    parser.add_argument('--date', action='append', type=date.fromisoformat)
    parser.add_argument('--mode', choices=['all', 'forecast', 'settle'])
    args = parser.parse_args(argv)
    path = config_path(args.config)
    report = None
    try:
        config = load_config(path)
        report = preflight(config, path, execute=args.execute,
                           dates=[day.isoformat() for day in args.date] if args.date else None, mode=args.mode)
        receipt_value = args.receipt or config.get('receipt')
        receipt = _path(str(receipt_value), path.parent) if receipt_value else None
        if receipt:
            for key in ('source_root', 'source_cache', 'history', 'catalog', 'papers'):
                root = report.get('paths', {}).get(key)
                if root and receipt.resolve().is_relative_to(Path(root).resolve()):
                    raise ValueError('receipt must be outside source/cache and operational data directories')
            if not receipt.parent.is_dir() or receipt.exists() or receipt.is_symlink():
                raise ValueError('receipt requires an existing parent and an unused destination')
        execute_report(report)
        if receipt:
            save_receipt(receipt, report)
        summary = {'schema': SCHEMA, 'preflight': report['preflight']['readiness'],
                   'audit_access': report['audit_access'],
                   'forecast_execution': report['forecast_execution']['status'],
                   'verified_original_count': sum(row['status'] == 'VERIFIED' for row in report['originals']),
                   'issue_count': len(report['preflight']['issues']),
                   'critical_item_count': sum(item['status'] == 'CRITICAL' for item in report['assessments']),
                   'receipt_saved': receipt is not None, 'production_certified': False}
        print(json.dumps(summary, ensure_ascii=False))
        return int(report['preflight']['readiness'] != 'READY' or
                   report['forecast_execution']['status'] in {'BLOCKED', 'FAILED', 'BUSY', 'INCOMPLETE'})
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        # The public summary excludes paths, private contents and environment variables.
        execution_status = report['forecast_execution']['status'] if report else 'NOT_REQUESTED'
        if args.execute and execution_status == 'NOT_REQUESTED':
            execution_status = 'BLOCKED'
        print(json.dumps({'schema': SCHEMA, 'preflight': 'BLOCKED', 'audit_access': 'UNVERIFIED',
                          'forecast_execution': execution_status,
                          'error_type': type(error).__name__, 'receipt_saved': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
