"""Synthetic archive recovery tests; no model APIs, live forecasts or DB writes."""
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_forecast_batch import feedback_bytes, save_shared_feedback_context_bytes
from run_race_day import export_history, restore_history
from prism_records.checkpoint import create_checkpoint, restore_checkpoint

PRISM = Path(__file__).resolve().parents[2]
RACE = '20300101-JRA-TOKYO-11'


def encoded(value):
    return (json.dumps(value, ensure_ascii=False) + '\n').encode()


def shared_history(tmp_path, race=RACE):
    history = tmp_path / 'history'
    folder = history / race
    folder.mkdir(parents=True, exist_ok=True)
    value = {'schema': 'prism.local_feedback_context/v1', 'as_of': '2026-01-01T00:00:00+00:00',
        'current_race_id': race, 'reviews': [], 'validated_calibration_candidates': [],
        'source_database_sha256': 'a' * 64, 'racecard_source_sha256': 'b' * 64,
        'storage_probe': {'text': '日本語 "quoted" \\ line\n', 'numbers': [1.0, -0.0, 1e-8]},
        'usage': 'AUDIT_CONTEXT_NOT_SCORE_ADOPTION'}
    data = encoded(value)
    context = save_shared_feedback_context_bytes(folder / 'feedback-context-v2.json.gz', data, minimum_bytes=0)
    reference = json.loads(context.read_bytes())
    blob = history / '.feedback-context-pool' / reference['common']['file']
    return history, context, blob, data


def test_history_zip_carries_referenced_shared_blob_and_restores_exact_context(tmp_path):
    history, context, blob, data = shared_history(tmp_path)
    archive = tmp_path / 'history.zip'
    export_history(history, archive, {'synthetic': True})
    with ZipFile(archive) as package:
        assert str(blob.relative_to(history)) in package.namelist()
    restored = tmp_path / 'restored'
    restored.mkdir()
    restore_history(restored, archive)
    assert feedback_bytes(restored / context.relative_to(history)) == data


def test_checkpoint_includes_only_pool_blobs_referenced_by_retained_envelopes(tmp_path):
    history, context, blob, data = shared_history(tmp_path)
    orphan = blob.parent / ('f' * 64 + '.json.gz')
    orphan.write_bytes(gzip.compress(b'{}\n'))
    archive = tmp_path / 'checkpoint.zip'
    receipt = create_checkpoint({'history': history}, archive)
    with ZipFile(archive) as package:
        names = package.namelist()
        assert 'roots/history/' + str(blob.relative_to(history)) in names
        assert 'roots/history/' + str(orphan.relative_to(history)) not in names
    destination = tmp_path / 'restored'
    restore_checkpoint(archive, destination, expected_sha256=receipt['sha256'])
    assert feedback_bytes(destination / 'history' / context.relative_to(history)) == data


def create(kind, history, archive):
    if kind == 'history':
        export_history(history, archive, {'synthetic': True})
    else:
        create_checkpoint({'history': history}, archive)


def restore(kind, archive, destination):
    destination.mkdir(exist_ok=True)
    if kind == 'history':
        restore_history(destination, archive)
        return destination
    restore_checkpoint(archive, destination, expected_sha256=sha256(archive.read_bytes()).hexdigest())
    return destination / 'history'


