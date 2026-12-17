"""Storage-deferred DB feedback must preserve saved settlement and read paths."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import operations_runtime as runtime
import run_local_feedback as cli
import run_race_day as race_day
from prism_learning.local_feedback import FeedbackStorageAdmissionError


def storage_decision():
    return {'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'stage': 'feedback_DB_ingestion',
            'free_bytes': 20_100_000, 'required_free_bytes': 23_000_000,
            'reserve_bytes': 20_000_000, 'estimate_only': True,
            'space_reserved': False, 'success_guaranteed': False}


@pytest.fixture(autouse=True)
def isolated_operations_config(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))


def ingest_args(tmp_path):
    originals = {}
    args = ['run_local_feedback.py', '--db', str(tmp_path / 'absent' / 'learning.sqlite'), 'ingest']
    for name in ('forecast', 'result', 'settlement', 'card'):
        path = tmp_path / (name + '.json')
        path.write_text(json.dumps({'SYNTHETIC': name}))
        originals[path] = path.read_bytes()
        args.extend(['--' + name, str(path)])
    args.extend(['--recorded-at', '2030-11-14T21:10:00+09:00'])
    return args, originals


def test_ingest_cli_explicit_common_config_overrides_old_environment(tmp_path, monkeypatch, capsys):
    args, originals = ingest_args(tmp_path)
    explicit, inherited = tmp_path / 'selected.json', tmp_path / 'inherited.json'
    for path, reserve in ((explicit, 123456), (inherited, 987654)):
        path.write_text(json.dumps({'schema': runtime.CONFIG_SCHEMA,
                                   'storage_policy': {'reserve_bytes': reserve}}))
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(inherited))
    args[3:3] = ['--config', str(explicit)]
    ingest = Mock(return_value={'id': 'SYNTHETIC-feedback', 'created': True})
    monkeypatch.setattr(cli, 'ingest_feedback', ingest)
    monkeypatch.setattr(sys, 'argv', args)

    assert cli.main() == 0

    assert ingest.call_args.kwargs['reserve_bytes'] == 123456
    assert ingest.call_args.kwargs['card'] == {'SYNTHETIC': 'card'}
    assert ingest.call_args.kwargs['recorded_at'] == '2030-11-14T21:10:00+09:00'
    assert json.loads(capsys.readouterr().out)['created'] is True
    assert not (tmp_path / 'absent').exists()
    assert all(path.read_bytes() == data for path, data in originals.items())


def test_ingest_cli_capacity_deferral_is_nonzero_without_fake_DB_success(tmp_path, monkeypatch, capsys):
    args, originals = ingest_args(tmp_path)
    ingest = Mock(side_effect=FeedbackStorageAdmissionError(storage_decision()))
    monkeypatch.setattr(cli, 'ingest_feedback', ingest)
    monkeypatch.setattr(sys, 'argv', args)

    assert cli.main() == 1

    output = json.loads(capsys.readouterr().out)
    assert output['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert output['pipeline_status'] == 'INCOMPLETE'
    assert output['feedback_created'] is False and output['learning_available'] is False
    assert ingest.call_args.kwargs['reserve_bytes'] == 20_000_000
    assert not (tmp_path / 'absent').exists()
    assert all(path.read_bytes() == data for path, data in originals.items())


def test_ingest_cli_does_not_relabel_invalid_original_as_capacity(tmp_path, monkeypatch, capsys):
    args, _ = ingest_args(tmp_path)
    monkeypatch.setattr(cli, 'ingest_feedback', Mock(side_effect=ValueError('SYNTHETIC-binding-mismatch')))
    monkeypatch.setattr(sys, 'argv', args)

    with pytest.raises(ValueError, match='SYNTHETIC-binding-mismatch'):
        cli.main()

    assert capsys.readouterr().out == ''
    assert not (tmp_path / 'absent').exists()


@pytest.mark.parametrize('kind', ['context', 'entity'])
def test_read_only_cli_does_not_load_storage_policy(tmp_path, monkeypatch, capsys, kind):
    args = ['run_local_feedback.py', '--db', str(tmp_path / 'learning.sqlite'),
            '--config', str(tmp_path / 'deliberately-missing.json'), kind,
            '--as-of', '2030-11-14T21:10:00+09:00']
    if kind == 'entity':
        args.extend(['--kind', 'HORSE', '--id', 'SYNTHETIC-horse'])
    reader = Mock(return_value={'schema': 'SYNTHETIC-read', 'reviews': []})
    monkeypatch.setattr(cli, 'read_feedback_context' if kind == 'context' else 'read_entity_feedback', reader)
    policy = Mock(side_effect=AssertionError('read path must not load storage policy'))
    monkeypatch.setattr(cli, 'load_storage_policy', policy)
    monkeypatch.setattr(sys, 'argv', args)

    assert cli.main() == 0

    reader.assert_called_once()
    policy.assert_not_called()
    assert json.loads(capsys.readouterr().out)['reviews'] == []


def saved_settlement(tmp_path):
    directory = tmp_path / '20301114-NAR-SAGA-11'
    directory.mkdir()
    forecast = {'race_id': directory.name, 'version': 2, 'content_sha256': 'a' * 64,
                'metadata': {'phase': 'FINAL'}}
    official = {'race_id': directory.name, 'source_sha256': 'b' * 64}
    suffix = 'v2-' + 'b' * 64
    paths = {'result': directory / ('official-result-' + 'b' * 64 + '.json'),
             'settlement': directory / ('settlement-' + suffix + '.json'),
             'review': directory / ('post-race-review-' + suffix + '.json'),
             'card': directory / 'racecard.json'}
    values = {'result': official,
              'settlement': {'race_id': directory.name, 'forecast_sha256': 'a' * 64,
                             'official_result_source_sha256': 'b' * 64,
                             'summary': [{'forecaster_id': 'SYNTHETIC-agent'}]},
              'review': {'forecast_sha256': 'a' * 64, 'result_source_sha256': 'b' * 64,
                         'forecasters': [{'forecaster_id': 'SYNTHETIC-agent'}]},
              'card': {'race_id': directory.name}}
    for name, path in paths.items():
        path.write_text(json.dumps(values[name]))
    return directory, forecast, official, paths


def test_settlement_DB_deferral_preserves_originals_and_avoids_learning_receipt(tmp_path, monkeypatch):
    directory, forecast, official, paths = saved_settlement(tmp_path)
    originals = {p: p.read_bytes() for p in directory.iterdir()}
    monkeypatch.setattr(race_day, '_load_result', lambda *a, **k: (official, paths['result']))
    monkeypatch.setattr(race_day, '_missing_result_finishers', lambda *a: [])
    policy = Mock(return_value={'reserve_bytes': 123456})
    monkeypatch.setattr(race_day, 'load_storage_policy', policy)
    ingest = Mock(side_effect=FeedbackStorageAdmissionError(storage_decision()))
    monkeypatch.setattr(race_day, 'ingest_feedback', ingest)
    settle = Mock(side_effect=AssertionError('saved settlement was recomputed'))
    review = Mock(side_effect=AssertionError('saved review was recomputed'))
    monkeypatch.setattr(race_day.subprocess, 'run', settle)
    monkeypatch.setattr(race_day, 'review_race', review)

    row = race_day.settle_one(directory, forecast, 'SYNTHETIC-unused-result-URL')

    assert row['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert row['pipeline_status'] == 'SETTLEMENT_REVIEW_SAVED_DB_DEFERRED_STORAGE'
    assert row['stage'] == 'feedback_DB_ingestion'
    assert row['settlement_file'] == paths['settlement'].name
    assert row['review_file'] == paths['review'].name
    assert row['feedback_created'] is False and row['learning_available'] is False
    assert ingest.call_args.kwargs['reserve_bytes'] == 123456
    settle.assert_not_called(); review.assert_not_called(); policy.assert_called_once()
    assert set(directory.iterdir()) == set(originals)
    assert all(p.read_bytes() == data for p, data in originals.items())
    assert not list(directory.glob('learning-feedback*.json'))
    assert not (tmp_path / 'learning.sqlite').exists()


def test_feedback_restore_uses_common_reserve_and_preserves_typed_deferral(tmp_path, monkeypatch):
    directory = tmp_path / '20301114-NAR-SAGA-11'
    directory.mkdir()
    receipt = {'id': 'SYNTHETIC-feedback', 'forecast_sha256': 'a' * 64,
               'result_source_sha256': 'b' * 64, 'recorded_at': '2030-11-14T21:10:00+09:00'}
    path = directory / 'learning-feedback-v2-SYNTHETIC.json'
    path.write_text(json.dumps(receipt)); before = path.read_bytes()
    monkeypatch.setattr(race_day, '_feedback_paths', lambda *a: ({}, {}, {}, {}))
    monkeypatch.setattr(race_day, 'load_storage_policy', lambda: {'reserve_bytes': 54321})
    ingest = Mock(side_effect=FeedbackStorageAdmissionError(storage_decision()))
    monkeypatch.setattr(race_day, 'ingest_feedback', ingest)

    with pytest.raises(FeedbackStorageAdmissionError):
        race_day.restore_feedback_history(tmp_path)

    assert ingest.call_args.kwargs['reserve_bytes'] == 54321
    assert path.read_bytes() == before and not (tmp_path / 'learning.sqlite').exists()


@pytest.mark.parametrize('stage', ['settlement', 'restore'])
def test_race_day_main_keeps_capacity_only_run_nonzero(tmp_path, monkeypatch, capsys, stage):
    report = {'forecast': {'errors': []}, 'updates': [], 'settlements': [],
              'errors': [], 'discovery_errors': []}
    args = ['run_race_day.py', '--out', str(tmp_path), '--date', '2030-11-14', '--mode', 'settle']
    if stage == 'settlement':
        report['settlements'] = [storage_decision()]
    else:
        args.extend(['--restore', str(tmp_path / 'unused-synthetic.zip')])
        monkeypatch.setattr(race_day, 'admit_history_restore', Mock(return_value={'admitted': True}))
        monkeypatch.setattr(race_day, 'restore_history',
                            Mock(side_effect=FeedbackStorageAdmissionError(storage_decision())))
    monkeypatch.setattr(race_day, 'run', Mock(return_value=report))
    monkeypatch.setattr(sys, 'argv', args)

    assert race_day.main() == 1

    output = json.loads(capsys.readouterr().out)
    assert output['errors'] == []
    retained = output['settlements'] if stage == 'settlement' else output['restore_deferred']
    assert retained[0]['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'


@pytest.mark.parametrize(('payload', 'expected'), [
    ({'settlements': [storage_decision()], 'errors': []}, 'INCOMPLETE'),
    ({'restore_deferred': [storage_decision()], 'errors': []}, 'INCOMPLETE'),
    ({'settlements': [storage_decision()], 'errors': [{'error': 'SYNTHETIC-other-failure'}]}, 'FAILED'),
    ({'settlements': [storage_decision()], 'discovery_errors': ['SYNTHETIC-source-failure']}, 'FAILED'),
    ({'settlements': [storage_decision()], 'forecast': {'errors': ['SYNTHETIC-model-failure']}}, 'FAILED'),
    ({'settlements': [], 'errors': [{'error': 'SYNTHETIC-generic-failure'}]}, 'FAILED'),
])
def test_runtime_distinguishes_DB_capacity_from_other_failures(tmp_path, monkeypatch, payload, expected):
    report = {'preflight': {'readiness': 'READY'}, 'command': ['SYNTHETIC-worker'],
              'paths': {'source_root': str(tmp_path)}, 'forecast_execution': {'requested': True}}
    child = Mock(return_value=SimpleNamespace(returncode=1, stdout=json.dumps(payload), stderr=''))
    monkeypatch.setattr(runtime.subprocess, 'run', child)

    runtime.execute_report(report)

    child.assert_called_once()
    execution = report['forecast_execution']
    assert execution['status'] == expected and execution['returncode'] == 1
    if expected == 'INCOMPLETE':
        assert execution['storage_deferred_count'] == 1
        assert execution['failure_basis'] == 'capacity_deferred_work_remaining'
    else:
        assert 'storage_deferred_count' not in execution
