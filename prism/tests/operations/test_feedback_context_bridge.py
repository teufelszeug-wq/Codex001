"""Synthetic freeze/resume checks; these do not count as live learning."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_forecast_batch import prepare_feedback_context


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
    value = json.loads(original)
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
