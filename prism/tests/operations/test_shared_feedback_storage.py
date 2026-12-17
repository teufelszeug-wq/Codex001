"""Shared storage freezes exact input bytes; fixtures are synthetic, not forecasts."""
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_forecast_batch import (MAX_FEEDBACK_BYTES, feedback_bytes,
    read_saved_feedback_context, save_shared_feedback_context_bytes,
    validate_feedback_identity)


def context(**changes):
    return {'schema': 'prism.local_feedback_context/v1',
        'as_of': '2026-01-01T00:00:00+00:00', 'current_race_id': 'RACE-1',
        'reviews': [{'race_id': 'PRIOR', 'text': '日本語 "quoted" \\ line\n',
                     'metrics': [1.0, -0.0, 1e-08, 12345678901234567890]}],
        'validated_calibration_candidates': [], 'source_database_sha256': 'a' * 64,
        'racecard_source_sha256': 'b' * 64, **changes}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False) + '\n').encode()


def shared(tmp_path, name='race', value=None):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    data = encoded(context() if value is None else value)
    path = save_shared_feedback_context_bytes(folder / 'feedback-context-v2.json.gz', data, minimum_bytes=0)
    reference = json.loads(path.read_bytes())
    return path, data, reference, tmp_path / '.feedback-context-pool' / reference['common']['file']


def test_exact_bytes_and_native_bindings_share_common_pool_across_editions(tmp_path):
    first, data, reference, blob = shared(tmp_path)
    second_data = context(as_of='2026-01-01T00:00:01+00:00', current_race_id='RACE-2',
                          racecard_source_sha256='c' * 64, source_database_sha256='d' * 64)
    second, other_data, other, other_blob = shared(tmp_path, 'other', second_data)
    assert blob == other_blob
    assert reference['bindings'] == {key: context()[key] for key in reference['bindings']}
    assert feedback_bytes(first) == data
    assert feedback_bytes(second) == other_data
    assert read_saved_feedback_context(second)[1] == second_data
    before = {p: p.read_bytes() for p in (first, second, blob)}
    assert save_shared_feedback_context_bytes(first.with_suffix('.json.gz'), data, minimum_bytes=0) == first
    assert {p: p.read_bytes() for p in before} == before
    with pytest.raises(ValueError, match='immutable.*disagree'):
        save_shared_feedback_context_bytes(first.with_suffix('.json.gz'), other_data, minimum_bytes=0)
    assert {p: p.read_bytes() for p in before} == before
    changed, _, _, changed_blob = shared(tmp_path, 'changed', context(reviews=[]))
    assert changed_blob != blob
    assert len(list(blob.parent.iterdir())) == 2


def test_saved_raw_or_gzip_original_is_reused_and_noncanonical_new_json_falls_back(tmp_path):
    for name, suffix in [('raw', '.json'), ('gzip', '.json.gz')]:
        folder = tmp_path / name
        folder.mkdir()
        data = (json.dumps(context(), ensure_ascii=False, indent=2) + '\n').encode()
        original = folder / ('feedback-context-v2' + suffix)
        original.write_bytes(gzip.compress(data) if suffix.endswith('.gz') else data)
        before = original.read_bytes()
        assert save_shared_feedback_context_bytes(folder / 'feedback-context-v2.json.gz', data, minimum_bytes=0) == original
        assert original.read_bytes() == before
        assert len(list(folder.iterdir())) == 1
    folder = tmp_path / 'new'
    folder.mkdir()
    saved = save_shared_feedback_context_bytes(folder / 'feedback-context-v2.json.gz', data, minimum_bytes=0)
    assert saved.suffix == '.gz'
    assert feedback_bytes(saved) == data
    assert not (tmp_path / '.feedback-context-pool').exists()


