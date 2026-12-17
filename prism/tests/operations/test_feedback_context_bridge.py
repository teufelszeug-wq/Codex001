"""Synthetic freeze/resume checks; these do not count as live learning."""
from datetime import datetime, timedelta, timezone
import json
import gzip
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_forecast_batch import (prepare_feedback_context, feedback_bytes,
    read_saved_feedback_context, save_feedback_context_bytes)


def inputs(tmp_path):
    now = datetime.now(timezone.utc)
    race = (now + timedelta(days=2)).strftime('%Y%m%d') + '-JRA-TOKYO-12'
    folder = tmp_path / race
    folder.mkdir()
    card = {'race_id': race, 'off_at': (now + timedelta(days=2)).isoformat(), 'source_sha256': 'f' * 64}
    path = folder / 'racecard.json'
    path.write_text(json.dumps(card))
    return path, card


def test_context_is_frozen_once_and_bound_to_the_new_edition_and_source(tmp_path):
    path, card = inputs(tmp_path)
    (tmp_path / 'learning.sqlite').write_bytes(b'synthetic database fingerprint')

    def context(db, as_of, current_race_id):
        return {'schema': 'prism.local_feedback_context/v1', 'as_of': as_of,
            'current_race_id': current_race_id, 'reviews': [], 'validated_calibration_candidates': []}

    with patch('run_forecast_batch.read_feedback_context', side_effect=context) as reader:
        frozen = prepare_feedback_context(tmp_path, path, update_from=2)
        original = frozen.read_bytes()
        (tmp_path / 'learning.sqlite').write_bytes(b'database advanced after capture')
        assert prepare_feedback_context(tmp_path, path, update_from=2) == frozen
        assert frozen.read_bytes() == original
        assert reader.call_count == 1
    assert frozen.name == 'feedback-context-v3.json.gz'
    value = json.loads(gzip.decompress(original))
    assert value['usage'] == 'AUDIT_CONTEXT_NOT_SCORE_ADOPTION'
    assert value['racecard_source_sha256'] == card['source_sha256']
    assert len(value['source_database_sha256']) == 64
    changed = {**card, 'source_sha256': 'e' * 64}
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match='identity or card source mismatch'):
        prepare_feedback_context(tmp_path, path, update_from=2)


def test_legacy_saved_originals_are_not_enriched_and_absent_db_is_optional(tmp_path):
    path, _ = inputs(tmp_path)
    assert prepare_feedback_context(tmp_path, path) is None
    (tmp_path / 'learning.sqlite').write_bytes(b'synthetic')
    original = path.parent / 'v1.json'
    original.write_bytes(b'original preceding-day forecast')
    assert prepare_feedback_context(tmp_path, path) is None
    assert original.read_bytes() == b'original preceding-day forecast'
    assert not list(path.parent.glob('feedback-context-*.json'))


def test_broken_optional_feedback_db_records_the_cause_without_inventing_reviews(tmp_path):
    path, _ = inputs(tmp_path)
    (tmp_path / 'learning.sqlite').write_bytes(b'corrupt synthetic database')
    assert prepare_feedback_context(tmp_path, path, update_from=2) is None
    issue = json.loads((path.parent / 'feedback-context-unavailable-v3.json').read_text())
    assert issue['status'] == 'UNAVAILABLE_NOT_ADOPTED'
    assert 'DatabaseError' in issue['error']
    assert not (path.parent / 'feedback-context-v3.json').exists()


def saved_context(card):
    return {'schema': 'prism.local_feedback_context/v1',
        'as_of': (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        'current_race_id': card['race_id'], 'racecard_source_sha256': card['source_sha256'],
        'source_database_sha256': 'a' * 64, 'reviews': [], 'validated_calibration_candidates': []}


def test_old_raw_is_preferred_and_compression_restores_exact_bytes_without_touching_originals(tmp_path):
    path, card = inputs(tmp_path)
    (tmp_path / 'learning.sqlite').write_bytes(b'no read needed')
    raw = path.parent / 'feedback-context-v3.json'
    data = (json.dumps(saved_context(card), ensure_ascii=False, indent=3) + '\n').encode()
    raw.write_bytes(data)
    forecast = path.parent / 'v2.json'
    forecast.write_bytes(b'original forecast never rewritten')
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (raw, forecast)}
    zipped = Path(str(raw) + '.gz')
    assert save_feedback_context_bytes(zipped, data) == raw
    assert gzip.decompress(zipped.read_bytes()) == data
    with patch('run_forecast_batch.read_feedback_context') as reader:
        assert prepare_feedback_context(tmp_path, path, update_from=2) == raw
        reader.assert_not_called()
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before} == before
    zipped.write_bytes(gzip.compress(data + b' '))
    with pytest.raises(ValueError, match='bytes disagree'):
        prepare_feedback_context(tmp_path, path, update_from=2)


