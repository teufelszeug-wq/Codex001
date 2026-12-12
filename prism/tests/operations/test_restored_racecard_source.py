"""Synthetic relocation checks: no official fetch, ledger write or new model ID."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_jra_racecard as jra
import fetch_nar_racecard as nar
from restored_source import RestoredSourceResolver
from test_official_forecast_cards import JRA_URL, NAR_URL


CAPTURED = datetime(2026, 11, 13, 1, 0, tzinfo=timezone.utc)


def bundle(tmp_path, authority='NAR'):
    """Copy exact synthetic capture files to a new root without editing paths."""
    original, restored = tmp_path / 'old-root', tmp_path / 'restored'
    original.mkdir(); restored.mkdir()
    raw = b'SYNTHETIC retained official-response fixture'
    if authority == 'NAR':
        module, url, race = nar, NAR_URL, '20261114-NAR-SAGA-04'
        source = nar._capture_forecast_source(original, url, url, raw, CAPTURED)
        card = {'authority': 'NAR', 'source_verified': True, **source}
    else:
        module, url, race = jra, JRA_URL, '20261115-JRA-KYOTO-11'
        card = jra._capture_forecast_source(original, race, url, url, raw,
                                            raw.decode(), CAPTURED)
    card.update(race_id=race, official_url=url, source_sha256=sha256(raw).hexdigest(),
                captured_at=CAPTURED.isoformat(), off_at='2026-11-14T17:00:00+09:00')
    entries = []
    for number, key in enumerate(('raw_source_path', 'raw_source_metadata_path')):
        old = Path(card[key]); data = old.read_bytes()
        path = restored / 'sources' / str(number) / old.name
        path.parent.mkdir(parents=True); path.write_bytes(data)
        entries.append({'original_path': str(old), 'archive_path': path.relative_to(restored).as_posix(),
                        'bytes': len(data), 'sha256': sha256(data).hexdigest()})
    manifest = {'schema': 'prism.forward_evidence_bundle/v2', 'entries': entries}
    return module, card, original, restored, manifest


def resolver(restored, manifest):
    path = restored / 'manifest.json'
    data = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
    path.write_bytes(data)
    return RestoredSourceResolver(path, restored, expected_manifest_sha256=sha256(data).hexdigest())


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
def test_restored_verifier_uses_exact_mapping_without_opening_originals(tmp_path, authority):
    module, card, original, restored, manifest = bundle(tmp_path, authority)
    before = json.dumps(card, sort_keys=True)
    retained = {p.name: p.read_bytes() for p in original.iterdir()}
    original.rename(tmp_path / 'kept-originals')
    with pytest.raises(ValueError, match='missing'):
        module.verify_racecard_source(card)
    selected = resolver(restored, manifest)
    opened = []
    old_open = Path.open
    def only_restored(path, *args, **kwargs):
        if path == original or original in path.parents:
            opened.append(str(path))
            raise AssertionError('historical absolute paths must not be opened')
        return old_open(path, *args, **kwargs)
    with patch.object(Path, 'open', only_restored):
        assert module.verify_racecard_source(card, source_resolver=selected)
    assert opened == [] and json.dumps(card, sort_keys=True) == before
    assert {p.name: p.read_bytes() for p in (tmp_path / 'kept-originals').iterdir()} == retained


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
def test_restored_tampering_does_not_fall_back_to_intact_originals(tmp_path, authority):
    module, card, _, restored, manifest = bundle(tmp_path, authority)
    selected = resolver(restored, manifest)
    raw = restored / manifest['entries'][0]['archive_path']
    data = raw.read_bytes(); raw.write_bytes(b'X' + data[1:])
    assert module.verify_racecard_source(card)
    with pytest.raises(ValueError, match='manifest SHA or size'):
        module.verify_racecard_source(card, source_resolver=selected)


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
@pytest.mark.parametrize('field,value', [('captured_at', '2026-11-13T02:00:00+00:00'),
                                        ('source_sha256', 'f' * 64),
                                        ('race_id', 'SYNTHETIC-WRONG-RACE')])
def test_restore_keeps_original_card_binding_checks(tmp_path, authority, field, value):
    module, card, _, restored, manifest = bundle(tmp_path, authority)
    selected = resolver(restored, manifest)
    changed = {**card, field: value}
    with pytest.raises(ValueError, match='metadata mismatch|source bytes'):
        module.verify_racecard_source(changed, source_resolver=selected)


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
def test_pinned_metadata_with_a_different_official_url_is_rejected(tmp_path, authority):
    module, card, _, restored, manifest = bundle(tmp_path, authority)
    row = manifest['entries'][1]; path = restored / row['archive_path']
    metadata = json.loads(path.read_text())
    metadata['official_url'] = 'https://example.invalid/SYNTHETIC'
    data = json.dumps(metadata).encode(); path.write_bytes(data)
    row.update(bytes=len(data), sha256=sha256(data).hexdigest())
    selected = resolver(restored, manifest)
    with pytest.raises(ValueError):
        module.verify_racecard_source(card, source_resolver=selected)


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
def test_restore_does_not_rebind_metadata_body_path(tmp_path, authority):
    module, card, _, restored, manifest = bundle(tmp_path, authority)
    row = manifest['entries'][1]; path = restored / row['archive_path']
    metadata = json.loads(path.read_text())
    metadata['body_path' if authority == 'NAR' else 'raw_path'] = str(restored / manifest['entries'][0]['archive_path'])
    data = json.dumps(metadata).encode(); path.write_bytes(data)
    row.update(bytes=len(data), sha256=sha256(data).hexdigest())
    changed = deepcopy(card)
    if authority == 'NAR':
        changed['source_evidence'] = metadata
    with pytest.raises(ValueError, match='metadata mismatch'):
        module.verify_racecard_source(changed, source_resolver=resolver(restored, manifest))


@pytest.mark.parametrize('authority', ['NAR', 'JRA'])
def test_missing_mapping_never_guesses_from_basename_or_existing_original(tmp_path, authority):
    module, card, _, restored, manifest = bundle(tmp_path, authority)
    manifest['entries'].pop(0)
    with pytest.raises(ValueError, match='absent from pinned restore manifest'):
        module.verify_racecard_source(card, source_resolver=resolver(restored, manifest))


@pytest.mark.parametrize('mutation', ['duplicate_original', 'duplicate_archive', 'traversal',
                                    'absolute_destination', 'normalized_alias', 'backslash',
                                    'bool_size', 'negative_size', 'bad_SHA', 'unknown_schema'])
def test_invalid_restore_manifests_fail_closed(tmp_path, mutation):
    _, _, _, restored, manifest = bundle(tmp_path)
    row = manifest['entries'][0]
    if mutation == 'duplicate_original':
        manifest['entries'][1]['original_path'] = row['original_path']
    elif mutation == 'duplicate_archive':
        manifest['entries'][1]['archive_path'] = row['archive_path']
    elif mutation == 'traversal': row['archive_path'] = '../escape'
    elif mutation == 'absolute_destination': row['archive_path'] = '/escape'
    elif mutation == 'normalized_alias': row['archive_path'] = 'sources/./escape'
    elif mutation == 'backslash': row['archive_path'] = 'sources\\escape'
    elif mutation == 'bool_size': row['bytes'] = True
    elif mutation == 'negative_size': row['bytes'] = -1
    elif mutation == 'bad_SHA': row['sha256'] = 'not-a-digest'
    elif mutation == 'unknown_schema': manifest['schema'] = 'SYNTHETIC-UNTRUSTED'
    with pytest.raises(ValueError):
        resolver(restored, manifest)


def test_manifest_requires_the_previously_trusted_digest(tmp_path):
    _, _, _, restored, manifest = bundle(tmp_path)
    resolver(restored, manifest)
    with pytest.raises(ValueError, match='manifest SHA mismatch'):
        RestoredSourceResolver(restored / 'manifest.json', restored,
                               expected_manifest_sha256='0' * 64)


@pytest.mark.parametrize('value', [[], None, {'schema': 'prism.forward_evidence_bundle/v2', 'entries': []}])
def test_pinned_non_object_or_empty_manifest_is_not_a_source_mapping(tmp_path, value):
    restored = tmp_path / 'restored'; restored.mkdir()
    with pytest.raises(ValueError, match='schema or entries'):
        resolver(restored, value)


@pytest.mark.parametrize('kind', ['root', 'file', 'parent'])
def test_restore_rejects_symlink_routes(tmp_path, kind):
    module, card, _, restored, manifest = bundle(tmp_path)
    selected = resolver(restored, manifest)
    raw = restored / manifest['entries'][0]['archive_path']
    if kind == 'root':
        alias = tmp_path / 'alias'; alias.symlink_to(restored, target_is_directory=True)
        with pytest.raises(ValueError, match='non-symlink directory'):
            RestoredSourceResolver(restored / 'manifest.json', alias,
                                   expected_manifest_sha256=selected.manifest_sha256)
        return
    target = raw if kind == 'file' else raw.parent
    moved = tmp_path / 'kept-source'; target.rename(moved)
    target.symlink_to(moved, target_is_directory=kind == 'parent')
    with pytest.raises(ValueError, match='symlinks'):
        module.verify_racecard_source(card, source_resolver=selected)


def test_manifest_size_limit_is_checked_before_opening_the_mapped_file(tmp_path):
    _, card, _, restored, manifest = bundle(tmp_path)
    row = manifest['entries'][0]; row['bytes'] = 3_000_001
    selected = resolver(restored, manifest)
    with patch.object(Path, 'open', side_effect=AssertionError('source must not be opened')):
        with pytest.raises(ValueError, match='byte limit'):
            selected.read(card['raw_source_path'], max_bytes=3_000_000)