@pytest.mark.parametrize('mutate', [
    lambda x: x['common'].update(file='../other.json.gz'),
    lambda x: x['common'].update(sha256='f' * 64),
    lambda x: x['common'].update(bytes=x['common']['bytes'] + 1),
    lambda x: x.update(expanded_sha256='f' * 64),
    lambda x: x.update(expanded_bytes=x['expanded_bytes'] + 1),
    lambda x: x.update(expanded_bytes=MAX_FEEDBACK_BYTES + 1),
    lambda x: x['bindings'].update(source_database_sha256='invalid'),
    lambda x: x['bindings'].update(as_of='"injection", "extra": 1'),
    lambda x: x['key_order'].append('as_of'),
    lambda x: x.update(unexpected=True),
])
def test_tampered_reference_fails_closed(tmp_path, mutate):
    path, _, reference, _ = shared(tmp_path)
    mutate(reference)
    path.write_bytes(encoded(reference))
    with pytest.raises(ValueError):
        feedback_bytes(path)


def test_missing_corrupt_and_injected_common_data_fail_closed(tmp_path):
    path, _, reference, blob = shared(tmp_path)
    original = blob.read_bytes()
    blob.unlink()
    with pytest.raises(ValueError, match='unavailable'):
        feedback_bytes(path)
    blob.write_bytes(gzip.compress(b'{}\n'))
    with pytest.raises(ValueError, match='hash or size'):
        feedback_bytes(path)
    blob.write_bytes(original)
    common = json.loads(gzip.decompress(original))
    common['parts']['reviews'] = '[], "current_race_id": "INJECTED"'
    bad = encoded(common)
    digest = hashlib.sha256(bad).hexdigest()
    (blob.parent / (digest + '.json.gz')).write_bytes(gzip.compress(bad))
    reference['common'] = {'file': digest + '.json.gz', 'sha256': digest, 'bytes': len(bad)}
    path.write_bytes(encoded(reference))
    with pytest.raises(ValueError):
        feedback_bytes(path)


@pytest.mark.parametrize('which', ['envelope', 'blob', 'pool', 'ancestor', 'dangling_sibling'])
def test_symlinks_are_rejected_at_every_storage_level(tmp_path, which):
    path, data, _, blob = shared(tmp_path)
    if which in {'envelope', 'blob', 'pool'}:
        target = {'envelope': path, 'blob': blob, 'pool': blob.parent}[which]
        moved = target.with_name(target.name + '.original')
        target.rename(moved)
        target.symlink_to(moved, target_is_directory=which == 'pool')
    elif which == 'ancestor':
        link = tmp_path / 'linked'
        link.symlink_to(path.parent, target_is_directory=True)
        path = link / path.name
    else:
        Path(str(path) + '.gz').symlink_to(tmp_path / 'absent')
    with pytest.raises(ValueError, match='symlink'):
        read_saved_feedback_context(path)


def test_crosscard_identity_and_conflicting_siblings_fail_closed(tmp_path):
    path, data, _, _ = shared(tmp_path)
    card = {'race_id': 'RACE-1', 'source_sha256': 'b' * 64,
            'off_at': (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    value = read_saved_feedback_context(path)[1]
    validate_feedback_identity(value, card)
    for field, wrong in [('race_id', 'RACE-2'), ('source_sha256', 'c' * 64)]:
        with pytest.raises(ValueError, match='identity'):
            validate_feedback_identity(value, {**card, field: wrong})
    zipped = Path(str(path) + '.gz')
    zipped.write_bytes(gzip.compress(data))
    assert read_saved_feedback_context(zipped)[0] == path
    zipped.write_bytes(gzip.compress(data + b' '))
    with pytest.raises(ValueError, match='bytes disagree'):
        read_saved_feedback_context(path)


@pytest.mark.parametrize('limit', [0, -1, True, MAX_FEEDBACK_BYTES + 1])
def test_byte_limit_cannot_exceed_hard_cap(tmp_path, limit):
    path = tmp_path / 'small.json'
    path.write_bytes(b'{}')
    with pytest.raises(ValueError, match='byte limit'):
        feedback_bytes(path, max_bytes=limit)
