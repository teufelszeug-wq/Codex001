"""Synthetic RAM-only text storage checks, not forecasts or publications."""
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import write_roundtable_article as bridge
from prism_paper import storage

RACE = '20301115-JRA-KYOTO-11'
DATA = '# SYNTHETIC 座談会 🐎\n\n全頭の合成記事。\n'.encode('utf-8')


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv('PRISM_OPERATIONS_CONFIG', raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'unused-config'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=100_000_000))


def test_exact_text_bytes_and_distinct_stage(tmp_path):
    target = tmp_path / 'article.md'
    receipt, code = bridge.write_article(target, DATA, RACE)
    assert code == 0 and receipt['status'] == 'SAVED' and receipt['text_saved'] is True
    assert target.read_bytes() == DATA and len(DATA) > len(DATA.decode())
    assert receipt['payload_sha256'] == sha256(DATA).hexdigest()
    decision = receipt['paper_storage_admission']
    assert decision['stage'] == 'roundtable_markdown_write' and decision['text_saved'] is True
    assert 'json_saved' not in decision and 'text temporary bytes' in decision['payload_basis']
    assert decision['required_free_bytes'] == 20_012_288
    assert not list(tmp_path.glob('*.tmp'))


def test_full_temporary_boundary_and_no_write_on_denial(tmp_path, monkeypatch):
    target = tmp_path / 'article.md'; data = b'x' * 4097
    required = 20_000_000 + 8192 + 8192
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=required - 1))
    original = Path.open
    def readonly(path, mode='r', *args, **kwargs):
        assert not any(flag in mode for flag in 'wax+'), 'denied article opened writable file'
        return original(path, mode, *args, **kwargs)
    with monkeypatch.context() as patcher:
        patcher.setattr(Path, 'open', readonly)
        receipt, code = bridge.write_article(target, data, RACE)
    assert code == 1 and receipt['status'] == 'INCOMPLETE' and receipt['text_saved'] is False
    assert receipt['dependent_work_started'] is False
    assert receipt['paper_deferred'][0]['required_free_bytes'] == required
    assert not target.exists() and not list(tmp_path.glob('*.tmp'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda path: SimpleNamespace(free=required))
    assert bridge.write_article(target, data, RACE)[1] == 0
    assert target.read_bytes() == data


@pytest.mark.parametrize('kind', ['existing', 'dangling', 'directory', 'missing-parent'])
def test_output_rejection_precedes_payload_and_bad_config(tmp_path, monkeypatch, kind):
    target = tmp_path / 'article.md'
    if kind == 'existing': target.write_bytes(b'SYNTHETIC retained')
    elif kind == 'dangling': target.symlink_to(tmp_path / 'absent-original')
    elif kind == 'directory': target.mkdir()
    else: target = tmp_path / 'missing' / 'article.md'
    monkeypatch.setattr(bridge, 'load_storage_policy', Mock(side_effect=AssertionError('config loaded')))
    with pytest.raises((FileExistsError, ValueError)):
        bridge.write_article(target, b'\xff', 'invalid', '/SYNTHETIC/missing')
    if kind == 'existing': assert target.read_bytes() == b'SYNTHETIC retained'
    if kind == 'dangling': assert target.is_symlink() and not target.exists()
    assert not (tmp_path / 'missing').exists()


@pytest.mark.parametrize('data,race', [(b'', RACE), (b' \n', RACE), (b'\xff', RACE),
                                      (DATA, '../SYNTHETIC')])
def test_invalid_text_or_race_never_writes(tmp_path, monkeypatch, data, race):
    monkeypatch.setattr(bridge, 'load_storage_policy', Mock(side_effect=AssertionError('config loaded')))
    with pytest.raises(ValueError): bridge.write_article(tmp_path / 'article.md', data, race)
    assert list(tmp_path.iterdir()) == []


def test_common_config_precedence_and_big_integer_budget(tmp_path, monkeypatch):
    inherited = tmp_path / 'inherited.json'; explicit = tmp_path / 'explicit.json'
    def config(path, reserve):
        path.write_text(json.dumps({'schema': 'prism.operations_config/v1', 'storage_policy': {'reserve_bytes': reserve}}))
    config(inherited, 10**80); config(explicit, 123)
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(inherited))
    first, code = bridge.write_article(tmp_path / 'first.md', DATA, RACE, explicit)
    assert code == 0 and first['paper_storage_admission']['reserve_bytes'] == 123
    second, code = bridge.write_article(tmp_path / 'second.md', DATA, RACE)
    assert code == 1 and second['budget_decimal_bytes']['reserve_bytes'] == str(10**80)
    assert second['budget_decimal_bytes']['required_free_bytes'] == str(10**80 + 12288)


@pytest.mark.parametrize('phase', ['before-link', 'after-link'])
def test_enospc_preserves_partial_or_linked_target(tmp_path, monkeypatch, phase):
    target = tmp_path / 'article.md'
    if phase == 'before-link':
        monkeypatch.setattr(os, 'fsync', Mock(side_effect=OSError(errno.ENOSPC, 'SYNTHETIC full')))
    else:
        original = Path.unlink
        def unlink(path, *args, **kwargs):
            if path.suffix == '.tmp': raise OSError(errno.ENOSPC, 'SYNTHETIC after link')
            return original(path, *args, **kwargs)
        monkeypatch.setattr(Path, 'unlink', unlink)
    receipt, code = bridge.write_article(target, DATA, RACE)
    assert code == 1 and receipt['text_saved'] is False
    decision, = receipt['paper_deferred']
    assert decision['stage'] == 'roundtable_markdown_write'
    assert decision['storage_exhausted'] and decision['partial_files_retained']
    assert decision['target_committed'] == (phase == 'after-link')
    assert Path(decision['temporary_path']).read_bytes() == DATA
    assert target.exists() == (phase == 'after-link')
    if target.exists(): assert target.read_bytes() == DATA


def test_bridge_refuses_unverified_save(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'write_paper_text_bytes', lambda *a, **k: {'text_saved': False})
    with pytest.raises(ValueError, match='not verified'):
        bridge.write_article(tmp_path / 'article.md', DATA, RACE)


def test_direct_no_site_cli_uses_exact_stdin_bytes(tmp_path):
    target = tmp_path / 'article.md'; config = tmp_path / 'config.json'
    config.write_text(json.dumps({'schema': 'prism.operations_config/v1', 'storage_policy': {'reserve_bytes': 0}}))
    env = {**os.environ, 'PYTHONPATH': '', 'PYTHONDONTWRITEBYTECODE': '1'}
    run = subprocess.run([sys.executable, '-S', str(Path(bridge.__file__)), '--out', str(target),
                          '--race', RACE, '--config', str(config)], input=DATA, env=env, capture_output=True)
    assert run.returncode == 0 and run.stderr == b''
    receipt = json.loads(run.stdout)
    assert receipt['text_saved'] and receipt['payload_sha256'] == sha256(DATA).hexdigest()
    assert target.read_bytes() == DATA