def mutate_archive(source, destination, mutate):
    """Change retained payload and rehash manifest, exercising semantic checks."""
    with ZipFile(source) as package:
        payloads = {info.filename: package.read(info) for info in package.infolist()}
    mutate(payloads)
    if 'manifest.json' in payloads:
        manifest = json.loads(payloads['manifest.json'])
        rows = []
        for name, data in payloads.items():
            if name != 'manifest.json':
                rows.append({'path': name, 'bytes': len(data), 'sha256': sha256(data).hexdigest(),
                             'copy_kind': 'EXACT_SOURCE_BYTES'})
        manifest.update(files=rows, file_count=len(rows), uncompressed_bytes=sum(row['bytes'] for row in rows))
        payloads['manifest.json'] = encoded(manifest)
    with ZipFile(destination, 'w', compression=ZIP_DEFLATED) as package:
        for name, data in payloads.items():
            package.writestr(name, data)


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
@pytest.mark.parametrize('damage', ['missing', 'corrupt', 'traversal', 'symlink'])
def test_export_rejects_unrecoverable_shared_context_source(tmp_path, kind, damage):
    history, context, blob, _ = shared_history(tmp_path)
    if damage == 'missing':
        blob.unlink()
    elif damage == 'corrupt':
        blob.write_bytes(gzip.compress(b'{}\n'))
    elif damage == 'traversal':
        reference = json.loads(context.read_bytes())
        reference['common']['file'] = '../outside.json.gz'
        context.write_bytes(encoded(reference))
    else:
        original = blob.with_name(blob.name + '.original')
        blob.rename(original)
        blob.symlink_to(original)
    with pytest.raises(ValueError):
        create(kind, history, tmp_path / 'invalid.zip')


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
@pytest.mark.parametrize('damage', ['missing', 'corrupt', 'traversal', 'expanded_limit', 'conflicting_sibling'])
def test_restore_rejects_semantically_invalid_shared_archive(tmp_path, kind, damage):
    history, context, blob, data = shared_history(tmp_path)
    archive, altered = tmp_path / 'valid.zip', tmp_path / 'altered.zip'
    create(kind, history, archive)
    prefix = '' if kind == 'history' else 'roots/history/'
    context_name, blob_name = prefix + str(context.relative_to(history)), prefix + str(blob.relative_to(history))

    def mutate(payloads):
        if damage == 'missing':
            del payloads[blob_name]
        elif damage == 'corrupt':
            payloads[blob_name] = gzip.compress(b'{}\n')
        elif damage == 'conflicting_sibling':
            payloads[context_name + '.gz'] = gzip.compress(data + b' ')
        else:
            reference = json.loads(payloads[context_name])
            if damage == 'traversal':
                reference['common']['file'] = '../outside.json.gz'
            else:
                reference['expanded_bytes'] = 64 * 1024 * 1024 + 1
            payloads[context_name] = encoded(reference)

    mutate_archive(archive, altered, mutate)
    with pytest.raises(ValueError):
        restore(kind, altered, tmp_path / 'fresh')
    assert not (tmp_path / 'outside.json.gz').exists()


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_restore_refuses_conflicting_pool_original_without_replacing_it(tmp_path, kind):
    history, context, blob, _ = shared_history(tmp_path)
    archive = tmp_path / 'history.zip'
    create(kind, history, archive)
    destination = tmp_path / 'restored'
    target_history = destination if kind == 'history' else destination / 'history'
    retained = target_history / blob.relative_to(history)
    retained.parent.mkdir(parents=True)
    original = b'conflicting immutable original'
    retained.write_bytes(original)
    with pytest.raises(ValueError):
        restore(kind, archive, destination)
    assert retained.read_bytes() == original


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
@pytest.mark.parametrize('suffix', ['.json', '.json.gz'])
def test_legacy_large_raw_and_gzip_context_archives_round_trip(tmp_path, kind, suffix):
    history = tmp_path / 'history'
    folder = history / RACE
    folder.mkdir(parents=True)
    data = encoded({'schema': 'prism.local_feedback_context/v1', 'as_of': '2026-01-01T00:00:00+00:00',
        'current_race_id': RACE, 'reviews': [], 'validated_calibration_candidates': [],
        'source_database_sha256': 'a' * 64, 'racecard_source_sha256': 'b' * 64,
        'padding': 'x' * 12_000_100})
    path = folder / ('feedback-context-v2' + suffix)
    original = gzip.compress(data, mtime=0) if suffix.endswith('.gz') else data
    path.write_bytes(original)
    archive = tmp_path / 'legacy.zip'
    create(kind, history, archive)
    restored = restore(kind, archive, tmp_path / 'fresh')
    recovered = restored / path.relative_to(history)
    assert recovered.read_bytes() == original
    assert feedback_bytes(recovered) == data


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_archive_pool_namespace_cannot_contain_path_escape_or_nonhash_blob(tmp_path, kind):
    history, _, _, _ = shared_history(tmp_path)
    archive = tmp_path / 'valid.zip'
    create(kind, history, archive)
    prefix = '' if kind == 'history' else 'roots/history/'
    for index, name in enumerate(['.feedback-context-pool', '.feedback-context-pool/not-a-hash.json.gz',
                                  '.feedback-context-pool/../outside.json.gz']):
        altered = tmp_path / f'invalid-{index}.zip'
        mutate_archive(archive, altered, lambda payloads: payloads.update({prefix + name: gzip.compress(b'{}')}))
        with pytest.raises(ValueError):
            restore(kind, altered, tmp_path / f'fresh-{index}')
    assert not (tmp_path / 'outside.json.gz').exists()


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_zip_symlink_pool_member_is_rejected(tmp_path, kind):
    history, _, blob, _ = shared_history(tmp_path)
    archive, altered = tmp_path / 'valid.zip', tmp_path / 'symlink.zip'
    create(kind, history, archive)
    prefix = '' if kind == 'history' else 'roots/history/'
    name = prefix + str(blob.relative_to(history))
    with ZipFile(archive) as package, ZipFile(altered, 'w', compression=ZIP_DEFLATED) as output:
        for item in package.infolist():
            if item.filename == name:
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = (stat.S_IFLNK | 0o777) << 16
                output.writestr(item, b'/private/external')
            else:
                output.writestr(item, package.read(item))
    with pytest.raises(ValueError):
        restore(kind, altered, tmp_path / 'fresh')


