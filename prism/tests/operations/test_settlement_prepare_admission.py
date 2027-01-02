"""Synthetic result-stage admission; no official collector or canonical DB runs."""
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import run_race_day as day
import storage_policy
import operations_runtime


@pytest.mark.parametrize('refresh', [False, True])
def test_low_capacity_stops_before_result_fetch_portable_copy_and_any_writer(tmp_path, monkeypatch, refresh):
    folder = tmp_path / '20301114-NAR-SAGA-11'
    folder.mkdir()
    (folder / 'v2.json').write_bytes(b'SYNTHETIC retained forecast')
    (folder / 'official-result-partial.json').write_bytes(b'SYNTHETIC retained partial')
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    policy = Mock(return_value={'reserve_bytes': 20_000_000})
    load = Mock(side_effect=AssertionError('result processing started before storage admission'))
    collector, writer, child, feedback = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(day, 'load_storage_policy', policy)
    monkeypatch.setattr(storage_policy.shutil, 'disk_usage', lambda path: SimpleNamespace(free=8_544_256))
    monkeypatch.setattr(day, '_load_result', load)
    monkeypatch.setattr(day, 'fetch_result', collector)
    monkeypatch.setattr(day, '_save_original', writer)
    monkeypatch.setattr(day.subprocess, 'run', child)
    monkeypatch.setattr(day, 'ingest_feedback', feedback)
    row = day.settle_one(folder, {'version': 2}, 'SYNTHETIC-result-url', refresh_result=refresh)
    assert row['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert row['stage'] == 'settlement_prepare' and row['version'] == 2
    assert row['reserve_bytes'] == 20_000_000 and row['required_free_bytes'] == 27_000_000
    assert row['official_fetch_started'] is row['result_processing_started'] is False
    assert row['settlement_created'] is row['review_created'] is row['feedback_created'] is False
    assert row['learning_available'] is False and row['space_reserved'] is False
    policy.assert_called_once()
    for operation in (load, collector, writer, child, feedback):
        operation.assert_not_called()
    assert before == {p.name: p.read_bytes() for p in folder.iterdir()}
    assert not (tmp_path / 'learning.sqlite').exists()


def test_result_admission_is_separate_from_forecast_40M_and_preserves_checkpoint_first(tmp_path, monkeypatch):
    folder = tmp_path / '20301114-NAR-SAGA-11'
    folder.mkdir()
    policy = Mock(return_value={'reserve_bytes': 20_000_000})
    load = Mock(return_value=None)
    monkeypatch.setattr(day, 'load_storage_policy', policy)
    monkeypatch.setattr(day, '_load_result', load)
    monkeypatch.setattr(storage_policy.shutil, 'disk_usage', lambda path: SimpleNamespace(free=27_000_000))
    row = day.settle_one(folder, {'version': 2}, None)
    assert row['status'] == 'AWAITING_OFFICIAL_RESULT_URL'
    policy.assert_called_once()
    load.assert_called_once()
    policy.reset_mock(); load.reset_mock()
    monkeypatch.setattr(day, 'require_settlement_checkpoint', Mock(side_effect=ValueError('SYNTHETIC checkpoint hold')))
    with pytest.raises(ValueError, match='checkpoint hold'):
        day.settle_one(folder, {'version': 2}, None)
    policy.assert_not_called(); load.assert_not_called()
    assert list(folder.iterdir()) == []


def test_first_refresh_capacity_deferral_keeps_later_versions_unstarted(tmp_path, monkeypatch):
    first = {'race_id': 'SYNTHETIC', 'version': 2, 'status': 'DEFERRED_INSUFFICIENT_STORAGE',
             'official_fetch_started': False}
    settle = Mock(side_effect=[first, {'version': 3, 'status': 'SETTLED'}])
    monkeypatch.setattr(day, 'settle_one', settle)
    versions = [{'version': 2}, {'version': 3}, {'version': 4}]
    row = day.settle_saved_versions(tmp_path, versions, 'SYNTHETIC-url', refresh_result=True)
    settle.assert_called_once_with(tmp_path, versions[0], 'SYNTHETIC-url', refresh_result=True)
    assert len(row['settlements']) == 1 and row['errors'] == []
    assert row['settlements'][0]['dependent_versions_not_started'] == [3, 4]
    assert versions == [{'version': 2}, {'version': 3}, {'version': 4}]


def test_all_keeps_navigation_and_reports_forecast_and_result_deferrals_separately(tmp_path, monkeypatch):
    now = day.datetime.now(day.JST)
    folder = tmp_path / ((now - timedelta(days=1)).strftime('%Y%m%d') + '-NAR-SAGA-11')
    folder.mkdir()
    forecast = {'version': 2, 'off_at': (now - timedelta(days=1)).isoformat()}
    jra, nar = Mock(return_value=({}, [])), Mock(return_value=({}, []))
    missing = Mock(side_effect=AssertionError('result input must remain unstarted'))
    monkeypatch.setattr(day, 'active_history', Mock(return_value=[folder]))
    monkeypatch.setattr(day, 'latest_edition', Mock(return_value=forecast))
    monkeypatch.setattr(day, 'saved_editions', Mock(return_value=[forecast]))
    monkeypatch.setattr(day, 'official_jra_seeds', Mock(return_value=[]))
    monkeypatch.setattr(day, 'discover_jra', jra)
    monkeypatch.setattr(day, 'discover_nar', nar)
    monkeypatch.setattr(day, 'forecast_batch', Mock(return_value={'errors': [], 'finalized': 0,
        'deferred': [{'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'stage': 'prepare'}]}))
    monkeypatch.setattr(day, 'prior_result_urls', Mock(return_value=({}, [])))
    monkeypatch.setattr(day, '_load_result', missing)
    monkeypatch.setattr(day, 'load_storage_policy', Mock(return_value={'reserve_bytes': 20_000_000}))
    monkeypatch.setattr(storage_policy.shutil, 'disk_usage', lambda path: SimpleNamespace(free=8_544_256))
    report = day.run(tmp_path, [now.date()], model='specialists', card_seeds=[], result_seeds=[],
                     mode='all', lookback=7)
    jra.assert_called_once(); nar.assert_called_once(); missing.assert_not_called()
    assert report['errors'] == report['discovery_errors'] == []
    assert report['settlements'][0]['stage'] == 'settlement_prepare'
    assert report['settlements'][0]['official_fetch_started'] is False
    envelope = {'preflight': {'readiness': 'READY'}, 'command': ['SYNTHETIC-common-worker'],
                'paths': {'source_root': str(tmp_path)}, 'forecast_execution': {'requested': True}}
    monkeypatch.setattr(operations_runtime.subprocess, 'run', Mock(return_value=SimpleNamespace(
        returncode=1, stdout=json.dumps(report), stderr='')))
    operations_runtime.execute_report(envelope)
    execution = envelope['forecast_execution']
    assert execution['status'] == 'INCOMPLETE' and execution['storage_deferred_count'] == 2
    assert execution['returncode'] == 1
    assert list(folder.iterdir()) == [] and not (tmp_path / 'learning.sqlite').exists()
