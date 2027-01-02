"""Synthetic RAM-only exact JSON/export admission and unsigned review checks."""
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import publish_newspaper as publisher
from prism_paper import storage


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=100_000_000))


def args_at(tmp_path):
    return SimpleNamespace(race_id='20301114-NAR-KOCHI-11', history=tmp_path / 'history',
        out=tmp_path / 'papers', config=None, resume=None, restore=[], assets_manifest=None,
        official_url=None, model='specialists', font=Path('/unused-synthetic-font'),
        visual_review=None, reviewed_pages='', reviewer=None)


def saved_inputs(args, monkeypatch, padding=''):
    folder = args.history / args.race_id; folder.mkdir(parents=True)
    for name, value in {'racecard.json': {'entry_stage': 'DRAW_CONFIRMED'},
                        'v2.json': {'SYNTHETIC': 'saved-final'},
                        'roundtable-v1.json': {'SYNTHETIC': 'saved-meeting'}}.items():
        (folder / name).write_text(json.dumps(value))
    payload = {'schema': 'prism.newspaper_inputs/v1', 'race_id': args.race_id,
               'executions': [], 'source_paths': {}, 'original_forecast_sha256': 'a' * 64,
               'scope': 'SYNTHETIC_STORAGE_ONLY', 'padding': padding}
    def export(arguments, log):
        assert '--stdout-payload' in arguments and '--out' not in arguments
        return json.dumps(payload) + '\n'
    monkeypatch.setattr(publisher, 'run_command', export)
    monkeypatch.setattr(publisher, 'run_panel', Mock(side_effect=AssertionError('saved final regenerated')))
    return payload


def capacity_decision(label):
    return {'stage': label, 'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'admitted': False,
            'free_bytes': 20_000_000, 'required_free_bytes': 20_020_000,
            'reserve_bytes': 20_000_000, 'estimate_only': True}


def test_save_serializes_utf8_once_and_budgets_actual_temporary(tmp_path, monkeypatch):
    value = {'SYNTHETIC': '日本語'}; original = json.dumps
    expected = (original(value, ensure_ascii=False, indent=2) + '\n').encode('utf8')
    dumps = Mock(wraps=original); monkeypatch.setattr(publisher.json, 'dumps', dumps)
    path = tmp_path / 'original.json'; decision = publisher.save(path, value)
    assert dumps.call_count == 1 and path.read_bytes() == expected
    assert decision['payload_bytes'] == len(expected) and len(expected) > len(expected.decode('utf8'))
    assert decision['required_free_bytes'] == 20_000_000 + 4096 + 8192
    assert not list(tmp_path.glob('*.tmp')) and decision['json_saved']


def test_exact_json_denial_precedes_all_temporary_opens(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_012_287))
    opened = []; original = Path.open
    def read_only(path, mode='r', *a, **kw):
        if any(flag in mode for flag in 'wax+'):
            opened.append(str(path)); raise AssertionError('denied JSON opened temporary')
        return original(path, mode, *a, **kw)
    monkeypatch.setattr(Path, 'open', read_only)
    with pytest.raises(storage.PaperStorageAdmissionError):
        storage.write_paper_json_bytes(tmp_path / 'no-output.json', b'{"SYNTHETIC":1}\n')
    assert opened == [] and list(tmp_path.iterdir()) == []


def test_mutable_old_target_is_not_subtracted_from_temporary_budget(tmp_path, monkeypatch):
    path = tmp_path / 'publication-state.json'; old = b'SYNTHETIC retained state' * 300; path.write_bytes(old)
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_012_287))
    with pytest.raises(storage.PaperStorageAdmissionError) as denied:
        storage.write_paper_json_bytes(path, b'x' * 4000, replace=True)
    assert denied.value.decision['required_free_bytes'] == 20_012_288
    assert denied.value.decision['payload_bytes'] == 4000 and path.read_bytes() == old
    assert not list(tmp_path.glob('*.tmp'))


def test_existing_immutable_json_precedes_capacity_and_never_changes(tmp_path, monkeypatch):
    path = tmp_path / 'original.json'; path.write_bytes(b'SYNTHETIC original')
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('immutable target probed capacity')))
    with pytest.raises(FileExistsError):
        storage.write_paper_json_bytes(path, b'{"changed":true}\n')
    assert path.read_bytes() == b'SYNTHETIC original' and not list(tmp_path.glob('*.tmp'))


def test_invalid_json_value_and_published_state_precede_capacity(tmp_path, monkeypatch):
    path = tmp_path / 'publication-state.json'; path.write_text('{"status":"PUBLISHED"}')
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('invalid input probed capacity')))
    with pytest.raises(TypeError): publisher.save(tmp_path / 'invalid.json', {'not_JSON': object()})
    with pytest.raises(ValueError, match='immutable'): publisher.save(path, {'status': 'INCOMPLETE'})
    assert path.read_text() == '{"status":"PUBLISHED"}'


