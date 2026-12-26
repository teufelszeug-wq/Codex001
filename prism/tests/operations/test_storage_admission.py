"""Storage failures must defer new work before it damages saved originals."""
import errno
import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import operations_runtime as runtime
import run_forecast_batch as batch
import run_race_day as race_day
import storage_policy as storage


def url(number):
    return ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
            f'k_babaCode=31&k_raceDate=2030%2F11%2F14&k_raceNo={number}')


@pytest.fixture(autouse=True)
def isolated_policy(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))


def write_config(path, **values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'schema': runtime.CONFIG_SCHEMA, **values}))


def test_explicit_policy_beats_environment_and_standard_symlink(tmp_path):
    explicit, inherited, real = [tmp_path / name for name in ('explicit.json', 'env.json', 'private.json')]
    standard = tmp_path / 'xdg/prism/operations.json'
    for path, reserve in ((explicit, 1), (inherited, 2), (real, 3)):
        write_config(path, storage_policy={'reserve_bytes': reserve, 'new_forecast_bytes': 4})
    standard.parent.mkdir(parents=True)
    standard.symlink_to(real)
    env = {'PRISM_OPERATIONS_CONFIG': str(inherited), 'XDG_CONFIG_HOME': str(tmp_path / 'xdg')}
    assert storage.load_storage_policy(explicit, env)['reserve_bytes'] == 1
    assert storage.load_storage_policy(environ=env)['reserve_bytes'] == 2
    del env['PRISM_OPERATIONS_CONFIG']
    selected = storage.load_storage_policy(environ=env)
    assert selected['reserve_bytes'] == 3 and selected['config_path'] == str(real)


@pytest.mark.parametrize('policy', [None, [], {'reserve_bytes': True}, {'reserve_bytes': -1},
                                    {'new_forecast_bytes': 1.5}, {'unknown': 1}])
def test_invalid_policy_never_silently_relaxes_guard(tmp_path, policy):
    path = tmp_path / 'invalid.json'
    write_config(path, storage_policy=policy)
    with pytest.raises(ValueError):
        storage.load_storage_policy(path)


def test_missing_explicit_config_is_not_a_default_fallback(tmp_path):
    with pytest.raises(FileNotFoundError):
        storage.load_storage_policy(tmp_path / 'missing.json')


def test_low_space_stops_before_raw_fetch_or_new_race_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=37_000_000))
    fetch = Mock(side_effect=AssertionError('network must not run'))
    monkeypatch.setattr(batch, 'fetch_nar', fetch)
    with pytest.raises(storage.StorageAdmissionError) as rejected:
        batch.prepare(tmp_path, url(10))
    assert rejected.value.decision['required_free_bytes'] == 40_000_000
    assert rejected.value.decision['bytes_unit'] == 'decimal_bytes'
    assert not (tmp_path / '20301114-NAR-KOCHI-10').exists()
    fetch.assert_not_called()


def test_saved_card_is_readable_without_a_storage_probe_or_fetch(tmp_path, monkeypatch):
    folder = tmp_path / '20301114-NAR-KOCHI-11'
    folder.mkdir()
    original = json.dumps({'race_id': folder.name, 'off_at': '2030-11-14T20:20:00+09:00'})
    (folder / 'racecard.json').write_text(original)
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('read path probed space')))
    monkeypatch.setattr(batch, 'fetch_nar', Mock(side_effect=AssertionError('unexpected fetch')))
    assert batch.prepare(tmp_path, url(11))[0] == folder.name
    assert (folder / 'racecard.json').read_text() == original


def test_mixed_batch_keeps_reused_success_separate_from_capacity_defer(tmp_path, monkeypatch):
    race = '20301114-NAR-KOCHI-11'
    folder = tmp_path / race
    folder.mkdir()
    card = {'race_id': race, 'race_name': 'SYNTHETIC retained card',
            'off_at': '2030-11-14T20:20:00+09:00', 'runners': []}
    (folder / 'racecard.json').write_text(json.dumps(card))
    original = (folder / 'racecard.json').read_bytes()
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=37_000_000))
    monkeypatch.setattr(batch, 'fetch_nar', Mock(side_effect=AssertionError('new fetch must not occur')))
    monkeypatch.setattr(batch, '_completed_panel', lambda directory, path, model: path.parent.name == race)
    panel = Mock(return_value={'phase': 'FINAL', 'publication_window': 'PRE_DAY', 'model_backend': 'local_program',
        'runners': 0, 'forecasts': [], 'roundtable': None, 'saved_at': '2030-11-13T20:20:00Z'})
    monkeypatch.setattr(batch, 'run_panel', panel)
    monkeypatch.setattr(batch, 'validate_panel_output', lambda *args: None)
    result = batch.run(tmp_path, [url(11), url(10)])
    assert result['reused_existing_races'] == 1 and result['newly_completed_races'] == 0
    assert len(result['deferred']) == 1 and result['deferred'][0]['stage'] == 'prepare'
    assert result['deferred'][0]['race_id'] == '20301114-NAR-KOCHI-10'
    assert result['errors'] == [] and result['finalized'] == 1
    panel.assert_called_once()
    assert not (tmp_path / '20301114-NAR-KOCHI-10').exists()
    assert (folder / 'racecard.json').read_bytes() == original


