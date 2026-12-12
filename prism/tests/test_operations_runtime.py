"""Check the private runtime boundary using isolated Git trees and real child CLI."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import textwrap

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'operations_runtime.py'
SPEC = importlib.util.spec_from_file_location('operations_runtime_under_test', SCRIPT)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def configured(tmp_path):
    source = tmp_path / 'source'
    worker = source / 'prism' / 'scripts' / 'run_race_day.py'
    worker.parent.mkdir(parents=True)
    worker.write_text(textwrap.dedent('''
        import argparse, fcntl, json
        from pathlib import Path
        parser = argparse.ArgumentParser()
        parser.add_argument('--out', type=Path, required=True)
        parser.add_argument('--date', action='append')
        parser.add_argument('--mode')
        parser.add_argument('--model')
        args = parser.parse_args()
        with (args.out / '.race-day.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            saved = args.out / 'child-arguments.json'
            if not saved.exists():
                saved.write_text(json.dumps({'out':str(args.out), 'dates':args.date,
                                             'mode':args.mode, 'model':args.model}))
        print(json.dumps({'operation':'finished'}))
    '''), encoding='utf-8')
    subprocess.run(['git', 'init', '-q', str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'add', 'prism/scripts/run_race_day.py'], check=True)
    subprocess.run(['git', '-C', str(source), '-c', 'user.name=Runtime Test',
                    '-c', 'user.email=runtime@example.invalid', 'commit', '-qm', 'fixture'], check=True)
    records = tmp_path / 'private-records'
    for name in ('history', 'catalog', 'papers'):
        (records / name).mkdir(parents=True)
        (records / name / 'retained-original.json').write_text('{"private":"retained"}\n', encoding='utf-8')
    relative = 'history/retained-original.json'
    config = {'schema': runtime.CONFIG_SCHEMA, 'source_root': 'source', 'python': sys.executable,
              'history': 'private-records/history', 'catalog': 'private-records/catalog',
              'papers': 'private-records/papers', 'originals_root': 'private-records',
              'source_cache': 'source-cache', 'dates': ['2026-12-06', '2026-12-05'], 'mode': 'forecast',
              'originals': [{'relpath': relative,
                             'sha256': hashlib.sha256((records / relative).read_bytes()).hexdigest()}]}
    path = tmp_path / 'operations.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    return config, path, source, records


def run_cli(path, *arguments, cwd=None, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), '--config', str(path), *arguments],
                          cwd=cwd, env=env, text=True, capture_output=True, timeout=40)


def test_config_precedence_and_user_location(tmp_path, monkeypatch):
    explicit = tmp_path / 'explicit.json'
    env = {'PRISM_OPERATIONS_CONFIG': str(tmp_path / 'environment.json'),
           'XDG_CONFIG_HOME': str(tmp_path / 'configuration')}
    assert runtime.config_path(explicit, env) == explicit
    assert runtime.config_path(environ=env) == tmp_path / 'environment.json'
    del env['PRISM_OPERATIONS_CONFIG']
    assert runtime.config_path(environ=env) == tmp_path / 'configuration/prism/operations.json'
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(tmp_path / 'missing.json'))
    assert runtime.config_path(explicit) == explicit


def test_relative_config_from_unrelated_cwd_is_report_only(configured, tmp_path):
    config, path, _source, records = configured
    before = {str(p.relative_to(records)): p.read_bytes() for p in records.rglob('*') if p.is_file()}
    other = tmp_path / 'unrelated-cwd'
    other.mkdir()
    receipt = tmp_path / 'preflight.json'
    result = run_cli(path, '--receipt', str(receipt), cwd=other)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(receipt.read_text())
    assert report['preflight']['readiness'] == 'READY'
    assert report['preflight']['execution_status'] == 'EXECUTED'
    assert report['audit_access'] == 'VERIFIED'
    assert report['forecast_execution']['status'] == 'NOT_REQUESTED'
    assert report['command'][report['command'].index('--out') + 1] == str(records / 'history')
    assert report['long_term_operation'] == {'7_day': 'DESIGN', '30_day': 'DESIGN', 'production_certified': False}
    assert before == {str(p.relative_to(records)): p.read_bytes() for p in records.rglob('*') if p.is_file()}
    assert not (records / 'history/.race-day.lock').exists()
    assert receipt.stat().st_mode & 0o777 == 0o600


def test_same_originals_work_at_alternate_root(configured, tmp_path):
    config, _path, source, records = configured
    relocated = tmp_path / 'relocated'
    relocated.mkdir()
    shutil.copytree(source, relocated / 'source')
    shutil.copytree(records, relocated / 'private-records')
    path = relocated / 'operations.json'
    path.write_text(json.dumps(config))
    report = runtime.preflight(config, path)
    assert report['preflight']['readiness'] == 'READY'
    assert report['audit_access'] == 'VERIFIED'
    assert report['source']['git_root'] == str(relocated / 'source')


def test_absolute_paths_and_environment_config(configured, tmp_path):
    config, path, source, records = configured
    for key in ('source_root', 'history', 'catalog', 'papers', 'originals_root', 'source_cache'):
        config[key] = str((path.parent / config[key]).resolve())
    path.write_text(json.dumps(config))
    env = {**os.environ, 'PRISM_OPERATIONS_CONFIG': str(path)}
    result = subprocess.run([sys.executable, str(SCRIPT)], cwd=source.parent,
                            env=env, capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)['audit_access'] == 'VERIFIED'


def test_standard_location_symlink_keeps_private_config_relative_paths(configured, tmp_path):
    _config, path, _source, _records = configured
    config_home = tmp_path / 'user-settings'
    standard = config_home / 'prism/operations.json'
    standard.parent.mkdir(parents=True)
    standard.symlink_to(path)
    env = {**os.environ, 'XDG_CONFIG_HOME': str(config_home)}
    env.pop('PRISM_OPERATIONS_CONFIG', None)
    result = subprocess.run([sys.executable, str(SCRIPT)], cwd=config_home,
                            env=env, capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)['audit_access'] == 'VERIFIED'


@pytest.mark.parametrize('empty', [False, True])
def test_missing_or_empty_history_is_never_substituted(configured, tmp_path, empty):
    config, path, _source, records = configured
    history = tmp_path / 'configured-history'
    if empty:
        history.mkdir()
    config['history'] = str(history)
    report = runtime.preflight(config, path, execute=True)
    assert report['preflight']['readiness'] == 'BLOCKED'
    assert report['forecast_execution']['status'] == 'BLOCKED'
    assert any(row['check'] == 'history' for row in report['preflight']['issues'])
    assert history.exists() is empty
    if empty:
        assert list(history.iterdir()) == []
    assert (records / 'history/retained-original.json').is_file()


def test_unrelated_nonempty_history_cannot_replace_verified_history(configured, tmp_path):
    config, path, _source, _records = configured
    unrelated = tmp_path / 'unrelated-history'
    unrelated.mkdir()
    retained = unrelated / 'unrelated.json'
    retained.write_text('{"unrelated":true}')
    config['history'] = str(unrelated)
    report = runtime.preflight(config, path, execute=True)
    runtime.execute_report(report)
    assert report['preflight']['readiness'] == 'BLOCKED'
    assert report['audit_access'] == 'UNVERIFIED'
    assert any(row['check'] == 'history_original_binding' for row in report['preflight']['issues'])
    assert list(unrelated.iterdir()) == [retained]


@pytest.mark.parametrize('defect', ['changed', 'missing', 'empty_list', 'traversal', 'symlink_escape'])
def test_original_defects_close_execution_without_claiming_unexecuted(configured, tmp_path, defect):
    config, path, _source, records = configured
    original = records / config['originals'][0]['relpath']
    if defect == 'changed':
        original.write_text('tampered')
    elif defect == 'missing':
        original.unlink()
    elif defect == 'empty_list':
        config['originals'] = []
    elif defect == 'traversal':
        config['originals'][0]['relpath'] = '../outside.json'
    else:
        outside = tmp_path / 'outside.json'
        outside.write_bytes(original.read_bytes())
        original.unlink()
        original.symlink_to(outside)
    config['assessments'] = [{'item_id': 'R2', 'execution_state': 'UNKNOWN'}]
    report = runtime.preflight(config, path, execute=True)
    runtime.execute_report(report)
    assert report['audit_access'] == 'UNVERIFIED'
    assert report['forecast_execution']['status'] == 'BLOCKED'
    assert report['assessments'][0]['status'] == 'UNVERIFIED'
    assert not (records / 'history/child-arguments.json').exists()


def test_existing_dirty_git_tree_and_head_are_preserved(configured):
    config, path, source, _records = configured
    worker = source / 'prism/scripts/run_race_day.py'
    worker.write_text(worker.read_text() + '\n# existing local edit\n')
    untracked = source / 'retained-local-work.txt'
    untracked.write_text('unsaved original work')
    head = subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'],
                          check=True, capture_output=True, text=True).stdout.strip()
    before = worker.read_bytes(), untracked.read_bytes()
    report = runtime.preflight(config, path)
    assert report['preflight']['readiness'] == 'READY'
    assert report['source']['dirty'] is True
    assert report['source']['head'] == head
    assert any('retained-local-work.txt' in row for row in report['source']['status_porcelain'])
    assert before == (worker.read_bytes(), untracked.read_bytes())
    assert subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'],
                          check=True, capture_output=True, text=True).stdout.strip() == head


@pytest.mark.parametrize('field', ['source_root', 'source_cache'])
def test_private_originals_cannot_overlap_source_or_cache(configured, field):
    config, path, _source, records = configured
    config[field] = str(records)
    report = runtime.preflight(config, path, execute=True)
    assert report['preflight']['readiness'] == 'BLOCKED'
    assert any(row['check'] == 'private_data_separation' for row in report['preflight']['issues'])


def test_execute_forwards_existing_history_dates_mode_and_specialists_without_api(configured, tmp_path):
    config, path, _source, records = configured
    env = {key: value for key, value in os.environ.items() if 'API_KEY' not in key}
    env.update({'OPENAI_API_KEY': '', 'ANTHROPIC_API_KEY': ''})
    receipt = tmp_path / 'execution.json'
    result = run_cli(path, '--execute', '--date', '2026-12-06', '--mode', 'settle',
                     '--receipt', str(receipt), env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    arguments = json.loads((records / 'history/child-arguments.json').read_text())
    assert arguments == {'out': str(records / 'history'), 'dates': ['2026-12-06'],
                         'mode': 'settle', 'model': 'specialists'}
    assert json.loads(receipt.read_text())['forecast_execution']['status'] == 'EXECUTED'


def test_existing_lock_rejects_competing_real_race_day_worker(configured, tmp_path):
    config, path, _source, records = configured
    config['source_root'] = str(SCRIPT.parents[2])
    path.write_text(json.dumps(config))
    receipt = tmp_path / 'busy.json'
    with (records / 'history/.race-day.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run_cli(path, '--execute', '--receipt', str(receipt))
    assert result.returncode == 1, result.stdout + result.stderr
    report = json.loads(receipt.read_text())
    assert report['preflight']['readiness'] == 'READY', report['preflight']['issues']
    assert report['forecast_execution']['status'] == 'BUSY'
    assert 'BlockingIOError' in report['forecast_execution']['stderr']
    assert not (records / 'history/cycle-report.json').exists()


def test_different_owner_requires_trust_of_only_the_selected_repository(configured, tmp_path):
    config, path, source, records = configured
    global_config = tmp_path / 'isolated-global.gitconfig'
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_CONFIG_')}
    env.update({'GIT_CONFIG_GLOBAL': str(global_config), 'GIT_CONFIG_NOSYSTEM': '1',
                'GIT_TEST_ASSUME_DIFFERENT_OWNER': '1'})
    diagnostic = subprocess.run(['git', '-C', str(source), 'rev-parse', '--show-toplevel'],
                                env=env, capture_output=True, text=True)
    assert diagnostic.returncode == 128
    assert 'dubious ownership' in diagnostic.stderr

    denied = run_cli(path, '--receipt', str(tmp_path / 'untrusted.json'), env=env)
    assert denied.returncode == 1
    report = json.loads((tmp_path / 'untrusted.json').read_text())
    assert report['preflight']['readiness'] == 'BLOCKED'
    assert any(issue['check'] == 'source' for issue in report['preflight']['issues'])
    assert report['forecast_execution']['status'] == 'NOT_REQUESTED'

    subprocess.run(['git', 'config', '--file', str(global_config), '--add',
                    'safe.directory', str(source)], check=True)
    trusted = run_cli(path, '--receipt', str(tmp_path / 'trusted.json'), env=env)
    assert trusted.returncode == 0, trusted.stdout + trusted.stderr
    assert json.loads((tmp_path / 'trusted.json').read_text())['preflight']['readiness'] == 'READY'

    other_source = tmp_path / 'other-source'
    shutil.copytree(source, other_source)
    config['source_root'] = str(other_source)
    path.write_text(json.dumps(config))
    other = run_cli(path, '--receipt', str(tmp_path / 'other-untrusted.json'), env=env)
    assert other.returncode == 1
    other_report = json.loads((tmp_path / 'other-untrusted.json').read_text())
    assert any(issue['check'] == 'source' for issue in other_report['preflight']['issues'])
    assert 'source' not in other_report
    assert not (records / 'history/child-arguments.json').exists()


def test_public_summary_contains_no_private_path_contents_or_environment(configured, tmp_path):
    config, path, source, records = configured
    result = run_cli(path, env={**os.environ, 'OPENAI_API_KEY': 'secret-test-key'})
    assert result.returncode == 0
    assert str(records) not in result.stdout
    assert str(path) not in result.stdout
    assert 'retained-original' not in result.stdout
    assert 'secret-test-key' not in result.stdout
    assert '"private"' not in result.stdout
    assert subprocess.run(['git', '-C', str(source), 'status', '--porcelain'],
                          capture_output=True, text=True, check=True).stdout == ''


def test_receipts_cannot_be_written_into_public_source(configured):
    _config, path, source, records = configured
    receipt = source / 'private-runtime-receipt.json'
    result = run_cli(path, '--execute', '--receipt', str(receipt))
    assert result.returncode == 1
    assert not receipt.exists()
    assert not (records / 'history/child-arguments.json').exists()


def test_existing_receipt_rejects_execute_before_work(configured, tmp_path):
    _config, path, _source, records = configured
    receipt = tmp_path / 'existing.json'
    receipt.write_text('{"prior":"evidence"}')
    before = receipt.read_bytes()
    result = run_cli(path, '--execute', '--receipt', str(receipt))
    assert result.returncode == 1
    assert json.loads(result.stdout)['forecast_execution'] == 'BLOCKED'
    assert not (records / 'history/child-arguments.json').exists()
    assert receipt.read_bytes() == before


def test_receipts_are_exclusive_and_never_overwrite_prior_evidence(tmp_path):
    receipt = tmp_path / 'receipt.json'
    runtime.save_receipt(receipt, {'first': True})
    before = receipt.read_bytes()
    with pytest.raises(ValueError, match='already exists'):
        runtime.save_receipt(receipt, {'second': True})
    assert receipt.read_bytes() == before


def test_unknown_counts_and_inaccessible_originals_do_not_make_all_items_critical():
    items = [{'item_id': name, 'execution_state': 'UNKNOWN', 'forecast_count': 0,
              'deadline': '2026-12-04T09:00:00+09:00'} for name in ('R2', 'forecast', 'newspaper')]
    report = runtime.assess_items(items, audit_access='UNVERIFIED', now=NOW)
    assert [item['status'] for item in report] == ['UNVERIFIED'] * 3
    assert all(not item['critical_basis'] for item in report)


def test_critical_requires_explicit_item_evidence_and_actual_missed_deadline():
    items = [
        {'item_id': 'unknown', 'execution_state': 'CONFIRMED_NOT_EXECUTED'},
        {'item_id': 'missed', 'execution_state': 'UNKNOWN', 'deadline': '2026-12-04T09:00:00+09:00',
         'deadline_missed_confirmed': True, 'evidence_ref': 'private-receipt:late-check'},
        {'item_id': 'future', 'deadline': '2026-12-06T09:00:00+09:00',
         'deadline_missed_confirmed': True, 'evidence_ref': 'private-receipt:future-check'},
        {'item_id': 'not-run', 'execution_state': 'CONFIRMED_NOT_EXECUTED', 'evidence_ref': 'private-receipt:actual-check'},
        {'item_id': 'environment', 'environment_failure': {'confirmed': True, 'severity': 'MAJOR',
                                                         'evidence_ref': 'private-receipt:runtime-failure'}},
        {'item_id': 'unconfirmed-environment', 'environment_failure': {'confirmed': False, 'severity': 'MAJOR',
                                                                     'evidence_ref': 'private-receipt:unknown'}},
        {'item_id': 'executed', 'execution_state': 'EXECUTED', 'evidence_ref': 'private-receipt:completed'},
    ]
    result = {row['item_id']: row for row in runtime.assess_items(items, audit_access='UNVERIFIED', now=NOW)}
    assert {key for key, value in result.items() if value['status'] == 'CRITICAL'} == {'missed', 'not-run', 'environment'}
    assert result['missed']['critical_basis'] == ['confirmed_deadline_missed']
    assert result['executed']['status'] == 'EXECUTED'
    assert result['executed']['audit_access'] == 'UNVERIFIED'


def test_nonce_is_not_a_runtime_gate(configured):
    config, path, _source, _records = configured
    config['nonce'] = 'old-bootstrap-nonce'
    assert runtime.preflight(config, path)['preflight']['readiness'] == 'READY'