def test_unique_exclusive_temporary_preserves_an_older_partial(tmp_path):
    path = tmp_path / 'original.json'; partial = tmp_path / 'original.json.tmp'
    partial.write_bytes(b'SYNTHETIC older partial')
    storage.write_paper_json_bytes(path, b'{"SYNTHETIC":true}\n')
    assert partial.read_bytes() == b'SYNTHETIC older partial'
    assert path.read_bytes() == b'{"SYNTHETIC":true}\n' and list(tmp_path.glob('*.tmp')) == [partial]


def test_actual_temporary_enospc_retains_partial_and_no_final_json(tmp_path, monkeypatch):
    path = tmp_path / 'original.json'; original = Path.open
    class PartialWriter:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): self.stream.__enter__(); return self
        def __exit__(self, *args): return self.stream.__exit__(*args)
        def write(self, data):
            self.stream.write(data[:2]); self.stream.flush()
            raise OSError(errno.ENOSPC, 'SYNTHETIC JSON full')
    def opened(path, mode='r', *a, **kw):
        stream = original(path, mode, *a, **kw)
        return PartialWriter(stream) if mode == 'xb' else stream
    monkeypatch.setattr(Path, 'open', opened)
    with pytest.raises(storage.PaperStorageAdmissionError) as rejected:
        storage.write_paper_json_bytes(path, b'{"SYNTHETIC":true}\n')
    row = rejected.value.decision; temporary = Path(row['temporary_path'])
    assert temporary.stat().st_size == 2 and row['partial_files_retained'] and not row['target_committed']
    assert row['errno'] == errno.ENOSPC and not path.exists()


def test_atomic_replace_enospc_preserves_old_state_and_complete_temporary(tmp_path, monkeypatch):
    path = tmp_path / 'publication-state.json'; old = b'{"SYNTHETIC":"old"}\n'; path.write_bytes(old)
    data = b'{"SYNTHETIC":"new"}\n'
    def full(*args): raise OSError(errno.ENOSPC, 'SYNTHETIC replace full')
    monkeypatch.setattr(os, 'replace', full)
    with pytest.raises(storage.PaperStorageAdmissionError) as rejected:
        storage.write_paper_json_bytes(path, data, replace=True)
    assert path.read_bytes() == old and Path(rejected.value.decision['temporary_path']).read_bytes() == data
    assert not rejected.value.decision['target_committed']


def test_temporary_permission_error_stays_ordinary(tmp_path, monkeypatch):
    original = Path.open
    def denied(path, mode='r', *a, **kw):
        if mode == 'xb': raise PermissionError(errno.EACCES, 'SYNTHETIC denied')
        return original(path, mode, *a, **kw)
    monkeypatch.setattr(Path, 'open', denied)
    with pytest.raises(PermissionError): storage.write_paper_json_bytes(tmp_path / 'new.json', b'{}\n')


@pytest.mark.parametrize('returncode', [0, 1])
def test_export_command_log_and_failure_never_duplicate_payload(tmp_path, monkeypatch, returncode):
    body = '{"SYNTHETIC_PRIVATE_PAYLOAD":"日本語"}\n'; log = []
    monkeypatch.setattr(publisher.subprocess, 'run', Mock(return_value=SimpleNamespace(
        returncode=returncode, stdout=body, stderr='')))
    if returncode:
        with pytest.raises(RuntimeError) as failure: publisher.run_command(['node', '--stdout-payload'], log)
        assert 'SYNTHETIC_PRIVATE_PAYLOAD' not in str(failure.value)
    else:
        assert publisher.run_command(['node', '--stdout-payload'], log) == body
    assert log[0]['stdout_bytes'] == len(body.encode('utf8'))
    assert log[0]['stdout_sha256'] == sha256(body.encode('utf8')).hexdigest()
    assert 'stdout' not in log[0] and 'SYNTHETIC_PRIVATE_PAYLOAD' not in json.dumps(log)


def test_large_export_denies_before_input_temp_or_render(tmp_path, monkeypatch):
    args = args_at(tmp_path); saved_inputs(args, monkeypatch, padding='x' * 2_200_000)
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=22_100_000))
    render = Mock(side_effect=AssertionError('oversized export reached renderer'))
    monkeypatch.setattr(publisher, 'render_newspaper', render)
    state = publisher.publish(args); attempt = Path(state['attempts'][0]['directory'])
    assert state['status'] == 'INCOMPLETE' and state['resume_stage'] == 'SAVE_AI_ORIGINALS'
    assert state['paper_deferred'][0]['payload_bytes'] > 2_200_000
    assert not (attempt / 'newspaper-inputs.json').exists() and not list(attempt.glob('newspaper-inputs*.tmp'))
    assert not state['checklist']['LAYOUT_DIAGNOSIS_AND_ROUNDTABLE']; render.assert_not_called()


