"""A denied feedback import must not damage existing or unrelated originals."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from prism_learning import local_feedback as feedback
from test_local_feedback import fixture


def ingest(path, values=None, **options):
    forecast, result, settlement, card, timestamp = values or fixture()
    return feedback.ingest_feedback(path, forecast, result, settlement,
                                    recorded_at=timestamp, card=card, **options)


def disk_free(monkeypatch, amount):
    probe = Mock(return_value=SimpleNamespace(free=amount))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    return probe


def test_low_space_new_import_never_opens_or_creates_database_or_parent(tmp_path, monkeypatch):
    path = tmp_path / 'not-created' / 'feedback.sqlite'
    disk_free(monkeypatch, 20_000_000)
    connect = Mock(side_effect=AssertionError('a denied new import opened SQLite'))
    monkeypatch.setattr(feedback, '_connect', connect)
    with pytest.raises(feedback.FeedbackStorageAdmissionError) as rejected:
        ingest(path)
    decision = rejected.value.decision
    assert decision['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert decision['admitted'] is False and decision['reserve_bytes'] == 20_000_000
    assert decision['payload_bytes'] > 0 and decision['required_free_bytes'] > 21_000_000
    assert decision['estimate_only'] and not decision['space_reserved'] and not decision['success_guaranteed']
    assert not path.parent.exists()
    connect.assert_not_called()


def test_existing_exact_import_at_zero_space_is_read_only_and_does_not_probe(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    first = ingest(path)
    original = path.read_bytes()
    real_connect = feedback._connect
    calls = []

    @contextmanager
    def read_only_connect(path, read_only=False):
        calls.append(read_only)
        assert read_only, 'idempotent import opened a writable connection'
        with real_connect(path, read_only=True) as connection:
            yield connection

    monkeypatch.setattr(feedback, '_connect', read_only_connect)
    probe = Mock(side_effect=AssertionError('idempotent import probed disk capacity'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    replay = ingest(path)
    assert replay == {**first, 'created': False}
    assert calls == [True] and path.read_bytes() == original
    probe.assert_not_called()


def test_existing_changed_content_is_conflict_before_capacity_deferral(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    values = fixture()
    ingest(path, values)
    original = path.read_bytes()
    changed = deepcopy(values)
    changed[0]['records'][0]['diagnoses'][0]['reason'] = 'different retained input'
    probe = Mock(side_effect=AssertionError('conflict incorrectly became capacity deferral'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    with pytest.raises(ValueError, match='same original identity has changed content'):
        ingest(path, changed)
    assert path.read_bytes() == original
    probe.assert_not_called()


def test_unrelated_database_low_space_keeps_existing_bytes_and_schema(tmp_path, monkeypatch):
    path = tmp_path / 'coexisting.sqlite'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE retained_original (content TEXT)')
        connection.execute('INSERT INTO retained_original VALUES (?)', ('unchanged unrelated record',))
    original = path.read_bytes()
    disk_free(monkeypatch, 0)
    with pytest.raises(feedback.FeedbackStorageAdmissionError):
        ingest(path)
    assert path.read_bytes() == original
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        assert connection.execute('SELECT content FROM retained_original').fetchone()[0] == 'unchanged unrelated record'
        assert connection.execute("SELECT name FROM sqlite_master WHERE name LIKE 'lf_%'").fetchall() == []


def test_corrupt_database_is_not_silently_treated_as_missing_feedback_table(tmp_path, monkeypatch):
    path = tmp_path / 'corrupt.sqlite'
    original = b'this is not an SQLite database'
    path.write_bytes(original)
    probe = Mock(side_effect=AssertionError('corrupt database incorrectly reached admission'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    with pytest.raises(sqlite3.DatabaseError):
        ingest(path)
    assert path.read_bytes() == original
    probe.assert_not_called()


def test_admission_exact_boundary_and_one_byte_short_do_not_create_paths(tmp_path, monkeypatch):
    path = tmp_path / 'unused' / 'feedback.sqlite'
    probe = disk_free(monkeypatch, 21_012_287)
    denied = feedback.assess_feedback_storage(path, 4097)
    assert denied['estimated_payload_page_bytes'] == 12_288
    assert denied['required_free_bytes'] == 21_012_288
    assert denied['status'] == 'DEFERRED_INSUFFICIENT_STORAGE'
    assert probe.call_args.args == (tmp_path,)
    disk_free(monkeypatch, 21_012_288)
    admitted = feedback.assess_feedback_storage(path, 4097)
    assert admitted['status'] == 'ADMITTED' and admitted['admitted']
    assert not path.parent.exists()


def test_database_file_symlink_probes_the_actual_target_directory(tmp_path, monkeypatch):
    target_directory = tmp_path / 'actual-volume'
    target_directory.mkdir()
    target = target_directory / 'feedback.sqlite'
    target.write_bytes(b'')
    links = tmp_path / 'links'
    links.mkdir()
    link = links / 'feedback.sqlite'
    link.symlink_to(target)
    probe = disk_free(monkeypatch, 21_000_000)
    result = feedback.assess_feedback_storage(link, 0)
    assert probe.call_args.args == (target_directory,)
    assert result['probe_directory'] == str(target_directory)


@pytest.mark.parametrize('name,value', [
    ('reserve_bytes', True), ('reserve_bytes', -1), ('reserve_bytes', 1.5),
    ('reserve_bytes', '20000000'), ('reserve_bytes', None),
    ('payload_bytes', False), ('payload_bytes', -1), ('payload_bytes', 1.5),
    ('payload_bytes', '10'), ('payload_bytes', None),
])
def test_invalid_byte_counts_fail_before_capacity_probe(tmp_path, monkeypatch, name, value):
    probe = Mock(side_effect=AssertionError('invalid byte count reached storage probe'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    arguments = {'payload_bytes': 100, 'reserve_bytes': 20_000_000, name: value}
    with pytest.raises(ValueError, match=name):
        feedback.assess_feedback_storage(tmp_path / 'feedback.sqlite', **arguments)
    probe.assert_not_called()


@pytest.mark.parametrize('value', [True, -1, 1.5, '20000000', None])
def test_invalid_ingest_reserve_fails_before_any_database_open(tmp_path, monkeypatch, value):
    connect = Mock(side_effect=AssertionError('invalid reserve opened SQLite'))
    monkeypatch.setattr(feedback, '_connect', connect)
    with pytest.raises(ValueError, match='reserve_bytes'):
        ingest(tmp_path / 'feedback.sqlite', reserve_bytes=value)
    connect.assert_not_called()


def test_explicit_nonnegative_reserve_only_affects_feedback_estimate(tmp_path, monkeypatch):
    disk_free(monkeypatch, 1_000_017)
    value = feedback.assess_feedback_storage(tmp_path / 'feedback.sqlite', 0, reserve_bytes=17)
    assert value['required_free_bytes'] == 1_000_017 and value['admitted']
    assert value['reserve_bytes'] == 17 and value['estimated_payload_page_bytes'] == 0
    assert feedback.assess_feedback_storage(tmp_path / 'feedback.sqlite', 0)['reserve_bytes'] == 20_000_000


def test_actual_insert_payload_counts_exact_UTF8_strings_saved_in_all_tables(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    captured = []
    real_assessment = feedback.assess_feedback_storage

    def assess(path, payload_bytes, *, reserve_bytes):
        captured.append((payload_bytes, reserve_bytes))
        return real_assessment(path, payload_bytes, reserve_bytes=reserve_bytes)

    monkeypatch.setattr(feedback, 'assess_feedback_storage', assess)
    assert ingest(path, reserve_bytes=123)['created']
    values = []
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        for table in ('lf_feedback', 'lf_input_originals', 'lf_agent_reviews', 'lf_entity_reviews'):
            values.extend(value for row in connection.execute('SELECT * FROM ' + table)
                          for value in row if isinstance(value, str))
    expected = sum(len(value.encode('utf-8')) for value in values)
    assert captured == [(expected, 123)]
    assert expected > sum(map(len, values)), 'Japanese originals must use byte counts, not character counts'


def test_inside_write_recheck_preserves_idempotence_after_lookup_race(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    first = ingest(path)
    original = path.read_bytes()
    monkeypatch.setattr(feedback, '_existing_feedback', lambda *args: None)
    assert ingest(path) == {**first, 'created': False}
    assert path.read_bytes() == original


def test_context_and_entity_readers_remain_available_without_storage_probe(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    ingest(path)
    probe = Mock(side_effect=AssertionError('read-only feedback access probed capacity'))
    monkeypatch.setattr(feedback.shutil, 'disk_usage', probe)
    context = feedback.read_feedback_context(path, as_of='2026-01-02T10:00:00+00:00')
    assert len(context['reviews']) == 1
    horse = feedback.read_entity_feedback(path, subject_type='HORSE', source_identity='official:JRA:101',
                                         as_of='2026-01-02T10:00:00+00:00')
    assert len(horse['reviews']) == 1
    probe.assert_not_called()


def test_unexpected_real_sqlite_full_rolls_back_and_preserves_existing_context(tmp_path, monkeypatch):
    path = tmp_path / 'feedback.sqlite'
    disk_free(monkeypatch, 100_000_000)
    ingest(path)
    second = fixture(day=2)
    second[0]['records'][0]['diagnoses'][0]['reason'] = 'large retained input ' * 10_000
    real_connect = sqlite3.connect

    def constrained_connection(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        if not kwargs.get('uri', False):
            pages = connection.execute('PRAGMA page_count').fetchone()[0]
            connection.execute('PRAGMA max_page_count=' + str(pages))
        return connection

    monkeypatch.setattr(feedback.sqlite3, 'connect', constrained_connection)
    with pytest.raises(feedback.FeedbackStorageAdmissionError) as rejected:
        ingest(path, second)
    decision = rejected.value.decision
    assert decision['failure_basis'] == 'unexpected_sqlite_full'
    assert decision['status'] == 'DEFERRED_INSUFFICIENT_STORAGE' and not decision['admitted']
    assert decision['initial_admission_status'] == 'ADMITTED'
    assert decision['partial_database_may_exist'] and decision['free_bytes'] == 100_000_000
    assert 'unexpected SQLite full after estimated admission' in str(rejected.value)
    assert 'free bytes <' not in str(rejected.value)
    assert rejected.value.__cause__.sqlite_errorcode == sqlite3.SQLITE_FULL
    with real_connect(path.as_uri() + '?mode=ro', uri=True) as connection:
        assert connection.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 1
        assert connection.execute('PRAGMA journal_mode').fetchone()[0] == 'delete'
        assert connection.execute('PRAGMA synchronous').fetchone()[0] == 2
    context = feedback.read_feedback_context(path, as_of='2026-01-03T10:00:00+00:00')
    assert len(context['reviews']) == 1
    assert context['reviews'][0]['race_id'].startswith('20260101-')


def test_other_write_operational_error_remains_an_ordinary_error(tmp_path, monkeypatch):
    disk_free(monkeypatch, 100_000_000)
    error = sqlite3.OperationalError('synthetic database busy')
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY

    @contextmanager
    def failing_connection(*args, **kwargs):
        raise error
        yield  # Keep the context manager protocol without opening SQLite.

    monkeypatch.setattr(feedback, '_connect', failing_connection)
    with pytest.raises(sqlite3.OperationalError) as caught:
        ingest(tmp_path / 'feedback.sqlite')
    assert caught.value is error
