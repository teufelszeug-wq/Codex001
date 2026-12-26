"""Synthetic RAM-only checks for the stdlib exact-byte exporter bridge."""
import errno
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import write_newspaper_input as bridge
from prism_paper import storage

RACE = '20301115-JRA-KYOTO-11'
DATA = ('{ "schema": "prism.newspaper_inputs/v1",\n'
        f' "race_id":"{RACE}", "SYNTHETIC":"日本語 🐎" }}\n').encode('utf-8')


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=100_000_000))


def config(path, policy):
    path.write_text(json.dumps({'schema': 'prism.operations_config/v1', 'storage_policy': policy}))
    return path


def test_exact_utf8_bytes_are_not_reserialized(tmp_path, monkeypatch):
    path = tmp_path / 'new.json'
    monkeypatch.setattr(bridge.json, 'dumps', Mock(side_effect=AssertionError('input reserialized')))
    receipt, code = bridge.write_input(path, DATA, RACE)
    assert code == 0 and receipt['status'] == 'SAVED' and receipt['json_saved'] is True
    assert path.read_bytes() == DATA and receipt['payload_bytes'] == len(DATA)
    assert receipt['payload_sha256'] == sha256(DATA).hexdigest()
    assert receipt['paper_storage_admission']['required_free_bytes'] == 20_012_288
    assert not list(tmp_path.glob('*.tmp'))


def test_denial_precedes_temporary_open_and_binds_exact_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=20_012_287))
    original = Path.open
    def opened(path, mode='r', *args, **kw):
        assert not any(flag in mode for flag in 'wax+'), 'denied JSON opened a temporary'
        return original(path, mode, *args, **kw)
    monkeypatch.setattr(Path, 'open', opened)
    receipt, code = bridge.write_input(tmp_path / 'no-output.json', DATA, RACE)
    assert code == 1 and receipt['status'] == 'INCOMPLETE' and receipt['json_saved'] is False
    assert receipt['dependent_work_started'] is False
    decision, = receipt['paper_deferred']
    assert decision['admitted'] is False and decision['payload_bytes'] == len(DATA)
    assert receipt['payload_sha256'] == sha256(DATA).hexdigest() and list(tmp_path.iterdir()) == []


def test_explicit_policy_beats_missing_inherited_config(tmp_path, monkeypatch):
    path = config(tmp_path / 'explicit.json', {'reserve_bytes': 123, 'new_forecast_bytes': 99})
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(tmp_path / 'stale-missing.json'))
    receipt, code = bridge.write_input(tmp_path / 'new.json', DATA, RACE, path)
    assert code == 0 and receipt['paper_storage_admission']['reserve_bytes'] == 123
    assert receipt['paper_storage_admission']['required_free_bytes'] == 123 + 4096 + 8192


@pytest.mark.parametrize('policy', [None, [], {'reserve_bytes': True}, {'reserve_bytes': 1.0},
                                   {'reserve_bytes': -1}, {'unknown': 0}])
def test_invalid_policy_is_ordinary_without_output(tmp_path, policy):
    path = config(tmp_path / 'invalid.json', policy)
    with pytest.raises(ValueError):
        bridge.write_input(tmp_path / 'absent.json', DATA, RACE, path)
    assert sorted(row.name for row in tmp_path.iterdir()) == ['invalid.json']


@pytest.mark.parametrize('kind', ['existing', 'dangling', 'missing-parent'])
def test_invalid_destination_never_probes_or_creates(tmp_path, monkeypatch, kind):
    path = tmp_path / 'output.json'
    if kind == 'existing': path.write_bytes(b'SYNTHETIC retained')
    if kind == 'dangling': path.symlink_to(tmp_path / 'absent-original')
    if kind == 'missing-parent': path = tmp_path / 'absent-directory' / 'output.json'
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('invalid target probed')))
    with pytest.raises((ValueError, FileExistsError)):
        bridge.write_input(path, DATA, RACE)
    if kind == 'existing': assert path.read_bytes() == b'SYNTHETIC retained'
    if kind == 'dangling': assert path.is_symlink() and not path.exists()
    if kind == 'missing-parent': assert not path.parent.exists()
    assert not list(tmp_path.glob('*.tmp'))


def test_enospc_preserves_temporary_and_capacity_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(os, 'fsync', Mock(side_effect=OSError(errno.ENOSPC, 'SYNTHETIC full')))
    path = tmp_path / 'output.json'
    receipt, code = bridge.write_input(path, DATA, RACE)
    decision, = receipt['paper_deferred']
    assert code == 1 and receipt['json_saved'] is False and not path.exists()
    assert decision['storage_exhausted'] is True and decision['partial_files_retained'] is True
    assert decision['target_committed'] is False and Path(decision['temporary_path']).read_bytes() == DATA


@pytest.mark.parametrize('data', [b'not-json', b'{}', b'{"schema":"prism.newspaper_inputs/v1","race_id":"wrong"}', b'\xff'])
def test_invalid_envelope_never_probes_storage(tmp_path, monkeypatch, data):
    monkeypatch.setattr(storage.shutil, 'disk_usage', Mock(side_effect=AssertionError('bad input probed')))
    with pytest.raises(ValueError): bridge.write_input(tmp_path / 'absent.json', data, RACE)
    assert list(tmp_path.iterdir()) == []


def test_cli_ordinary_failure_is_stderr_exit_two_without_payload(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(DATA)))
    monkeypatch.setattr(bridge, 'write_input', Mock(side_effect=PermissionError('SYNTHETIC denied')))
    assert bridge.main(['--out', str(tmp_path / 'out.json'), '--race', RACE]) == 2
    output = capsys.readouterr()
    assert output.out == '' and 'PermissionError: SYNTHETIC denied' in output.err
    assert '日本語' not in output.err and list(tmp_path.iterdir()) == []
