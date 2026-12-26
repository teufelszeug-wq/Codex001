"""Synthetic candidate admission/replay checks; no live rules are adopted."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from prism_learning import local_feedback as feedback
from test_local_feedback import fixture

AS_OF = '2026-01-02T10:00:00+00:00'
CREATED_AT = '2026-01-02T10:01:00+00:00'
AGENT = 'SYNTHETIC-SPECIALIST'


def candidate(path, **options):
    return feedback.build_calibration_candidate(path, forecaster_id=options.pop('forecaster_id', AGENT),
                                                as_of=AS_OF, created_at=CREATED_AT, **options)


def free(monkeypatch, amount):
    probe = Mock(return_value=SimpleNamespace(free=amount))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    return probe


def seed_feedback(path, monkeypatch):
    free(monkeypatch, 100_000_000)
    forecast, result, settlement, card, timestamp = fixture()
    return feedback.ingest_feedback(path, forecast, result, settlement,
                                    recorded_at=timestamp, card=card)


def test_denied_absent_candidate_never_opens_sqlite_or_creates_parent(tmp_path, monkeypatch):
    path = tmp_path / 'absent-parent' / 'candidate.sqlite'
    free(monkeypatch, 20_000_000)
    connect = Mock(side_effect=AssertionError('denied candidate opened SQLite'))
    monkeypatch.setattr(feedback, '_connect', connect)
    with pytest.raises(feedback.FeedbackStorageAdmissionError) as rejected:
        candidate(path)
    decision = rejected.value.decision
    assert decision['stage'] == 'calibration_candidate_write'
    assert decision['status'] == 'DEFERRED_INSUFFICIENT_STORAGE' and not decision['admitted']
    assert decision['reserve_bytes'] == 20_000_000 and decision['payload_bytes'] > 0
    assert decision['required_free_bytes'] > 21_000_000
    assert decision['estimate_only'] and not decision['space_reserved'] and not decision['success_guaranteed']
    assert not path.parent.exists()
    connect.assert_not_called()


def test_exact_candidate_replay_is_read_only_without_probe(tmp_path, monkeypatch):
    path = tmp_path / 'candidate.sqlite'
    free(monkeypatch, 100_000_000)
    original = candidate(path)
    before = path.read_bytes()
    real = feedback._connect
    modes = []

    @contextmanager
    def only_read(source, read_only=False):
        modes.append(read_only)
        assert read_only, 'exact candidate replay opened a writable connection'
        with real(source, read_only=True) as connection:
            yield connection

    monkeypatch.setattr(feedback, '_connect', only_read)
    probe = Mock(side_effect=AssertionError('exact candidate replay probed capacity'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    assert candidate(path) == original
    assert modes == [True] and path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ['candidate.sqlite']
    probe.assert_not_called()


def test_low_space_existing_feedback_remains_unchanged_and_never_writable(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    seed_feedback(path, monkeypatch)
    before = path.read_bytes()
    real = feedback._connect
    modes = []

    @contextmanager
    def only_read(source, read_only=False):
        modes.append(read_only)
        assert read_only
        with real(source, read_only=True) as connection:
            yield connection

    monkeypatch.setattr(feedback, '_connect', only_read)
    free(monkeypatch, 0)
    with pytest.raises(feedback.FeedbackStorageAdmissionError):
        candidate(path)
    assert modes == [True] and path.read_bytes() == before


@pytest.mark.parametrize('kind', ['unrelated', 'corrupt', 'directory', 'broken_symlink'])
def test_existing_non_feedback_source_is_not_substituted_as_empty(tmp_path, monkeypatch, kind):
    path = tmp_path / 'source.sqlite'
    if kind == 'unrelated':
        with sqlite3.connect(path) as connection:
            connection.execute('CREATE TABLE retained_original (value TEXT)')
            connection.execute('INSERT INTO retained_original VALUES (?)', ('unchanged',))
    elif kind == 'corrupt':
        path.write_bytes(b'not a SQLite original\n')
    elif kind == 'directory':
        path.mkdir()
    else:
        path.symlink_to(tmp_path / 'missing-target.sqlite')
    before = path.read_bytes() if path.is_file() else None
    probe = Mock(side_effect=AssertionError('invalid source became capacity deferral'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    with pytest.raises((sqlite3.DatabaseError, OSError)):
        candidate(path)
    if before is not None:
        assert path.read_bytes() == before
    assert not (tmp_path / 'missing-target.sqlite').exists()
    probe.assert_not_called()


def test_existing_feedback_without_candidate_table_adds_schema_only_after_admission(tmp_path, monkeypatch):
    path = tmp_path / 'legacy-feedback.sqlite'
    seed_feedback(path, monkeypatch)
    with sqlite3.connect(path) as connection:
        connection.execute('DROP TABLE lf_calibration_candidates')
    before = path.read_bytes()
    free(monkeypatch, 0)
    with pytest.raises(feedback.FeedbackStorageAdmissionError):
        candidate(path)
    assert path.read_bytes() == before
    free(monkeypatch, 100_000_000)
    result = candidate(path)
    assert result['status'] == 'INSUFFICIENT_PROBABILITY_HISTORY' and result['adopted'] is False
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        assert connection.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 1
        assert connection.execute('SELECT count(*) FROM lf_calibration_candidates').fetchone()[0] == 1


def test_payload_admission_counts_actual_sql_utf8_strings_and_common_reserve(tmp_path, monkeypatch):
    path = tmp_path / 'candidate.sqlite'
    free(monkeypatch, 100_000_000)
    real = feedback.assess_feedback_storage
    calls = []

    def assess(source, payload_bytes, *, reserve_bytes):
        calls.append((payload_bytes, reserve_bytes))
        return real(source, payload_bytes, reserve_bytes=reserve_bytes)

    monkeypatch.setattr(feedback, 'assess_feedback_storage', assess)
    result = candidate(path, forecaster_id=AGENT + '-日本語', reserve_bytes=123)
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        row = connection.execute('SELECT * FROM lf_calibration_candidates').fetchone()
    strings = [value for value in row if isinstance(value, str)]
    expected = sum(len(value.encode('utf-8')) for value in strings)
    assert calls == [(expected, 123)]
    assert expected > sum(map(len, strings))
    assert json.loads(row[-1]) == result and feedback.verify_candidate_integrity(result)


@pytest.mark.parametrize('reserve', [-1, True, 1.5, '20000000', None])
def test_invalid_new_candidate_reserve_never_creates_database(tmp_path, monkeypatch, reserve):
    path = tmp_path / 'missing' / 'candidate.sqlite'
    probe = Mock(side_effect=AssertionError('invalid reserve probed capacity'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    with pytest.raises(ValueError, match='reserve_bytes must be a nonnegative integer'):
        candidate(path, reserve_bytes=reserve)
    assert not path.parent.exists()
    probe.assert_not_called()


def test_database_appearing_during_admission_is_not_replaced_with_empty_history(tmp_path, monkeypatch):
    path = tmp_path / 'appeared.sqlite'
    free(monkeypatch, 100_000_000)
    real = feedback.assess_feedback_storage
    before = []

    def appeared(source, payload_bytes, *, reserve_bytes):
        decision = real(source, payload_bytes, reserve_bytes=reserve_bytes)
        with sqlite3.connect(path) as connection:
            connection.execute('CREATE TABLE retained_original (value TEXT)')
        before.append(path.read_bytes())
        return decision

    monkeypatch.setattr(feedback, 'assess_feedback_storage', appeared)
    with pytest.raises(sqlite3.OperationalError, match='no such table: lf_feedback'):
        candidate(path)
    assert path.read_bytes() == before[0]


def test_candidate_write_rechecks_for_concurrent_identical_candidate(tmp_path, monkeypatch):
    path = tmp_path / 'candidate.sqlite'
    free(monkeypatch, 100_000_000)
    existing = candidate(path)
    before = path.read_bytes()
    real = feedback._read_calibration_candidate
    calls = []

    def first_lookup_misses(connection, candidate_id, **options):
        calls.append(options.get('allow_missing_table', False))
        return None if len(calls) == 1 else real(connection, candidate_id, **options)

    monkeypatch.setattr(feedback, '_read_calibration_candidate', first_lookup_misses)
    assert candidate(path) == existing
    assert calls == [True, False] and path.read_bytes() == before


def test_unexpected_real_sqlite_full_rolls_back_candidate_and_keeps_feedback(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    seed_feedback(path, monkeypatch)
    real_writer = feedback._calibration_writer

    @contextmanager
    def constrained_writer(source, source_state):
        with real_writer(source, source_state) as connection:
            pages = connection.execute('PRAGMA page_count').fetchone()[0]
            connection.execute('PRAGMA max_page_count=' + str(pages))
            yield connection

    monkeypatch.setattr(feedback, '_calibration_writer', constrained_writer)
    with pytest.raises(feedback.FeedbackStorageAdmissionError) as rejected:
        candidate(path, forecaster_id='SYNTHETIC-' + '大きい候補' * 5_000)
    decision = rejected.value.decision
    assert decision['stage'] == 'calibration_candidate_write'
    assert decision['failure_basis'] == 'unexpected_sqlite_full' and not decision['admitted']
    assert decision['initial_admission_status'] == 'ADMITTED' and decision['partial_database_may_exist']
    assert rejected.value.__cause__.sqlite_errorcode == sqlite3.SQLITE_FULL
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        assert connection.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 1
        assert connection.execute('SELECT count(*) FROM lf_calibration_candidates').fetchone()[0] == 0
    assert len(feedback.read_feedback_context(path, as_of=AS_OF)['reviews']) == 1


def test_non_full_write_error_remains_an_ordinary_error(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    seed_feedback(path, monkeypatch)
    error = sqlite3.OperationalError('synthetic database busy')
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY

    @contextmanager
    def busy_writer(source, source_state):
        raise error
        yield

    monkeypatch.setattr(feedback, '_calibration_writer', busy_writer)
    with pytest.raises(sqlite3.OperationalError) as caught:
        candidate(path)
    assert caught.value is error


@pytest.mark.parametrize('kind', ['closed_wal', 'active_wal', 'active_rollback_journal'])
def test_unsupported_sqlite_sidecar_state_is_rejected_before_read_connect(tmp_path, monkeypatch, kind):
    path = tmp_path / 'candidate.sqlite'
    free(monkeypatch, 100_000_000)
    candidate(path)
    owner = sqlite3.connect(path)
    if kind in {'closed_wal', 'active_wal'}:
        assert owner.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        if kind == 'closed_wal':
            owner.close()
            owner = None
        else:
            owner.execute('CREATE TABLE retained_wal_original (value TEXT)')
            owner.commit()
    else:
        owner.execute('CREATE TABLE retained_journal_original (value TEXT)')
        owner.commit()
        owner.execute('INSERT INTO retained_journal_original VALUES (?)', ('uncommitted',))
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    read = Mock(side_effect=AssertionError('unsupported sidecar state opened SQLite'))
    probe = Mock(side_effect=AssertionError('unsupported source became capacity deferral'))
    monkeypatch.setattr(feedback, '_connect', read)
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    try:
        with pytest.raises(ValueError, match='WAL|journal sidecars'):
            candidate(path)
        after = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
        assert after == before
        read.assert_not_called()
        probe.assert_not_called()
    finally:
        if owner is not None:
            owner.close()


@pytest.mark.parametrize('change', ['removed', 'replaced'])
def test_existing_source_removed_or_replaced_during_admission_is_not_created_again(tmp_path, monkeypatch, change):
    path = tmp_path / 'feedback.sqlite'
    seed_feedback(path, monkeypatch)
    real = feedback.assess_feedback_storage
    replacement = []

    def changed(source, payload_bytes, *, reserve_bytes):
        decision = real(source, payload_bytes, reserve_bytes=reserve_bytes)
        path.unlink()
        if change == 'replaced':
            with sqlite3.connect(path) as connection:
                connection.execute('CREATE TABLE retained_replacement (value TEXT)')
            replacement.append(path.read_bytes())
        return decision

    monkeypatch.setattr(feedback, 'assess_feedback_storage', changed)
    with pytest.raises((OSError, ValueError)) as caught:
        candidate(path)
    assert not isinstance(caught.value, feedback.FeedbackStorageAdmissionError)
    if change == 'removed':
        assert not path.exists()
    else:
        assert path.read_bytes() == replacement[0]
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
            assert connection.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'lf_%'").fetchone()[0] == 0


@pytest.mark.parametrize('code', [errno.ENOSPC, errno.EACCES])
def test_filesystem_failure_after_admission_is_classified_without_hiding_other_errors(tmp_path, monkeypatch, code):
    free(monkeypatch, 100_000_000)
    error = OSError(code, 'synthetic admitted writer filesystem failure')

    @contextmanager
    def failed_writer(source, source_state):
        raise error
        yield

    monkeypatch.setattr(feedback, '_calibration_writer', failed_writer)
    if code == errno.ENOSPC:
        with pytest.raises(feedback.FeedbackStorageAdmissionError) as caught:
            candidate(tmp_path / 'candidate.sqlite')
        decision = caught.value.decision
        assert decision['failure_basis'] == 'unexpected_filesystem_full'
        assert decision['initial_admission_status'] == 'ADMITTED' and decision['partial_database_may_exist']
        assert decision['errno'] == errno.ENOSPC and caught.value.__cause__ is error
        assert 'unexpected filesystem full' in str(caught.value)
    else:
        with pytest.raises(OSError) as caught:
            candidate(tmp_path / 'candidate.sqlite')
        assert caught.value is error


def test_calibrate_cli_explicit_common_reserve_defers_without_creating_database(tmp_path):
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'run_local_feedback.py'
    explicit = tmp_path / 'explicit.json'
    other = tmp_path / 'environment.json'
    explicit.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                    'storage_policy': {'reserve_bytes': 10**18}}))
    other.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                 'storage_policy': {'reserve_bytes': 0}}))
    path = tmp_path / 'missing-parent' / 'candidate.sqlite'
    args = [sys.executable, str(script), '--db', str(path), '--config', str(explicit), 'calibrate',
            '--forecaster', AGENT, '--as-of', AS_OF, '--created-at', CREATED_AT]
    result = subprocess.run(args, env={**os.environ, 'PRISM_OPERATIONS_CONFIG': str(other)},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 1, result.stdout + result.stderr
    value = json.loads(result.stdout)
    assert value['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert value['stage'] == 'calibration_candidate_write' and value['reserve_bytes'] == 10**18
    assert value['pipeline_status'] == 'INCOMPLETE' and not value['candidate_created'] and not value['calibration_adopted']
    assert not path.parent.exists()


def test_calibrate_cli_exact_replay_succeeds_with_large_common_reserve(tmp_path, monkeypatch):
    path = tmp_path / 'candidate.sqlite'
    free(monkeypatch, 100_000_000)
    existing = candidate(path)
    before = path.read_bytes()
    config = tmp_path / 'operations.json'
    config.write_text(json.dumps({'schema': 'prism.operations_config/v1',
                                  'storage_policy': {'reserve_bytes': 10**18}}))
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'run_local_feedback.py'
    result = subprocess.run([sys.executable, str(script), '--db', str(path), '--config', str(config),
                             'calibrate', '--forecaster', AGENT, '--as-of', AS_OF, '--created-at', CREATED_AT],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == existing and path.read_bytes() == before