@pytest.mark.parametrize('kind', ['history', 'checkpoint'])
def test_zip_recovery_preserves_context_and_all_nineteen_saved_specialist_replays(tmp_path, kind):
    now = datetime.now(timezone.utc)
    day = (now + timedelta(days=3)).date().isoformat()
    race = day.replace('-', '') + '-JRA-TOKYO-11'
    history, context_path, blob, data = shared_history(tmp_path, race=race)
    card = {'schema': 'prism.official_racecard/v1', 'authority': 'JRA', 'race_id': race,
        'race_name': '合成ZIP復元検証', 'race_date': day, 'venue': '東京', 'race_no': 11,
        'entry_stage': 'DRAW_CONFIRMED', 'off_at': day + 'T15:40:00+09:00',
        'captured_at': (now - timedelta(minutes=2)).isoformat(),
        'official_url': 'https://www.jra.go.jp/JRADB/accessD.html?CNAME=synthetic-archive-replay',
        'source_verified': True, 'source_verification': 'JRA_RACECARD_IDENTITY_MATCH', 'source_sha256': 'b' * 64,
        'course': {'surface': 'TURF', 'distance_m': 2400, 'direction': 'LEFT'},
        'runners': [{'horse_no': n, 'frame_no': n, 'horse_id': str(2021000000 + n),
            'horse_name': f'合成馬{n}', 'jockey_name': f'合成騎手{n}', 'status': 'DECLARED',
            'official_rating': 120 - n * 10, 'win_odds': n * 3, 'history': []} for n in (1, 2)]}
    card_path = history / race / 'racecard.json'
    card_path.write_bytes(encoded(card))
    environment = {**os.environ, 'OPENAI_API_KEY': '', 'PRISM_OPENAI_MODEL': '', 'PYTHONDONTWRITEBYTECODE': '1'}
    generated = subprocess.run(['node', str(PRISM / 'scripts/run_forecast_panel.mjs'),
        '--card', str(card_path), '--out', str(history), '--feedback-context', str(context_path), '--model', 'specialists'],
        text=True, capture_output=True, timeout=30, env=environment)
    assert generated.returncode == 0, generated.stderr
    summary = json.loads(generated.stdout)
    assert summary['api_records'] == 0
    assert summary['local_specialist_records'] == 19
    before = {str(path.relative_to(history)): path.read_bytes() for path in history.rglob('*') if path.is_file()}
    archive = tmp_path / 'portable.zip'
    create(kind, history, archive)
    shutil.rmtree(history)
    recovered = restore(kind, archive, tmp_path / 'fresh')
    assert all((recovered / name).read_bytes() == original for name, original in before.items())
    recovered_context = recovered / context_path.relative_to(history)
    assert feedback_bytes(recovered_context) == data
    script = r'''
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
const prism = process.argv[1], root = process.argv[2], race = process.argv[3], expected = process.argv[4];
const { readFeedbackContext, readFeedbackContextBytes } = await import(pathToFileURL(`${prism}/scripts/feedback_context_io.mjs`));
const { verifyForecastLedger } = await import(pathToFileURL(`${prism}/src/operations/forecast_history.mjs`));
const { verifyLocalSpecialistRecord } = await import(pathToFileURL(`${prism}/src/operations/local_program_provenance.mjs`));
const card = JSON.parse(await readFile(`${root}/${race}/racecard.json`, 'utf8'));
const path = `${root}/${race}/feedback-context-v2.json`;
const bytes = await readFeedbackContextBytes(path);
if (createHash('sha256').update(bytes).digest('hex') !== expected) throw new Error('context bytes changed');
const context = await readFeedbackContext(path, { card });
const final = JSON.parse(await readFile(`${root}/${race}/v2.json`, 'utf8'));
verifyForecastLedger(final);
if (final.metadata.learning_context.context_sha256 !== createHash('sha256').update(JSON.stringify(context)).digest('hex')) throw new Error('canonical context changed');
if (final.records.length !== 19 || final.records.some(record => !verifyLocalSpecialistRecord(record))) throw new Error('saved algorithm replay changed');
process.stdout.write(JSON.stringify({ exact_context_bytes: true, canonical_context: true, saved_specialist_replays: final.records.length }));
'''
    replay = subprocess.run(['node', '--input-type=module', '-e', script, str(PRISM), str(recovered), race,
        sha256(data).hexdigest()], text=True, capture_output=True, timeout=30, env=environment)
    assert replay.returncode == 0, replay.stderr
    assert json.loads(replay.stdout) == {'exact_context_bytes': True, 'canonical_context': True, 'saved_specialist_replays': 19}