def test_sufficient_space_allows_new_panel_and_child_enospc_is_recognized(tmp_path, monkeypatch):
    folder = tmp_path / 'SYNTHETIC'
    folder.mkdir()
    card = folder / 'racecard.json'
    card.write_text(json.dumps({'race_id': folder.name}))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=41_000_000))
    monkeypatch.setattr(batch, 'prepare_feedback_context', lambda *args: None)
    child = Mock(return_value=SimpleNamespace(returncode=0, stdout='{"retained":"SYNTHETIC"}', stderr=''))
    monkeypatch.setattr(batch.subprocess, 'run', child)
    assert batch.run_panel(tmp_path, card, 'specialists') == {'retained': 'SYNTHETIC'}
    child.assert_called_once()
    child.return_value = SimpleNamespace(returncode=1, stdout='', stderr='Error: ENOSPC: no space left on device, write')
    with pytest.raises(OSError) as error:
        batch.run_panel(tmp_path, card, 'specialists')
    assert error.value.errno == errno.ENOSPC


def test_prepare_enospc_does_not_start_remaining_new_source_requests(tmp_path, monkeypatch):
    prepare = Mock(side_effect=OSError(errno.ENOSPC, 'SYNTHETIC disk full'))
    monkeypatch.setattr(batch, 'prepare', prepare)
    result = batch.run(tmp_path, [url(1), url(2), url(3)])
    assert prepare.call_count == 1
    assert result['storage_exhausted'] and len(result['deferred']) == 3
    assert result['errors'] == [] and result['newly_completed_races'] == 0


def test_panel_enospc_stops_following_new_models_and_preserves_prepared_data(tmp_path, monkeypatch):
    cards = [(f'R{i}', {'race_id': f'R{i}', 'race_name': 'SYNTHETIC',
              'off_at': f'2030-11-14T1{i}:00:00Z', 'runners': []}) for i in range(3)]
    monkeypatch.setattr(batch, 'prepare', Mock(side_effect=cards))
    monkeypatch.setattr(batch, '_completed_panel', lambda *args: False)
    panel = Mock(side_effect=OSError(errno.ENOSPC, 'SYNTHETIC model disk full'))
    monkeypatch.setattr(batch, 'run_panel', panel)
    result = batch.run(tmp_path, ['first', 'second', 'third'])
    assert panel.call_count == 1 and len(result['deferred']) == 3
    assert result['errors'] == [] and result['storage_exhausted']


def test_runtime_propagates_selected_config_and_retains_incomplete_returncode(monkeypatch):
    report = {'config_path': '/selected/private.json', 'preflight': {'readiness': 'READY'},
              'audit_access': 'VERIFIED', 'command': ['SYNTHETIC-worker'],
              'paths': {'source_root': '/'}, 'forecast_execution': {'requested': True}}
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', '/older/environment.json')
    child = Mock(return_value=SimpleNamespace(returncode=1, stderr='', stdout=json.dumps({
        'forecast': {'errors': [], 'deferred': [{'status': 'DEFERRED_INSUFFICIENT_STORAGE'}]}})))
    monkeypatch.setattr(runtime.subprocess, 'run', child)
    runtime.execute_report(report)
    assert child.call_args.kwargs['env']['PRISM_OPERATIONS_CONFIG'] == '/selected/private.json'
    assert report['forecast_execution']['status'] == 'INCOMPLETE'
    assert report['forecast_execution']['returncode'] == 1
    assert report['forecast_execution']['storage_deferred_count'] == 1
    assert report['audit_access'] == 'VERIFIED' and report['preflight']['readiness'] == 'READY'