@pytest.mark.parametrize('mutate', [
    lambda c: c.update(current_race_id='OTHER'),
    lambda c: c.update(racecard_source_sha256='e' * 64),
    lambda c: c.update(source_database_sha256='invalid'),
    lambda c: c.update(as_of=(datetime.now(timezone.utc) + timedelta(days=3)).isoformat()),
    lambda c: c.update(schema='untrusted'),
])
def test_each_saved_context_source_identity_and_time_cutoff_is_checked(tmp_path, mutate):
    path, card = inputs(tmp_path)
    (tmp_path / 'learning.sqlite').write_bytes(b'no read needed')
    value = saved_context(card)
    mutate(value)
    raw = path.parent / 'feedback-context-v3.json'
    raw.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='identity or card source mismatch'):
        prepare_feedback_context(tmp_path, path, update_from=2)


def test_numbered_context_has_separate_source_namespace_and_preserves_declarations(tmp_path):
    path, card = inputs(tmp_path)
    declarations = {**card, 'source_sha256': 'd' * 64, 'entry_stage': 'DECLARATIONS'}
    declarations_path = path.parent / 'declarations-racecard.json'
    declarations_path.write_text(json.dumps(declarations))
    raw = path.parent / 'feedback-context-v2.json'
    original = (json.dumps(saved_context(declarations), indent=2) + '\n').encode()
    raw.write_bytes(original)
    (tmp_path / 'learning.sqlite').write_bytes(b'synthetic db fingerprint')
    def context(db, as_of, current_race_id):
        return {'schema': 'prism.local_feedback_context/v1', 'as_of': as_of,
            'current_race_id': current_race_id, 'reviews': [], 'validated_calibration_candidates': []}
    with patch('run_forecast_batch.read_feedback_context', side_effect=context) as reader:
        frozen = prepare_feedback_context(tmp_path, path)
        assert frozen.name == f'feedback-context-numbered-v2-{card["source_sha256"]}.json.gz'
        assert prepare_feedback_context(tmp_path, path) == frozen
        assert reader.call_count == 1
    assert json.loads(feedback_bytes(frozen))['racecard_source_sha256'] == card['source_sha256']
    assert raw.read_bytes() == original
    declarations_path.write_text(json.dumps({**declarations, 'entry_stage': 'DRAW_CONFIRMED'}))
    with pytest.raises(ValueError, match='declaration source identity mismatch'):
        prepare_feedback_context(tmp_path, path)


def test_invalid_storage_and_bounded_expansion_fail_closed(tmp_path):
    raw, zipped = tmp_path / 'test.json', tmp_path / 'test.json.gz'
    raw.write_bytes(gzip.compress(b'{}'))
    with pytest.raises(ValueError, match='extension/magic'):
        feedback_bytes(raw)
    zipped.write_bytes(b'{}')
    with pytest.raises(ValueError, match='extension/magic'):
        feedback_bytes(zipped)
    zipped.write_bytes(gzip.compress(b'{}')[:-3])
    with pytest.raises(ValueError, match='invalid gzip'):
        feedback_bytes(zipped)
    zipped.write_bytes(gzip.compress(b' ' * 2048 + b'{}'))
    with pytest.raises(ValueError, match='expanded.*byte limit'):
        feedback_bytes(zipped, max_bytes=1024)
    raw.write_bytes(b'{"bad":"\xff"}')
    with pytest.raises(UnicodeDecodeError):
        feedback_bytes(raw)