def test_bad_export_identity_remains_ordinary_before_save(tmp_path, monkeypatch):
    args = args_at(tmp_path); saved_inputs(args, monkeypatch)
    monkeypatch.setattr(publisher, 'run_command', lambda *a: '{"schema":"wrong"}\n')
    state = publisher.publish(args)
    assert state['ordinary_errors'][0]['type'] == 'ValueError' and not state.get('paper_deferred')
    assert 'schema mismatch' in state['blocking_reasons'][0]


@pytest.mark.parametrize('ordinary_primary', [False, True])
def test_secondary_valueerror_storage_keeps_primary_and_mixed_exit(tmp_path, monkeypatch, ordinary_primary):
    args = args_at(tmp_path); saved_inputs(args, monkeypatch)
    primary = capacity_decision('SYNTHETIC-primary-render'); secondary = capacity_decision('SYNTHETIC-secondary-json')
    error = ValueError('SYNTHETIC ordinary primary') if ordinary_primary else storage.PaperStorageAdmissionError(primary)
    monkeypatch.setattr(publisher, 'render_newspaper', Mock(side_effect=error)); save = publisher.save
    def rejected(path, value):
        if Path(path).name in ('commands.json', 'publication-result.json', 'publication-state.json'):
            raise storage.PaperStorageAdmissionError(secondary)
        return save(path, value)
    monkeypatch.setattr(publisher, 'save', rejected)
    state = publisher.publish(args)
    assert len(state['resume_write_errors']) == 3 and not state['resume_persisted']
    assert state['paper_deferred'] == ([secondary] * 3 if ordinary_primary else [primary, *([secondary] * 3)])
    assert bool(state.get('ordinary_errors')) == ordinary_primary
    assert 'ordinary primary' in state['blocking_reasons'][0] if ordinary_primary else 'paper write deferred' in state['blocking_reasons'][0]
    monkeypatch.setattr(publisher, 'publish', lambda args: state)
    monkeypatch.setattr(sys, 'argv', ['publish_newspaper.py', '--race-id', args.race_id,
                                     '--history', str(args.history), '--out', str(args.out)])
    assert publisher.main() == (2 if ordinary_primary else 1)


def signoff_fixture(tmp_path):
    args = args_at(tmp_path); args.resume = tmp_path / 'synthetic-edition'; args.resume.mkdir()
    artifact = tmp_path / 'synthetic-existing.pdf'; artifact.write_bytes(b'SYNTHETIC retained artifact')
    inputs = tmp_path / 'synthetic-inputs.json'; publisher.save(inputs, {
        'card': {'off_at': '2030-11-14T20:00:00+09:00'}, 'forecast': {'saved_at': '2030-11-13T20:00:00+09:00'}})
    state_path = args.resume / 'publication-state.json'; publisher.save(state_path, {
        'race_id': args.race_id, 'status': 'PENDING_VISUAL_REVIEW', 'scope': 'SYNTHETIC_ONLY', 'pages': 1,
        'checklist': {name: True for name in publisher.STAGES}, 'paper_inputs': str(inputs),
        'artifacts': [{'path': str(artifact), 'sha256': publisher.sha(artifact)}]})
    args.reviewed_pages = '1'; args.reviewer = 'synthetic-test'; args.visual_review = 'SYNTHETIC fixture; no actual visual certification'
    return args, artifact, state_path


def test_signoff_json_denial_preserves_pending_state_and_reports_no_publication(tmp_path, monkeypatch):
    args, artifact, path = signoff_fixture(tmp_path); old = path.read_bytes(); hashes = []
    original = publisher.sha
    monkeypatch.setattr(publisher, 'sha', lambda path: hashes.append(str(path)) or original(path))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_000_000))
    state = publisher.review(args)
    assert str(artifact) in hashes and state['status'] == 'INCOMPLETE' and state['paper_deferred']
    assert not state['visual_review_saved'] and not state['publication_record_saved']
    assert 'published_at' not in state and 'visual_review' not in state and path.read_bytes() == old


def test_signoff_exact_small_json_uses_explicit_reserve_without_startup_gate(tmp_path, monkeypatch):
    args, _, _ = signoff_fixture(tmp_path); args.config = tmp_path / 'selected.json'; stale = tmp_path / 'stale.json'
    for path, reserve in ((args.config, 123), (stale, 50_000_000)):
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1', 'storage_policy': {'reserve_bytes': reserve}}))
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(stale))
    monkeypatch.setattr(publisher, 'require_publication_storage', Mock(side_effect=AssertionError('review used startup allowance')))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_000))
    state = publisher.review(args)
    assert state['status'] == 'PROVISIONAL_PUBLISHED' and not state.get('paper_deferred')