def test_settle_mode_does_not_apply_new_forecast_storage_admission(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('settle blocked by forecast estimate')))
    monkeypatch.setattr(race_day, 'discover_jra', Mock(side_effect=AssertionError('unexpected discovery')))
    monkeypatch.setattr(race_day, 'discover_nar', Mock(side_effect=AssertionError('unexpected discovery')))
    result = race_day.run(tmp_path, [date(2030, 11, 14)], model='specialists', card_seeds=[],
                         result_seeds=[], mode='settle', lookback=0)
    assert result['forecast']['finalized'] == 0 and result['errors'] == []
    assert result['settlements'] == []


def test_runtime_cli_does_not_report_incomplete_child_as_zero_exit(tmp_path, monkeypatch, capsys):
    report = {'config_path': str(tmp_path / 'selected.json'), 'preflight': {'readiness': 'READY', 'issues': []},
              'audit_access': 'VERIFIED', 'command': ['SYNTHETIC-worker'], 'originals': [],
              'assessments': [], 'paths': {'source_root': '/'}, 'forecast_execution': {'requested': True}}
    monkeypatch.setattr(runtime, 'load_config', lambda path: {})
    monkeypatch.setattr(runtime, 'preflight', lambda *args, **kwargs: report)
    monkeypatch.setattr(runtime.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(
        returncode=1, stderr='', stdout=json.dumps({'forecast': {
            'errors': [], 'deferred': [{'status': 'DEFERRED_INSUFFICIENT_STORAGE'}]}})))
    assert runtime.main(['--config', report['config_path'], '--execute']) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary['preflight'] == 'READY' and summary['forecast_execution'] == 'INCOMPLETE'


def test_fresh_update_capacity_defer_keeps_source_and_old_forecast(tmp_path, monkeypatch):
    folder = tmp_path / 'SYNTHETIC'; folder.mkdir()
    previous_file = folder / 'v2.json'; previous_file.write_text('{"SYNTHETIC":"retained"}')
    old_bytes = previous_file.read_bytes()
    card = {'race_id': folder.name, 'source_sha256': 'a' * 64,
            'captured_at': datetime.now(timezone.utc).isoformat(),
            'off_at': '2030-11-14T20:20:00+09:00', 'runners': []}
    def fetch():
        (folder / 'retained-fresh-source.html').write_text('SYNTHETIC fresh source')
        return card
    monkeypatch.setattr(race_day, 'target', lambda *args, **kwargs: (folder.name, fetch))
    monkeypatch.setattr(race_day, '_card_for_forecast', lambda *args: folder / 'unavailable-old-card.json')
    monkeypatch.setattr(race_day, 'race_day_changes', lambda *args: True)
    monkeypatch.setattr(race_day, 'run_panel', Mock(side_effect=storage.StorageAdmissionError({
        'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'stage': 'panel', 'free_bytes': 1, 'required_free_bytes': 40_000_000})))
    result = race_day.refresh_one(tmp_path, folder, {'version': 2, 'metadata': {'model_backend': 'local_program'}}, url(1))
    assert result['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert result['version'] == 2 and result['pending_version'] == 3
    assert json.loads(Path(result['staged_card']).read_text()) == card
    assert (folder / 'retained-fresh-source.html').read_text() == 'SYNTHETIC fresh source'
    assert previous_file.read_bytes() == old_bytes and not (folder / 'v3.json').exists()


def test_cached_api_panel_requires_the_exact_requested_model_identity(tmp_path, monkeypatch):
    folder = tmp_path / 'SYNTHETIC'; folder.mkdir()
    card = {'race_id': folder.name, 'source_sha256': 'a' * 64, 'captured_at': '2030-11-13T01:00:00Z'}
    card_path = folder / 'racecard.json'; card_path.write_text(json.dumps(card))
    (folder / 'roundtable-v1.json').write_text('{"SYNTHETIC":"retained"}')
    original = json.dumps({'race_id': folder.name, 'version': 2, 'metadata': {
        **card, 'phase': 'FINAL', 'model_backend': 'openai:original-model'}})
    (folder / 'v2.json').write_text(original)
    monkeypatch.setenv('PRISM_OPENAI_MODEL', 'original-model')
    assert batch._completed_panel(tmp_path, card_path, 'openai')
    monkeypatch.setenv('PRISM_OPENAI_MODEL', 'another-model')
    assert not batch._completed_panel(tmp_path, card_path, 'openai')
    monkeypatch.delenv('PRISM_OPENAI_MODEL')
    assert not batch._completed_panel(tmp_path, card_path, 'openai')
    assert (folder / 'v2.json').read_text() == original
