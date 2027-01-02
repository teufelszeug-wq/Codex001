"""Synthetic RAM fixtures: extraction admission never promotes a partial."""
import errno
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import checkpoint_operations as checkpoint_cli
import operations_runtime as runtime
import publish_newspaper as publisher
import run_forecast_batch as batch
import run_race_day as day
import storage_policy
import fetch_official_result
from prism_records import checkpoint as cp
from prism_learning.local_feedback import FeedbackStorageAdmissionError

RACE = '20301114-NAR-KOCHI-11'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))
    monkeypatch.setattr(day, 'restore_feedback_history', Mock(return_value=[]))


def fixture(kind, tmp_path, values=None):
    source = tmp_path / 'source'
    folder = source / RACE
    folder.mkdir(parents=True)
    for name, value in (values or {'v1.json': b'SYNTHETIC first', 'v2.json': b'SYNTHETIC second'}).items():
        (folder / name).write_bytes(value)
    archive = tmp_path / (kind + '.zip')
    if kind == 'history':
        day.export_history(source, archive, {'synthetic': True})
        relative = Path(RACE)
    else:
        cp.create_checkpoint({'history': source}, archive)
        relative = Path('history') / RACE
    return archive, tmp_path / 'restored', relative


def restore(kind, archive, destination, reserve=20_000_000):
    if kind == 'history':
        return day.restore_history(destination, archive, reserve_bytes=reserve)
    return cp.restore_checkpoint(archive, destination,
        expected_sha256=sha256(archive.read_bytes()).hexdigest(), reserve_bytes=reserve)


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_low_space_rejects_before_creating_any_restore_directory(tmp_path, monkeypatch, kind):
    archive, destination, _ = fixture(kind, tmp_path)
    monkeypatch.setattr(cp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_000_001))
    with pytest.raises(cp.RestoreStorageAdmissionError) as rejected:
        restore(kind, archive, destination)
    decision = rejected.value.decision
    assert decision['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert decision['additional_payload_bytes'] > 0 and decision['reserve_bytes'] == 20_000_000
    assert decision['estimate_only'] and not decision['space_reserved']
    assert not destination.exists()


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_identical_restore_needs_no_probe_mkdir_or_temporary_write(tmp_path, monkeypatch, kind):
    archive, destination, relative = fixture(kind, tmp_path)
    restore(kind, archive, destination, reserve=0)
    before = {str(p): p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    monkeypatch.setattr(cp.shutil, 'disk_usage', Mock(side_effect=AssertionError('read path probed capacity')))
    monkeypatch.setattr(Path, 'mkdir', Mock(side_effect=AssertionError('identical restore created a directory')))
    original_open = Path.open
    def read_only_open(path, mode='r', *args, **kwargs):
        assert not any(flag in mode for flag in 'wax+'), 'identical restore attempted a write'
        return original_open(path, mode, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', read_only_open)
    result = restore(kind, archive, destination)
    assert result['new_files'] == 0 and result['storage_admission']['filesystems'] == []
    assert all(Path(p).read_bytes() == value for p, value in before.items())
    assert (destination / relative / 'v2.json').is_file()


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_only_missing_payload_is_budgeted_not_large_matching_original(tmp_path, monkeypatch, kind):
    old = b'SYNTHETIC retained' * 70_000
    archive, destination, relative = fixture(kind, tmp_path, {'v1.json': old, 'v2.json': b'new'})
    (destination / relative).mkdir(parents=True)
    (destination / relative / 'v1.json').write_bytes(old)
    monkeypatch.setattr(cp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=200_000))
    result = restore(kind, archive, destination, reserve=100_000)
    assert result['storage_admission']['additional_payload_bytes'] < 100
    assert (destination / relative / 'v1.json').read_bytes() == old
    assert (destination / relative / 'v2.json').read_bytes() == b'new'


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_existing_conflict_is_reported_before_any_capacity_probe(tmp_path, monkeypatch, kind):
    archive, destination, relative = fixture(kind, tmp_path)
    (destination / relative).mkdir(parents=True)
    original = destination / relative / 'v2.json'
    original.write_bytes(b'SYNTHETIC different protected original')
    monkeypatch.setattr(cp.shutil, 'disk_usage', Mock(side_effect=AssertionError('invalid archive reached admission')))
    with pytest.raises(ValueError, match='disagrees|conflicts'):
        restore(kind, archive, destination)
    assert original.read_bytes() == b'SYNTHETIC different protected original'
    assert not (destination / relative / 'v1.json').exists()


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_symlink_destination_is_rejected_without_capacity_probe(tmp_path, monkeypatch, kind):
    archive, destination, _ = fixture(kind, tmp_path)
    outside = tmp_path / 'outside'; outside.mkdir()
    destination.symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(cp.shutil, 'disk_usage', Mock(side_effect=AssertionError('symlink reached admission')))
    with pytest.raises(ValueError, match='symlink'):
        restore(kind, archive, destination)
    assert not list(outside.iterdir())


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_actual_partial_write_enospc_is_retained_and_retry_conflicts(tmp_path, monkeypatch, kind):
    archive, destination, relative = fixture(kind, tmp_path)
    original_open = Path.open
    class PartialWriter:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): self.stream.__enter__(); return self
        def __exit__(self, *args): return self.stream.__exit__(*args)
        def write(self, data):
            self.stream.write(data[:2]); self.stream.flush()
            raise OSError(errno.ENOSPC, 'SYNTHETIC restore disk full')
    def fail_second(path, mode='r', *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        return PartialWriter(stream) if mode == 'xb' and path.name == 'v2.json' else stream
    monkeypatch.setattr(Path, 'open', fail_second)
    with pytest.raises(cp.RestoreStorageAdmissionError) as rejected:
        restore(kind, archive, destination)
    decision = rejected.value.decision
    assert decision['errno'] == errno.ENOSPC and decision['storage_exhausted']
    assert decision['completed_new_files'] == 1 and decision['partial_files_retained']
    assert decision['incomplete_target_retained'] and decision['partial_status'] == 'UNVERIFIED_RESTORE_PARTIAL'
    assert not decision['dependent_work_allowed']
    assert (destination / relative / 'v1.json').read_bytes() == b'SYNTHETIC first'
    assert (destination / relative / 'v2.json').read_bytes() == b'SY'
    monkeypatch.setattr(cp.shutil, 'disk_usage', Mock(side_effect=AssertionError('partial incorrectly reached admission')))
    with pytest.raises(ValueError, match='conflicts|disagrees'):
        restore(kind, archive, destination)
    assert (destination / relative / 'v2.json').read_bytes() == b'SY'


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_ordinary_write_error_is_not_disguised_as_capacity(tmp_path, monkeypatch, kind):
    archive, destination, relative = fixture(kind, tmp_path)
    original_open = Path.open
    def denied(path, mode='r', *args, **kwargs):
        if mode == 'xb' and path.name == 'v2.json':
            raise PermissionError(errno.EACCES, 'SYNTHETIC permission denied')
        return original_open(path, mode, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', denied)
    with pytest.raises(PermissionError) as error:
        restore(kind, archive, destination)
    assert error.value.errno == errno.EACCES
    assert (destination / relative / 'v1.json').read_bytes() == b'SYNTHETIC first'


def config(path, reserve):
    path.write_text(json.dumps({'schema': runtime.CONFIG_SCHEMA,
        'storage_policy': {'reserve_bytes': reserve, 'new_forecast_bytes': 20_000_000}}))


def test_checkpoint_cli_passes_explicit_shared_reserve_and_nonzero_deferral(tmp_path, monkeypatch, capsys):
    selected, stale = tmp_path / 'selected.json', tmp_path / 'stale.json'
    config(selected, 54321); config(stale, 1)
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(stale))
    archive, destination, _ = fixture('checkpoint', tmp_path)
    monkeypatch.setattr(cp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
    result = checkpoint_cli.main(['restore', '--archive', str(archive), '--sha256', sha256(archive.read_bytes()).hexdigest(),
                                  '--out', str(destination), '--config', str(selected)])
    output = json.loads(capsys.readouterr().out)
    assert result == 1 and output['restore_deferred'][0]['reserve_bytes'] == 54321
    assert output['pipeline_status'] == 'INCOMPLETE'
    assert not destination.exists()


def test_race_cli_denies_missing_history_without_creating_empty_history(tmp_path, monkeypatch, capsys):
    archive, destination, _ = fixture('history', tmp_path)
    selected = tmp_path / 'selected.json'; config(selected, 54321)
    monkeypatch.setattr(cp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
    work = Mock(side_effect=AssertionError('dependent work must not start'))
    monkeypatch.setattr(day, 'run', work)
    monkeypatch.setattr(sys, 'argv', ['run_race_day.py', '--out', str(destination), '--restore', str(archive),
                                     '--date', '2030-11-14', '--config', str(selected)])
    assert day.main() == 1
    output = json.loads(capsys.readouterr().out)
    assert output['restore_deferred'][0]['reserve_bytes'] == 54321
    assert not destination.exists(); work.assert_not_called()


def test_restore_history_propagates_selected_reserve_to_feedback_rebuild(tmp_path):
    archive, destination, _ = fixture('history', tmp_path)
    restore('history', archive, destination, reserve=54321)
    assert day.restore_feedback_history.call_args.kwargs['reserve_bytes'] == 54321


def publication_options(tmp_path):
    return SimpleNamespace(race_id=RACE, history=tmp_path / 'history', out=tmp_path / 'papers',
        assets_manifest=None, restore=[], resume=None, official_url=None, model='specialists', config=None,
        font=Path('/unused-font'), visual_review=None, reviewed_pages='', reviewer=None)


def test_publication_restore_defers_before_creating_history_or_edition(tmp_path, monkeypatch):
    archive, _, _ = fixture('history', tmp_path)
    args = publication_options(tmp_path); args.restore = [archive]
    monkeypatch.setattr(cp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
    result = publisher.publish(args)
    assert result['status'] == 'INCOMPLETE' and result['restore_deferred']
    assert not args.history.exists() and not args.out.exists()


def test_publication_explicit_config_reaches_ordinary_forecast_admission_and_resume(tmp_path, monkeypatch):
    selected, stale = tmp_path / 'selected.json', tmp_path / 'stale.json'
    config(selected, 60_000_000); config(stale, 0)
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(stale))
    monkeypatch.setattr(storage_policy.shutil, 'disk_usage', lambda path: SimpleNamespace(free=70_000_000))
    network = Mock(side_effect=AssertionError('explicit policy must deny before network'))
    monkeypatch.setattr(batch, 'fetch_nar', network)
    args = publication_options(tmp_path); args.config = selected
    args.official_url = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
                         'k_babaCode=31&k_raceDate=2030%2F11%2F14&k_raceNo=11')
    result = publisher.publish(args)
    assert result['status'] == 'INCOMPLETE'
    assert 'StorageAdmissionError' in result['blocking_reasons'][0]
    assert storage_policy.load_storage_policy()['reserve_bytes'] == 60_000_000
    index = result['resume_command'].index('--config')
    assert result['resume_command'][index + 1] == str(selected.resolve())
    network.assert_not_called()


def test_publication_keeps_feedback_DB_deferral_separate_from_extraction(tmp_path, monkeypatch):
    args = publication_options(tmp_path); args.restore = [tmp_path / 'SYNTHETIC.zip']
    monkeypatch.setattr(publisher, 'admit_history_restore', Mock(return_value={'admitted': True}))
    decision = {'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'free_bytes': 1,
                'required_free_bytes': 2, 'reserve_bytes': 54321}
    monkeypatch.setattr(publisher, 'restore_history', Mock(side_effect=FeedbackStorageAdmissionError(decision)))
    state = publisher.publish(args)
    assert state['status'] == 'INCOMPLETE'
    assert state['restore_deferred'][0]['stage'] == 'feedback_DB_restore'
    assert not state['checklist']['LOAD_ASSETS']


def test_race_cli_preserves_ENOSPC_partial_and_refuses_dependent_work(tmp_path, monkeypatch, capsys):
    archive, destination, _ = fixture('history', tmp_path); destination.mkdir()
    decision = {'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'storage_exhausted': True,
        'reason': 'ENOSPC_DURING_RESTORE', 'incomplete_target_retained': True,
        'partial_status': 'UNVERIFIED_RESTORE_PARTIAL', 'errno': errno.ENOSPC}
    monkeypatch.setattr(day, 'admit_history_restore', Mock(return_value={'admitted': True}))
    monkeypatch.setattr(day, 'restore_history', Mock(side_effect=cp.RestoreStorageAdmissionError(decision)))
    work = Mock(side_effect=AssertionError('partial must not reach dependent work'))
    monkeypatch.setattr(day, 'run', work)
    monkeypatch.setattr(sys, 'argv', ['run_race_day.py', '--out', str(destination), '--restore', str(archive), '--date', '2030-11-14'])
    assert day.main() == 1
    output = json.loads(capsys.readouterr().out)
    assert not output['dependent_work_started'] and output['restore_deferred'][0]['errno'] == errno.ENOSPC
    work.assert_not_called()


def result_fixture(tmp_path, monkeypatch, *, portable):
    race = '20261108-JRA-FUKUSHIMA-11'
    url = 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1003202603021120261108/0A'
    raw = ('''<div class="race_header"><div class="date">2026年11月8日（日曜） 3回福島2日</div><img alt="11レース"></div>
<table><thead><tr><th class="place">着順</th><th class="horse">馬名</th></tr></thead><tbody>
<tr><td class="place">1</td><td class="num">2</td><td class="horse">架空馬甲</td></tr>
</tbody></table><div class="refund_unit"><ul><li><dl><dt>単勝</dt><dd>
<div class="line"><div class="num">2</div><div class="yen">260円</div></div>
</dd></dl></li></ul></div>''').encode()
    folder = tmp_path / 'source' / race; folder.mkdir(parents=True)
    monkeypatch.setattr(fetch_official_result, 'read_jra', lambda *a, **k: (url, raw, raw.decode()))
    result = fetch_official_result.fetch(url, raw_dir=folder / 'official-sources')
    if portable: day._verify_result_source(folder, result)
    (folder / 'official-result.json').write_text(json.dumps(result))
    return folder, result


def test_identical_history_with_result_evidence_has_no_portable_or_temp_writes(tmp_path, monkeypatch):
    folder, _ = result_fixture(tmp_path, monkeypatch, portable=True)
    archive = tmp_path / 'results.zip'; day.export_history(folder.parent, archive, {'synthetic': True})
    destination = tmp_path / 'restored'
    day.restore_history(destination, archive, reserve_bytes=0)
    before = {str(p): p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    monkeypatch.setattr(cp.shutil, 'disk_usage', Mock(side_effect=AssertionError('identical results probed capacity')))
    monkeypatch.setattr(day, 'save_bytes_once', Mock(side_effect=AssertionError('portable temporary write')))
    monkeypatch.setattr(Path, 'mkdir', Mock(side_effect=AssertionError('identical results made directory')))
    assert day.restore_history(destination, archive)['new_files'] == 0
    assert all(Path(p).read_bytes() == value for p, value in before.items())


def test_feedback_original_validation_never_creates_missing_portable_copies(tmp_path, monkeypatch):
    folder, result = result_fixture(tmp_path, monkeypatch, portable=False)
    forecast = {'race_id': folder.name, 'version': 2, 'content_sha256': 'a' * 64, 'metadata': {}}
    settlement = {'race_id': folder.name, 'forecast_sha256': forecast['content_sha256'],
                  'official_result_source_sha256': result['source_sha256'],
                  'result_normalization_version': result.get('normalization_version', 1)}
    (folder / 'v2.json').write_text(json.dumps(forecast))
    (folder / 'settlement.json').write_text(json.dumps(settlement))
    (folder / 'racecard.json').write_text(json.dumps({'race_id': folder.name}))
    before = {str(p): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
    monkeypatch.setattr(day, 'save_bytes_once', Mock(side_effect=AssertionError('restore added unbudgeted source copy')))
    receipt = {'forecast_sha256': forecast['content_sha256'], 'result_source_sha256': result['source_sha256'],
               'result_file': 'official-result.json', 'settlement_file': 'settlement.json', 'card_file': 'racecard.json',
               'result_normalization_version': result.get('normalization_version', 1)}
    assert day._feedback_paths(folder, receipt)[0] == forecast
    assert {str(p): p.read_bytes() for p in folder.rglob('*') if p.is_file()} == before


def test_readonly_result_verification_still_rejects_tampered_portable_with_original_present(tmp_path, monkeypatch):
    folder, result = result_fixture(tmp_path, monkeypatch, portable=True)
    portable = folder / ('official-result-source-' + result['source_sha256'] + '.html')
    portable.write_bytes(b'SYNTHETIC tampered portable')
    with pytest.raises(ValueError, match='portable official result raw source conflict'):
        day._verify_result_source(folder, result, preserve_portable=False)
    assert portable.read_bytes() == b'SYNTHETIC tampered portable'
