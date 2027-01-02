"""Synthetic settlement capacity estimates; no fetch, database or original writes."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import storage_policy as storage


def test_settlement_estimate_admits_exact_boundary_and_defers_one_byte_less(tmp_path, monkeypatch):
    available = [27_000_000]
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda _: SimpleNamespace(free=available[0]))
    before = datetime.now(timezone.utc)
    admitted = storage.assess_settlement_storage(tmp_path, reserve_bytes=20_000_000, max_source_bytes=3_000_000)
    after = datetime.now(timezone.utc)
    assert admitted['schema'] == 'prism.settlement_storage_admission/v1'
    assert admitted['stage'] == 'settlement_prepare'
    assert admitted['status'] == 'ADMITTED' and admitted['admitted'] is True
    assert admitted['required_free_bytes'] == admitted['free_bytes'] == 27_000_000
    assert admitted['reserve_bytes'] == 20_000_000 and admitted['max_source_bytes'] == 3_000_000
    assert admitted['raw_copy_allowance_bytes'] == 6_000_000
    assert admitted['overhead_allowance_bytes'] == 1_000_000
    assert admitted['estimated_write_bytes'] == 7_000_000
    assert before <= datetime.fromisoformat(admitted['observed_at']) <= after
    assert datetime.fromisoformat(admitted['observed_at']).utcoffset().total_seconds() == 0
    assert admitted['bytes_unit'] == 'decimal_bytes'
    assert admitted['estimate_only'] is True
    assert admitted['space_reserved'] is admitted['success_guaranteed'] is False
    assert 'new_forecast_bytes' not in admitted
    available[0] -= 1
    deferred = storage.assess_settlement_storage(tmp_path, reserve_bytes=20_000_000, max_source_bytes=3_000_000)
    assert deferred['status'] == 'DEFERRED_INSUFFICIENT_STORAGE' and deferred['admitted'] is False
    assert deferred['required_free_bytes'] == 27_000_000


def test_selected_reserve_and_source_limit_are_used_without_loading_forecast_policy(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'load_storage_policy', Mock(side_effect=AssertionError('policy must be supplied once by caller')))
    monkeypatch.setattr(storage.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1_020_123))
    decision = storage.assess_settlement_storage(tmp_path, reserve_bytes=123, max_source_bytes=10_000)
    assert decision['required_free_bytes'] == 1_020_123
    assert decision['admitted'] is True and decision['reserve_bytes'] == 123
    assert storage.assess_settlement_storage(tmp_path, reserve_bytes=124, max_source_bytes=10_000)['admitted'] is False
    assert storage.assess_settlement_storage(tmp_path, reserve_bytes=0, max_source_bytes=1)['reserve_bytes'] == 0


def test_missing_descendants_probe_existing_parent_without_mkdir_or_file_writes(tmp_path, monkeypatch):
    missing = tmp_path / 'new-race' / 'official-sources'
    probe = Mock(return_value=SimpleNamespace(free=8_000_000))
    monkeypatch.setattr(storage.shutil, 'disk_usage', probe)
    monkeypatch.setattr(Path, 'mkdir', Mock(side_effect=AssertionError('admission must not mkdir')))
    monkeypatch.setattr(Path, 'open', Mock(side_effect=AssertionError('admission must not open files')))
    decision = storage.assess_settlement_storage(missing, reserve_bytes=20_000_000, max_source_bytes=3_000_000)
    assert decision['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert decision['probe_directory'] == str(tmp_path)
    probe.assert_called_once_with(tmp_path)
    assert not missing.exists() and not missing.parent.exists()


@pytest.mark.parametrize('reserve,source', [
    (True, 1), (-1, 1), (1.5, 1), ('20', 1), (None, 1),
    (0, True), (0, 0), (0, -1), (0, 1.5), (0, '3'), (0, None),
])
def test_invalid_integer_budgets_fail_before_capacity_probe(tmp_path, monkeypatch, reserve, source):
    probe = Mock(side_effect=AssertionError('invalid budget reached filesystem capacity probe'))
    monkeypatch.setattr(storage.shutil, 'disk_usage', probe)
    with pytest.raises(ValueError):
        storage.assess_settlement_storage(tmp_path / 'not-created', reserve_bytes=reserve, max_source_bytes=source)
    probe.assert_not_called()
