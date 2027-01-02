"""Preserve official race forecasts, race-day changes and post-race results."""
import argparse
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_learning.local_feedback import ingest_feedback, FeedbackStorageAdmissionError
from prism_records.feedback_context import (MAX_FEEDBACK_BYTES, _feedback_path,
    feedback_context_file, feedback_pool_file, feedback_pool_dependencies)
from prism_records.checkpoint import (DEFAULT_RESTORE_RESERVE_BYTES,
    RestoreStorageAdmissionError, require_restore_storage, restore_enospc)

from discover_official_races import discover_jra, discover_nar, nar_result_url
from fetch_official_result import (MAX_SOURCE_BYTES as MAX_RESULT_SOURCE_BYTES,
    OfficialResultPending, fetch as fetch_result, verify_pending_source, verify_saved_source)
from jra_forecast_card import JST
from run_forecast_batch import (read_json, run as forecast_batch, run_panel, save_bytes_once,
    save_input, target, validate_panel_output, is_banei_race_id, banei_dispatch_record)
from resolve_official_horse_names import carry_forward_names, resolve_result_names
from fetch_jra_track_observations import fetch_observations as fetch_track_observations
from fetch_jra_racecard import verify_racecard_source
from storage_policy import StorageAdmissionError, assess_settlement_storage, load_storage_policy
from operations_runtime import config_path as operations_config_path

OPERATIONS = Path(__file__).parent
RACE_ID = re.compile(r'\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}')
VERSIONS = re.compile(r'v([2-9]|[1-9]\d+)\.json')
RECOVERABLE = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)
# Preserve editorial sidecars and prior audit evidence across archive cycles.
ROOT_SIDECARS = frozenset({'cycle-report.json', 'forecast-index.md'})
STATE_FILE = re.compile(
    r'(?:racecard(?:-v\d+)?|v\d+(?:-racecard)?|declarations-(?:racecard|v1|roundtable-v1)'
    r'|roundtable-v1|official-result|settlement|post-race-review)\.json'
)


def saved_races(history):
    return sorted(path for path in history.iterdir() if path.is_dir() and RACE_ID.fullmatch(path.name))


def specialist_checkpoint(name):
    return (len(name.parts) == 4 and RACE_ID.fullmatch(name.parts[0])
            and name.parts[1] == 'executions' and re.fullmatch(r'[a-f0-9]{64}', name.parts[2])
            and re.fullmatch(r'[a-zA-Z0-9_-]{1,120}\.json', name.name))


def official_source_checkpoint(name):
    return (len(name.parts) == 3 and RACE_ID.fullmatch(name.parts[0])
            and name.parts[1] == 'official-sources'
            and re.fullmatch(r'[a-f0-9]{64}(?:\.html|-[a-f0-9]{16}\.json)', name.name))


def _history_restore_plan(history, package):
    """Validate selected CRC/content dependencies and every existing conflict."""
    records = {}
    for info in package.infolist():
        name = PurePosixPath(info.filename)
        valid_pool = feedback_pool_file(info.filename)
        valid_race = (len(name.parts) == 2 and RACE_ID.fullmatch(name.parts[0]) and
                      (name.name.endswith(('.json', '.md', '.txt')) or
                       feedback_context_file(name) or
                       re.fullmatch(r'official-result-source-[a-f0-9]{64}\.html', name.name)))
        valid_root = (len(name.parts) == 1 and name.name in ROOT_SIDECARS)
        valid_audit = (len(name.parts) == 2 and name.parts[0] == 'audit' and name.name.endswith('.json'))
        if not (valid_race or valid_root or valid_audit or specialist_checkpoint(name)
                or official_source_checkpoint(name) or valid_pool) or '..' in name.parts:
            continue
        if name.is_absolute() or '\\' in info.filename or str(name) != info.filename:
            raise ValueError('unsafe history archive path')
        if valid_pool and (len(name.parts) != 2 or name.parts[0] != '.feedback-context-pool'):
            raise ValueError('invalid shared feedback pool namespace')
        if info.is_dir() or stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError('history archive must contain regular files')
        limit = MAX_FEEDBACK_BYTES if valid_pool or feedback_context_file(name) else 12_000_000
        if info.file_size > limit:
            raise ValueError(f'oversized history record: {name}')
        if info.filename in records:
            raise ValueError('duplicate history archive record')
        records[info.filename] = info

    def read_record(name, max_bytes):
        info = records[name]
        if info.file_size > max_bytes:
            raise ValueError('feedback context exceeds byte limit')
        return package.read(info)

    dependencies = feedback_pool_dependencies(records, read_record)
    if {name for name in records if feedback_pool_file(name)} != dependencies:
        raise ValueError('unreferenced shared feedback archive blob')
    plan = []
    for name, info in records.items():
        path = _feedback_path(history.joinpath(*PurePosixPath(name).parts))
        data = package.read(info)  # Validate every selected member's CRC before capacity.
        present = path.exists()
        if present and (not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data):
            raise ValueError(f'history archive disagrees with the saved record: {name}')
        plan.append((path, info, present))
    return plan


def admit_history_restore(history, archive, *, reserve_bytes=DEFAULT_RESTORE_RESERVE_BYTES):
    """Read-only admission before CLI lock/edition directories are created."""
    history = _feedback_path(history)
    with ZipFile(archive) as package:
        plan = _history_restore_plan(history, package)
        return require_restore_storage([(path, info.file_size) for path, info, present in plan if not present],
                                       reserve_bytes=reserve_bytes, stage='history_extract')


def restore_history(history, archive, *, reserve_bytes=DEFAULT_RESTORE_RESERVE_BYTES):
    history = _feedback_path(history)
    written = 0
    with ZipFile(archive) as package:
        plan = _history_restore_plan(history, package)
        admission = require_restore_storage([(path, info.file_size) for path, info, present in plan if not present],
                                           reserve_bytes=reserve_bytes, stage='history_extract')
        for path, info, _ in plan:
            path = _feedback_path(path)
            data = package.read(info)
            if path.exists():
                if not path.is_file() or path.read_bytes() != data:
                    raise ValueError(f'history archive disagrees with the saved record: {info.filename}')
                continue  # Existing identical files need no temporary duplicate.
            try:
                require_restore_storage([(path, info.file_size)], reserve_bytes=reserve_bytes,
                                        stage='history_extract')
                path.parent.mkdir(parents=True, exist_ok=True)
                # Extraction is exclusive and validated first. Keep an
                # unexpected partial target as UNVERIFIED on ENOSPC, rather
                # than deleting an unpublished temporary copy or backfilling.
                with path.open('xb') as output:
                    output.write(data)
            except RestoreStorageAdmissionError as error:
                error.decision['completed_new_files'] = written
                error.decision['partial_files_retained'] = bool(written)
                raise
            except OSError as error:
                restore_enospc(error, admission, completed_new_files=written, target=path)
            written += 1
    # Verify retained result evidence even when settlement/learning has not run.
    for directory in saved_races(history):
        for result in _saved_results(directory).values():
            _verify_result_source(directory, result, preserve_portable=False)
    restore_feedback_history(history, reserve_bytes=reserve_bytes)
    return {'schema': 'prism.history_archive_restore/v1', 'verified_files': len(plan),
            'new_files': written, 'storage_admission': admission,
            'original_forecast_timestamps_modified': False}


def _save_original(path, value):
    saved = save_input(path, value)
    if saved != value:
        raise ValueError(f'conflicting immutable artifact: {path.name}')
    return saved


def _card_for_forecast(directory, forecast):
    path = directory / f'racecard-v{forecast["version"]}.json'
    metadata = forecast.get('metadata', {})
    source = metadata.get('source_sha256')
    if source:
        candidates = [path, *sorted(directory.glob(f'racecard-v{forecast["version"]}-source-*.json')),
                      directory / 'racecard.json']
        matched = []
        for candidate in candidates:
            if not candidate.is_file():
                continue
            value = read_json(candidate)
            if (value.get('race_id') == forecast['race_id'] and value.get('source_sha256') == source
                    and (not metadata.get('captured_at') or value.get('captured_at') == metadata['captured_at'])):
                matched.append((candidate, value))
        if not matched:
            raise ValueError('saved forecast exact racecard source is missing')
        if any(value != matched[0][1] for _, value in matched[1:]):
            raise ValueError('saved forecast racecard source is ambiguous')
        return matched[0][0]
    return path if path.is_file() else directory / 'racecard.json'


def _result_key(result, race_id):
    key = result.get('source_sha256')
    if result.get('race_id') != race_id or not isinstance(key, str) or not re.fullmatch(r'[a-f0-9]{64}', key):
        raise ValueError('official result identity and source hash required')
    return key


def _normalization_version(value):
    version = value.get('normalization_version', 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError('unsupported official result normalization version')
    return version


def _normalization_key(source_sha256, version):
    return source_sha256 if version == 1 else f'{source_sha256}-n{version}'


def _result_artifact_key(result, race_id):
    # The raw capture remains identical. A newer parser produces a separate
    # derived normalization, never a correction to the preserved source bytes.
    return _normalization_key(_result_key(result, race_id), _normalization_version(result))


def _same_result_normalization(value, result):
    version = value.get('result_normalization_version', 1)
    return type(version) is int and version == _normalization_version(result)


def _verify_result_source(directory, result, *, preserve_portable=True):
    snapshot = result.get('source_snapshot')
    if snapshot is None:
        return  # Legacy parsed originals retain their existing evidence limits.
    key = _result_key(result, directory.name)
    if not isinstance(snapshot, dict) or snapshot.get('sha256') != key:
        raise ValueError('official result raw snapshot hash mismatch')
    original = Path(snapshot.get('raw_path', ''))
    portable = directory / f'official-result-source-{key}.html'
    source = original if original.is_file() else portable
    if not source.is_file():
        source = directory / 'official-sources' / f'{key}.html'
    if not source.is_file():
        raise ValueError('official result raw source missing')
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError('official result raw source bytes changed')
    if portable.exists():
        if not portable.is_file() or portable.read_bytes() != data:
            raise ValueError('portable official result raw source conflict')
    elif preserve_portable and save_bytes_once(portable, data) != data:
        raise ValueError('portable official result raw source conflict')
    metadata_original = Path(snapshot.get('metadata_path', ''))
    metadata_portable = directory / f'official-result-source-{_result_artifact_key(result, directory.name)}.json'
    metadata_source = metadata_original if metadata_original.is_file() else metadata_portable
    if not metadata_source.is_file():
        metadata_source = directory / 'official-sources' / metadata_original.name
    if not metadata_source.is_file():
        raise ValueError('official result capture metadata missing')
    metadata_bytes = metadata_source.read_bytes()
    if metadata_portable.exists():
        if not metadata_portable.is_file() or metadata_portable.read_bytes() != metadata_bytes:
            raise ValueError('portable official result metadata conflict')
    elif preserve_portable and save_bytes_once(metadata_portable, metadata_bytes) != metadata_bytes:
        raise ValueError('portable official result metadata conflict')
    card_path = directory / 'racecard.json'
    card = read_json(card_path) if result.get('name_corrections') and card_path.is_file() else None
    verify_saved_source(result, directory, card=card)


def _result_semantics(result):
    # Re-fetching identical official bytes can only add a later observation time.
    # Retain the first complete normalized original; never backdate the new fetch.
    transient = {'published_at', 'published_at_basis', 'actual_publication_time',
                 'observed_at', 'first_observed_at', 'captured_at', 'source_snapshot'}
    semantics = {key: value for key, value in result.items() if key not in transient}
    semantics['normalization_version'] = _normalization_version(result)
    return semantics


def _saved_results(directory):
    paths = [directory / 'official-result.json', *sorted(directory.glob('official-result-*.json'))]
    values, priorities = {}, {}
    for path in paths:
        if not path.is_file() or path.name == 'official-result-raw.json' or path.name.startswith('official-result-raw-'):
            continue
        value = read_json(path)
        if value.get('schema') != 'prism.official_result/v1':
            continue
        source_key = _result_key(value, directory.name)
        key = _result_artifact_key(value, directory.name)
        if path.name not in {'official-result.json', f'official-result-{source_key}.json', f'official-result-{key}.json'}:
            continue
        if key in values and _result_semantics(values[key]) != _result_semantics(value):
            raise ValueError('same saved result source has conflicting originals')
        # A retained canonical original may have a different observation time
        # from its hash-named capture. Prefer the hash-named original which
        # settle_one will bind, while preserving both files byte for byte.
        priority = 2 if path.name == f'official-result-{key}.json' else 1 if path.name == f'official-result-{source_key}.json' else 0
        if key not in values or priority > priorities[key]:
            values[key], priorities[key] = value, priority
    return values


def _result_observed_at(value):
    return datetime.fromisoformat(value.get('observed_at') or value.get('first_observed_at') or value['published_at'])


def _select_saved_result(saved):
    # Across raw sources use the latest observed result (official corrections).
    # For that source prefer the newest supported normalization even if a later
    # retry preserved an older parser's observation timestamp.
    latest_source = max(saved.values(), key=_result_observed_at)['source_sha256']
    candidates = [value for value in saved.values() if value['source_sha256'] == latest_source]
    return max(candidates, key=lambda value: (_normalization_version(value), _result_observed_at(value)))


def _missing_result_finishers(directory, forecast, result):
    """Recognize a valid partial table without accepting an identity mismatch."""
    card_path = _card_for_forecast(directory, forecast)
    card = read_json(card_path) if card_path.is_file() else None
    runners = card['runners'] if card else forecast.get('metadata', {}).get('entry_status') or forecast['runners']
    expected = {row['horse_no']: row['horse_name'] for row in runners}
    actual = {row['horse_no']: row['horse_name'] for row in result['finishers']}
    if (not actual or len(actual) != len(result['finishers']) or
            any(expected.get(number) != name for number, name in actual.items())):
        return None  # Keep unknown or changed identities on the ordinary error path.
    return sorted(expected.keys() - actual.keys())


def _load_result(directory, forecast, result_url, *, refresh_result=False):
    saved = _saved_results(directory)
    partial_saved = bool(saved and _missing_result_finishers(directory, forecast, _select_saved_result(saved)))
    if saved and not refresh_result and not partial_saved:
        result = _select_saved_result(saved)
    else:
        if '-NAR-' in directory.name:
            for source in forecast['source_refs']:
                try:
                    identity, _ = target(source)
                    if identity == directory.name:
                        result_url = nar_result_url(source)
                        break
                except ValueError:
                    continue
        if not result_url:
            return None
        result = fetch_result(result_url, raw_dir=directory / 'official-sources')
        key = _result_artifact_key(result, directory.name)
        # Validate this new observation, but only create portable references for
        # the retained result below. Identical HTML can have several different
        # observation records; a retry must not replace the first one.
        verify_saved_source(result, directory)
        card = directory / 'racecard.json'
        if card.is_file() and read_json(card).get('name_corrections'):
            raw_path = directory / f'official-result-raw-{key}.json'
            if not raw_path.exists():
                _save_original(raw_path, result)
            result = resolve_result_names(result, read_json(card))
        if key in saved:
            if _result_semantics(saved[key]) != _result_semantics(result):
                raise ValueError('same official source hash changed normalized result content')
            result = saved[key]
    key = _result_artifact_key(result, directory.name)
    _verify_result_source(directory, result)
    result_path = directory / f'official-result-{key}.json'
    _save_original(result_path, result)
    return result, result_path


def _bound_settlement(value, forecast, result):
    return (value.get('forecast_sha256') == forecast['content_sha256'] and
            value.get('official_result_source_sha256') == result['source_sha256'] and
            _same_result_normalization(value, result) and
            value.get('race_id') == forecast['race_id'])


def _feedback_paths(directory, receipt):
    def exact(name):
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError('unsafe feedback original reference')
        path = directory / name
        if not path.is_file():
            raise ValueError('feedback referenced original missing: ' + name)
        return path
    forecasts = [read_json(path) for path in sorted(directory.glob('v*.json')) if VERSIONS.fullmatch(path.name)]
    forecast = next((row for row in forecasts if row.get('content_sha256') == receipt['forecast_sha256']), None)
    if forecast is None:
        raise ValueError('feedback forecast original missing during restore')
    if receipt.get('result_file'):
        result = read_json(exact(receipt['result_file']))
    else:
        result = _saved_results(directory).get(_normalization_key(receipt['result_source_sha256'], receipt.get('result_normalization_version', 1)))
        if result is None:
            raise ValueError('feedback result original missing during restore')
    _result_key(result, directory.name)
    if result['source_sha256'] != receipt['result_source_sha256'] or not _same_result_normalization(receipt, result):
        raise ValueError('feedback result original binding mismatch')
    if receipt.get('settlement_file'):
        settlement = read_json(exact(receipt['settlement_file']))
    else:
        candidates = [directory / 'settlement.json', *sorted(directory.glob('settlement-v*.json'))]
        settlement = next((value for path in candidates if path.is_file()
                           and _bound_settlement(value := read_json(path), forecast, result)), None)
    if settlement is None or not _bound_settlement(settlement, forecast, result):
        raise ValueError('feedback settlement original missing or mismatched during restore')
    card_path = exact(receipt['card_file']) if receipt.get('card_file') else _card_for_forecast(directory, forecast)
    card = read_json(card_path) if card_path.is_file() else None
    metadata = forecast.get('metadata', {})
    if metadata.get('source_sha256') and (not card or card.get('race_id') != forecast['race_id']
            or card.get('source_sha256') != metadata['source_sha256']
            or metadata.get('captured_at') and card.get('captured_at') != metadata['captured_at']):
        raise ValueError('feedback racecard does not match the saved forecast source')
    _verify_result_source(directory, result, preserve_portable=False)
    return forecast, result, settlement, card


def restore_feedback_history(history, *, reserve_bytes=None):
    # Rebuild derived tables from every versioned/correction receipt plus legacy
    # receipts; do not copy a possibly older SQLite file over current learning.
    restored, seen = [], {}
    for directory in saved_races(history):
        paths = [directory / 'learning-feedback.json', *sorted(directory.glob('learning-feedback-v*.json'))]
        receipts = [read_json(path) for path in paths if path.is_file()]
        for receipt in sorted(receipts, key=lambda value: datetime.fromisoformat(value['recorded_at'])):
            identity = (receipt['forecast_sha256'], receipt['result_source_sha256'], receipt.get('result_normalization_version', 1), receipt['recorded_at'])
            if receipt['id'] in seen:
                if seen[receipt['id']] != identity:
                    raise ValueError('conflicting duplicate feedback receipt')
                continue
            forecast, result, settlement, card = _feedback_paths(directory, receipt)
            value = ingest_feedback(history / 'learning.sqlite', forecast, result, settlement,
                                    recorded_at=receipt['recorded_at'], card=card,
                                    reserve_bytes=(load_storage_policy()['reserve_bytes']
                                                   if reserve_bytes is None else reserve_bytes))
            if value['id'] != receipt['id']:
                raise ValueError('restored feedback identity mismatch')
            seen[receipt['id']] = identity
            restored.append(value)
    return restored


def export_history(history, archive, report):
    history = _feedback_path(history)
    selected = []
    for directory in saved_races(history):
        for path in sorted(directory.iterdir()):
            if feedback_context_file(path):
                _feedback_path(path)
            if path.is_file() and (path.suffix in {'.json', '.md', '.txt'} or feedback_context_file(path)
                                  or re.fullmatch(r'official-result-source-[a-f0-9]{64}\.html', path.name)):
                selected.append(path)
        selected.extend(path for path in sorted((directory / 'executions').glob('*/*.json'))
                        if path.is_file() and specialist_checkpoint(PurePosixPath(path.relative_to(history).as_posix())))
        selected.extend(path for path in sorted((directory / 'official-sources').glob('*'))
                        if path.is_file() and official_source_checkpoint(PurePosixPath(path.relative_to(history).as_posix())))
    audit = history / 'audit'
    if audit.is_dir():
        selected.extend(path for path in sorted(audit.glob('*.json')) if path.is_file())
    selected.extend(history / filename for filename in sorted(ROOT_SIDECARS - {'cycle-report.json'})
                    if (history / filename).is_file())
    pool = _feedback_path(history / '.feedback-context-pool')
    if pool.exists() and not pool.is_dir():
        raise ValueError('invalid shared feedback pool namespace')
    pool_files = list(pool.iterdir()) if pool.is_dir() else []
    paths = {path.relative_to(history).as_posix(): _feedback_path(path) for path in [*selected, *pool_files]}

    def read_record(name, max_bytes):
        with paths[name].open('rb') as stream:
            return stream.read(max_bytes + 1)

    dependencies = feedback_pool_dependencies(paths, read_record)
    selected.extend(paths[name] for name in sorted(dependencies))
    for path in selected:
        limit = MAX_FEEDBACK_BYTES if feedback_context_file(path) or path.parent.name == '.feedback-context-pool' else 12_000_000
        if path.stat().st_size > limit:
            raise ValueError(f'oversized history record: {path.name}')
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as package:
        for path in selected:
            package.write(path, path.relative_to(history))
        package.writestr('cycle-report.json', json.dumps(report, ensure_ascii=False, indent=2) + '\n')


def saved_editions(directory, *, versions=None, all_saved_versions=False):
    available = sorted(int(match[1]) for path in directory.glob('v*.json')
                       if (match := VERSIONS.fullmatch(path.name)))
    selected = sorted(set(versions)) if versions is not None else available if all_saved_versions else available[-1:]
    if versions is not None and any(type(value) is not int or value < 2 or value not in available for value in selected):
        raise ValueError('requested saved final forecast version is missing')
    forecasts = []
    for number in selected:
        forecast = read_json(directory / f'v{number}.json')
        if (forecast['version'] != number or forecast['race_id'] != directory.name or
                forecast['metadata']['phase'] not in {'FINAL', 'UPDATE'}):
            raise ValueError('saved final forecast identity mismatch')
        saved = datetime.fromisoformat(forecast['saved_at'])
        off = datetime.fromisoformat(forecast['off_at'])
        if saved.tzinfo is None or off.tzinfo is None or not saved < off or saved > datetime.now(JST):
            raise ValueError('saved forecast timestamp is outside the pre-race window')
        forecasts.append(forecast)
    return forecasts


def latest_edition(directory):
    forecasts = saved_editions(directory)
    return forecasts[0] if forecasts else None


def official_jra_seeds(history, days, filename, url_field):
    selected = {day.strftime('%Y%m%d') for day in days}
    seeds = {}
    for directory in saved_races(history):
        path = directory / filename
        meeting = directory.name.rsplit('-', 1)[0]
        if '-JRA-' in meeting and directory.name[:8] in selected and path.is_file():
            if meeting not in seeds or directory.name.endswith('-11'):
                seeds[meeting] = read_json(path)[url_field]
    return list(seeds.values())


def active_history(history, days, today, lookback):
    floor = (today - timedelta(days=lookback)).strftime('%Y%m%d')
    requested = {day.strftime('%Y%m%d') for day in days}
    ceiling = today.strftime('%Y%m%d')
    return [path for path in saved_races(history)
            if path.name[:8] in requested or floor <= path.name[:8] <= ceiling]


def race_day_changes(before, card):
    # A horse identity change is not an ordinary odds/track-condition update.
    # Stop before issuing a new forecast and require an official identity review.
    previous_names = {row['horse_no']: row['horse_name'] for row in before['runners']}
    current_names = {row['horse_no']: row['horse_name'] for row in card['runners'] if row['status'] not in {'SCRATCHED', 'EXCLUDED'}}
    for number in previous_names.keys() & current_names.keys():
        if previous_names[number] != current_names[number]:
            raise ValueError(f'official runner identity mismatch at horse {number}: {previous_names[number]} != {current_names[number]}')
    previous_active = {row['horse_no']: row.get('jockey_name') for row in before['runners']}
    active = [row for row in card['runners'] if row['status'] not in {'SCRATCHED', 'EXCLUDED'}]
    old_metadata = before['metadata']
    return (
        previous_active != {row['horse_no']: row.get('jockey_name') for row in active}
        or datetime.fromisoformat(before['off_at']) != datetime.fromisoformat(card['off_at'])
        or (card.get('track_condition') is not None and old_metadata.get('track_condition') != card['track_condition'])
        or any(
            row.get(field) is not None and row[field] != old_metadata.get(map_name, {}).get(str(row['horse_no']))
            for row in active for field, map_name in (('body_weight', 'body_weights'), ('win_odds', 'win_odds'))
        )
    )


def _track_values(track):
    """Compare measured facts, not retrieval timestamps or HTML formatting."""
    if not isinstance(track, dict):
        return None
    values = {}
    for kind in ('moisture', 'cushion'):
        row = track.get(kind)
        if isinstance(row, dict) and row.get('status') == 'AVAILABLE':
            values[kind] = {key: row[key] for key in ('measured_at', 'turf', 'dirt', 'turf_value', 'notes') if key in row}
    # Preserve a genuine new AVAILABLE/PARTIAL measurement; missing retrieval
    # is not a new observation and must not erase an old measured fact.
    return values or None


def refresh_one(history, directory, previous, url):
    if is_banei_race_id(directory.name):
        return banei_dispatch_record(directory.name, source=url)
    path = directory / f'racecard-v{previous["version"] + 1}.json'
    staged = read_json(path) if path.exists() else None
    # A card observed on the previous calendar day can occupy the next slot
    # without a forecast ever having run (the UPDATE day guard rejects it).
    # Preserve that observation; tomorrow's UPDATE needs a new live capture.
    reusable = staged is not None and datetime.fromisoformat(staged['captured_at']).astimezone(JST).date() == datetime.now(JST).date()
    if reusable:
        card = staged
    else:
        _, fetch = target(url, previous_runners=previous['metadata'].get('entry_status', ()),
                          raw_dir=directory / 'official-sources')
        card = deepcopy(fetch())
        if card.get('authority') == 'JRA':
            verify_racecard_source(card)
        old_card = {}
        original = _card_for_forecast(directory, previous)
        if original.is_file():
            old_card = read_json(original)
            card = carry_forward_names(card, old_card)
            if old_card.get('supplementary_facts'):
                card['supplementary_facts'] = old_card['supplementary_facts']
        active = {row['horse_no'] for row in card['runners'] if row['status'] not in {'SCRATCHED', 'EXCLUDED'}}
        observations = [row for row in previous['metadata'].get('unscored_video_observations', []) if row['horse_no'] in active]
        if observations:
            card['video_observations'] = observations
        material_change = race_day_changes(previous, card)
        track_changed = False
        if card.get('authority') == 'JRA':
            # Every live poll may publish a newer measurement. A stale sidecar
            # for an uncommitted future edition must not freeze this lookup.
            capture_key = datetime.now(JST).strftime('%Y%m%dT%H%M%S%f')
            track_path = directory / f'track-observations-v{previous["version"] + 1}-{capture_key}.json'
            try:
                track = fetch_track_observations(
                    race_id=card['race_id'], venue=card['venue'], race_date=card['race_date'],
                    out=track_path, timeout=8)
                measured = _track_values(track)
                track_changed = measured is not None and measured != _track_values(old_card.get('official_track_observations'))
                if measured is not None:
                    card['official_track_observations'] = track
                elif old_card.get('official_track_observations'):
                    card['official_track_observations'] = old_card['official_track_observations']
            except (OSError, ValueError) as error:
                failure = {
                    'race_id': directory.name, 'recorded_at': datetime.now(JST).isoformat(),
                    'error': f'{type(error).__name__}: {error}', 'status': 'UNAVAILABLE_NOT_SCORED',
                }
                save_input(directory / f'track-observations-unavailable-v{previous["version"] + 1}-{capture_key}.json', failure)
                save_input(directory / f'track-observations-unavailable-v{previous["version"] + 1}.json', failure)
                if old_card.get('official_track_observations'):
                    card['official_track_observations'] = old_card['official_track_observations']
        if not material_change and not track_changed:
            return {'race_id': directory.name, 'status': 'UNCHANGED', 'version': previous['version']}
        if staged is not None:
            capture_key = hashlib.sha256(card['captured_at'].encode()).hexdigest()[:16]
            path = directory / f'racecard-v{previous["version"] + 1}-source-{card["source_sha256"]}-{capture_key}.json'
        saved = save_input(path, card)
        if saved != card:
            raise ValueError('new refresh racecard conflicts with its immutable source capture')
    # Also reject an interrupted, already-saved refresh whose original raw
    # capture was never retained. Never repair that card by replacing its bytes.
    if card.get('authority') == 'JRA':
        verify_racecard_source(card)
    backend = previous['metadata']['model_backend']
    if backend not in {'local_rules', 'local_program'} and not backend.startswith('openai:'):
        raise ValueError('saved forecast backend is unknown; cannot silently select an external API')
    model = 'specialists' if backend == 'local_program' else 'local' if backend == 'local_rules' else 'openai'
    try:
        result = run_panel(history, path, model, previous['version'])
    except StorageAdmissionError as error:
        # The fresh capture/card remains evidence.  A deferred UPDATE does not
        # erase or replace the prior saved forecast and is not UNCHANGED.
        return {'race_id': directory.name, **error.decision, 'version': previous['version'],
                'pending_version': previous['version'] + 1, 'staged_card': str(path),
                'source_sha256': card['source_sha256'], 'captured_at': card['captured_at']}
    validate_panel_output(result, directory.name, card, 'UPDATE')
    return {'race_id': directory.name, 'status': 'UPDATED', 'version': result['version'],
            'saved_at': result['saved_at'], 'changes': result['changes']}


def require_settlement_checkpoint(directory, forecast):
    # Retain the shared JC recovery hold for this exact original; selecting
    # another version or calling settle_one directly must not bypass it.
    if directory.name != '20261129-JRA-TOKYO-12':
        return
    checkpoint = read_json(OPERATIONS.parent / 'reports' / 'jc-resume-checkpoint-20261129.json')
    if (checkpoint['race_id'] != directory.name
            or type(checkpoint['required_version']) is not int
            or forecast['version'] != checkpoint['required_version']
            or checkpoint['archive_verified'] is not True
            or checkpoint['settlement_authorized'] is not True
            or not re.fullmatch(r'[a-f0-9]{64}', checkpoint.get('forecast_sha256', ''))
            or forecast['content_sha256'] != checkpoint['forecast_sha256']):
        raise ValueError('JC settlement blocked: shared checkpoint has not authorized this exact original')


def settle_one(directory, previous, result_url, *, refresh_result=False):
    require_settlement_checkpoint(directory, previous)
    policy = load_storage_policy()
    admission = assess_settlement_storage(directory, reserve_bytes=policy['reserve_bytes'],
                                          max_source_bytes=MAX_RESULT_SOURCE_BYTES)
    admission.update(config_path=policy.get('config_path'),
                     policy_source=policy.get('policy_source', 'UNVERIFIED'))
    if not admission['admitted']:
        # Result capture, portable copies, normalization and pending records can
        # all write before DB ingestion. Keep those stages behind their own
        # estimate, without applying the forecast40M gate to all/settle.
        return {**admission, 'race_id': directory.name, 'version': previous['version'],
                'pipeline_status': 'SETTLEMENT_NOT_STARTED_DEFERRED_STORAGE',
                'official_fetch_started': False, 'result_processing_started': False,
                'settlement_created': False, 'review_created': False,
                'feedback_created': False, 'learning_available': False}
    try:
        loaded = _load_result(directory, previous, result_url, refresh_result=refresh_result)
    except OfficialResultPending as pending:
        if pending.race_id != directory.name:
            raise ValueError('pending result does not match saved forecast')
        verify_pending_source(pending)
        snapshot = pending.source_snapshot
        observation_key = hashlib.sha256(snapshot['captured_at'].encode()).hexdigest()[:16]
        path = directory / f'official-result-pending-v{previous["version"]}-{snapshot["sha256"]}-{observation_key}.json'
        _save_original(path, {
            'schema': 'prism.official_result_pending/v1', 'race_id': directory.name,
            'status': 'PENDING_OFFICIAL_RESULT', 'forecast_version': previous['version'],
            'forecast_sha256': previous['content_sha256'],
            'reason': 'OFFICIAL_RESULT_NOT_YET_PUBLISHED',
            'official_source': snapshot['official_url'], 'observed_at': snapshot['captured_at'],
            'actual_publication_time': None, 'source_sha256': snapshot['sha256'],
            'source_snapshot': snapshot, 'settlement_created': False, 'learning_feedback_created': False,
        })
        return {'race_id': directory.name, 'version': previous['version'],
                'status': 'PENDING_OFFICIAL_RESULT', 'pending_file': path.name,
                'observed_at': snapshot['captured_at'], 'source_sha256': snapshot['sha256']}
    if loaded is None:
        return {'race_id': directory.name, 'version': previous['version'], 'status': 'AWAITING_OFFICIAL_RESULT_URL'}
    official, result_path = loaded
    missing = _missing_result_finishers(directory, previous, official)
    if missing:
        _verify_result_source(directory, official)
        snapshot = official.get('source_snapshot')
        if not snapshot:
            raise ValueError('incomplete official result requires retained raw source')
        # A byte-identical retry retains the first normalized original. Bind
        # this pending observation to the newest matching capture metadata.
        stable = {key: value for key, value in snapshot.items() if key not in {'captured_at', 'metadata_path'}}
        candidates = [snapshot]
        for path in (directory / 'official-sources').glob(f'{official["source_sha256"]}-*.json'):
            value = read_json(path)
            if {key: item for key, item in value.items() if key != 'captured_at'} == stable:
                candidates.append({**value, 'metadata_path': str(path.resolve())})
        snapshot = max(candidates, key=lambda value: datetime.fromisoformat(value['captured_at']))
        observation_key = hashlib.sha256(snapshot['captured_at'].encode()).hexdigest()[:16]
        path = directory / f'official-result-pending-v{previous["version"]}-{official["source_sha256"]}-{observation_key}.json'
        _save_original(path, {
            'schema': 'prism.official_result_pending/v1', 'race_id': directory.name,
            'status': 'PENDING_OFFICIAL_RESULT', 'forecast_version': previous['version'],
            'forecast_sha256': previous['content_sha256'], 'reason': 'OFFICIAL_FINISHERS_INCOMPLETE',
            'missing_horse_nos': missing, 'official_source': snapshot['official_url'],
            'observed_at': snapshot['captured_at'], 'actual_publication_time': None,
            'source_sha256': official['source_sha256'], 'source_snapshot': snapshot,
            'partial_result_file': result_path.name, 'settlement_created': False, 'learning_feedback_created': False,
        })
        return {'race_id': directory.name, 'version': previous['version'], 'status': 'PENDING_OFFICIAL_RESULT',
                'pending_file': path.name, 'observed_at': snapshot['captured_at'],
                'source_sha256': official['source_sha256'], 'reason': 'OFFICIAL_FINISHERS_INCOMPLETE',
                'missing_horse_nos': missing}
    suffix = f"v{previous['version']}-{_result_artifact_key(official, directory.name)}"
    output = directory / f'settlement-{suffix}.json'
    legacy_output = directory / 'settlement.json'
    if not output.exists() and legacy_output.is_file():
        legacy = read_json(legacy_output)
        if _bound_settlement(legacy, previous, official):
            _save_original(output, legacy)
    if not output.exists():
        subprocess.run(['node', str(OPERATIONS / 'settle_forecast.mjs'), '--forecast',
                        str(directory / f'v{previous["version"]}.json'), '--result', str(result_path),
                        '--out', str(output)], capture_output=True, text=True, timeout=60, check=True)
    settlement = read_json(output)
    if not _bound_settlement(settlement, previous, official):
        raise ValueError('settlement does not match saved forecast and result')
    review_path = directory / f'post-race-review-{suffix}.json'
    if not review_path.exists():
        legacy_review = directory / 'post-race-review.json'
        review = read_json(legacy_review) if legacy_review.is_file() else None
        if (not review or not _same_result_normalization(review, official) or
                (review.get('forecast_sha256'), review.get('result_source_sha256')) != (previous['content_sha256'], official['source_sha256'])):
            review = review_race(previous, official, settlement)
        _save_original(review_path, review)
    else:
        review = read_json(review_path)
        if (not _same_result_normalization(review, official) or
                (review.get('forecast_sha256'), review.get('result_source_sha256')) != (previous['content_sha256'], official['source_sha256'])):
            raise ValueError('post-race review original binding mismatch')
    feedback_path = directory / f'learning-feedback-{suffix}.json'
    receipt = read_json(feedback_path) if feedback_path.is_file() else None
    legacy_feedback = directory / 'learning-feedback.json'
    if receipt is None and legacy_feedback.is_file():
        old = read_json(legacy_feedback)
        if (_same_result_normalization(old, official) and
                (old.get('forecast_sha256'), old.get('result_source_sha256')) == (previous['content_sha256'], official['source_sha256'])):
            receipt = old
    card_path = _card_for_forecast(directory, previous)
    try:
        feedback = ingest_feedback(history_db := directory.parent / 'learning.sqlite', previous, official, settlement,
                                   recorded_at=receipt['recorded_at'] if receipt else datetime.now(JST).isoformat(),
                                   card=read_json(card_path) if card_path.is_file() else None,
                                   reserve_bytes=policy['reserve_bytes'])
    except FeedbackStorageAdmissionError as error:
        return {**error.decision, 'race_id': directory.name, 'version': previous['version'],
                'stage': 'feedback_DB_ingestion',
                'pipeline_status': 'SETTLEMENT_REVIEW_SAVED_DB_DEFERRED_STORAGE',
                'result_file': result_path.name, 'settlement_file': output.name,
                'review_file': review_path.name, 'forecasters': len(settlement['summary']),
                'feedback_created': False, 'learning_available': False}
    if receipt and (receipt['id'] != feedback['id'] or not _same_result_normalization(receipt, official)):
        raise ValueError('saved learning feedback receipt mismatch')
    if not feedback_path.exists():
        _save_original(feedback_path, {**feedback, 'database': str(history_db),
            'result_normalization_version': _normalization_version(official),
            'forecast_file': f"v{previous['version']}.json", 'result_file': result_path.name,
            'settlement_file': output.name, 'card_file': card_path.name if card_path.is_file() else None})
    return {'race_id': directory.name, 'status': 'SETTLED', 'version': previous['version'],
            'result_source_sha256': official['source_sha256'],
            'result_normalization_version': _normalization_version(official), 'result_file': result_path.name, 'settlement_file': output.name,
            'review_file': review_path.name, 'feedback_file': feedback_path.name,
            'forecasters': len(settlement['summary']), 'feedback_id': feedback['id'],
            'learning_available': feedback['available_for_learning'], 'feedback_created': feedback['created']}


def settle_saved_versions(directory, forecasts, result_url, *, refresh_result=False):
    rows, errors = [], []
    for index, forecast in enumerate(forecasts):
        try:
            row = settle_one(directory, forecast, result_url,
                             refresh_result=refresh_result and index == 0)
            rows.append(row)
            if refresh_result and index == 0 and row.get('status') == 'DEFERRED_INSUFFICIENT_STORAGE':
                # A deferred first refresh cannot authorize later editions to
                # reuse an older official result if capacity changes mid-batch.
                row['dependent_versions_not_started'] = [value['version'] for value in forecasts[1:]]
                break
        except RECOVERABLE as error:
            errors.append({'race_id': directory.name, 'version': forecast['version'],
                           'error': getattr(error, 'stderr', '') or str(error)})
            if refresh_result and index == 0:
                break  # Do not silently settle later versions against an older result.
    return {'settlements': rows, 'errors': errors}


def review_race(forecast, result, settlement):
    finishers = {row['horse_no']: row for row in result['finishers']}
    winners = [row for row in finishers.values() if row['finish'] == 1]
    review = []
    for forecast_row, paid in zip(forecast['records'], settlement['summary'], strict=True):
        if forecast_row['forecaster_id'] != paid['forecaster_id']:
            raise ValueError('post-race reviewer does not match settlement')
        top = next((row for row in forecast_row['picks'] if row['mark'] == '◎'), None)
        result_top = finishers[top['horse_no']] if top else None
        marks = {row['horse_no']: row['mark'] for row in forecast_row['picks']}
        scores = {row['horse_no']: row.get('score') for row in forecast_row['diagnoses']}
        review.append({
            'forecaster_id': forecast_row['forecaster_id'], 'name': forecast_row['display_name'],
            'execution_id': forecast_row['execution_id'], 'top_pick_result': result_top,
            'winners': [{**winner, 'mark': marks.get(winner['horse_no']), 'score': scores.get(winner['horse_no'])}
                        for winner in winners],
            'skip_reason': forecast_row['skip_reason'], 'stake_yen': paid['stake_yen'],
            'payout_yen': paid['payout_yen'], 'profit_yen': paid['profit_yen'],
        })
    return {'schema': 'prism.post_race_review/v1', 'race_id': forecast['race_id'], 'forecast_version': forecast['version'],
            'forecast_sha256': forecast['content_sha256'], 'result_source_sha256': result['source_sha256'],
            'result_normalization_version': _normalization_version(result),
            'reviewed_at': datetime.now(JST).isoformat(), 'forecasters': review}


def prior_result_urls(history, due, seeds, *, refresh_results=False):
    missing = [(path, version) for path, version in due
               if '-JRA-' in path.name and (refresh_results or not _saved_results(path))]
    dates = {datetime.fromisoformat(version['off_at']).astimezone(JST).date() for _, version in missing}
    if not dates:
        return {}, []
    anchors = [*seeds, *official_jra_seeds(history, dates, 'official-result.json', 'official_source')]
    return discover_jra(dates, anchors, result=True)


def collect_jobs(jobs, errors):
    output = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for race, future in [(race, pool.submit(operation, *arguments)) for race, operation, arguments in jobs]:
            try:
                output.append(future.result())
            except RECOVERABLE as error:
                errors.append({'race_id': race, 'error': getattr(error, 'stderr', '') or str(error)})
    return output


def run(history, days, *, model, card_seeds, result_seeds, mode, lookback,
        versions=None, all_saved_versions=False, refresh_results=False):
    now = datetime.now(JST)
    today = now.date()
    errors, discovery_errors, updates, settlements = [], [], [], []
    activity = {'finalized': 0, 'declarations': 0, 'races': [], 'errors': []}
    urls = {}
    ordinary_urls = {}
    separate_model_targets = []
    existing = {}
    for directory in active_history(history, days, today, lookback):
        try:
            if version := latest_edition(directory):
                existing[directory.name] = (directory, version)
        except RECOVERABLE as error:
            errors.append({'race_id': directory.name, 'error': str(error)})
    if mode != 'settle':
        card_seeds = [*card_seeds, *official_jra_seeds(history, days, 'racecard.json', 'official_url')]
        with ThreadPoolExecutor(max_workers=2) as pool:
            jra = pool.submit(discover_jra, days, card_seeds)
            nar = pool.submit(discover_nar, [day for day in days if day <= today + timedelta(days=1)])
            for future in (jra, nar):
                discovered, problems = future.result()
                urls.update(discovered)
                discovery_errors.extend(problems)
        ordinary_urls = {race: url for race, url in urls.items() if not is_banei_race_id(race)}
        separate_model_targets = [banei_dispatch_record(race, source=url, model=model)
                                  for race, url in urls.items() if is_banei_race_id(race)]
        activity = forecast_batch(history, [url for race, url in ordinary_urls.items() if race not in existing], model=model)
        known_separate = {row['race_id'] for row in separate_model_targets}
        for row in activity.get('separate_model_targets', []):
            ordinary_urls.pop(row['race_id'], None)
            if row['race_id'] not in known_separate:
                separate_model_targets.append(row)
                known_separate.add(row['race_id'])
        # Only races that already had an official final before this cycle need a fresh input capture.
        updates = collect_jobs([
            (race, refresh_one, (history, path, version, urls[race]))
            for race, (path, version) in sorted(existing.items(), key=lambda row: datetime.fromisoformat(row[1][1]['off_at']))
            if race[:8] == today.strftime('%Y%m%d') and race in ordinary_urls and datetime.fromisoformat(version['off_at']) > now
        ], errors)
    if mode != 'forecast':
        due, grouped = [], {}
        for path, _ in existing.values():
            try:
                forecasts = [value for value in saved_editions(path, versions=versions,
                              all_saved_versions=all_saved_versions) if datetime.fromisoformat(value['off_at']) < now]
                eligible = []
                for forecast in forecasts:
                    try:
                        require_settlement_checkpoint(path, forecast)
                        eligible.append(forecast)
                    except RECOVERABLE as error:
                        errors.append({'race_id': path.name, 'version': forecast['version'], 'error': str(error)})
                if eligible:
                    grouped[path.name] = (path, eligible)
                    due.extend((path, value) for value in eligible)
            except RECOVERABLE as error:
                errors.append({'race_id': path.name, 'error': str(error)})
        jra_results, problems = prior_result_urls(history, due, result_seeds, refresh_results=refresh_results)
        discovery_errors.extend(problems)
        batches = collect_jobs([
            (race, settle_saved_versions, (path, forecasts, jra_results.get(race)))
            for race, (path, forecasts) in grouped.items()
        ], errors) if not refresh_results else [
            settle_saved_versions(path, forecasts, jra_results.get(race), refresh_result=True)
            for race, (path, forecasts) in grouped.items()]
        for batch in batches:
            settlements.extend(batch['settlements'])
            errors.extend(batch['errors'])
    return {'generated_at': datetime.now(JST).isoformat(), 'dates': [day.isoformat() for day in days],
            'discovered': len(ordinary_urls), 'discovered_all': len(urls),
            'separate_model_targets': separate_model_targets,
            'already_final': sorted(set(ordinary_urls) & existing.keys()),
            'forecast': activity, 'updates': updates, 'settlements': settlements,
            'discovery_errors': discovery_errors, 'errors': errors}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--config', type=Path, help='shared operations/storage configuration')
    parser.add_argument('--date', action='append', type=date.fromisoformat)
    parser.add_argument('--jra-card-seed', action='append', default=[])
    parser.add_argument('--jra-result-seed', action='append', default=[])
    parser.add_argument('--mode', choices=['all', 'forecast', 'settle'], default='all')
    parser.add_argument('--model', choices=['specialists', 'local', 'openai'], default='specialists')
    parser.add_argument('--settle-lookback', type=int, default=7)
    parser.add_argument('--restore', action='append', type=Path, default=[])
    parser.add_argument('--archive', type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--version', action='append', type=int, help='settle only this saved version; may repeat')
    selection.add_argument('--all-saved-versions', action='store_true', help='settle every saved FINAL/UPDATE edition')
    parser.add_argument('--refresh-results', action='store_true', help='fetch a new immutable official-result correction')
    args = parser.parse_args()
    if args.version and any(value < 2 for value in args.version):
        parser.error('settlement version must be at least 2')
    if args.settle_lookback < 0:
        parser.error('settle lookback cannot be negative')
    if args.config:
        os.environ['PRISM_OPERATIONS_CONFIG'] = str(operations_config_path(args.config))
    today = datetime.now(JST).date()
    horizon = {3: 3, 4: 2}.get(today.weekday(), 1)
    days = sorted(set(args.date or [today + timedelta(days=offset) for offset in range(horizon + 1)]))
    reserve = load_storage_policy()['reserve_bytes'] if args.restore else DEFAULT_RESTORE_RESERVE_BYTES
    denied_archives = {}
    for archive in args.restore:
        try:
            admit_history_restore(args.out, archive, reserve_bytes=reserve)
        except RestoreStorageAdmissionError as error:
            denied_archives[str(archive)] = {**error.decision, 'archive': str(archive),
                                            'feedback_created': False}
    if denied_archives and not args.out.is_dir():
        # Do not create an empty replacement history/lock to report a denial.
        print(json.dumps({'generated_at': datetime.now(JST).isoformat(),
            'dates': [day.isoformat() for day in days], 'forecast': {'errors': [], 'finalized': 0},
            'updates': [], 'settlements': [], 'errors': [], 'discovery_errors': [],
            'restore_deferred': list(denied_archives.values())}, ensure_ascii=False, indent=2))
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / '.race-day.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        restore_deferred = list(denied_archives.values())
        for archive in args.restore:
            if str(archive) in denied_archives:
                continue
            try:
                restore_history(args.out, archive, reserve_bytes=reserve)
            except RestoreStorageAdmissionError as error:
                restore_deferred.append({**error.decision, 'archive': str(archive),
                                         'feedback_created': False})
            except FeedbackStorageAdmissionError as error:
                restore_deferred.append({**error.decision, 'stage': 'feedback_DB_restore',
                                         'archive': str(archive), 'feedback_created': False})
        if any(row.get('storage_exhausted') for row in restore_deferred):
            # A target may contain an explicitly UNVERIFIED partial JSON/DB.
            # Keep it for inspection and refuse dependent work/backfilling.
            print(json.dumps({'generated_at': datetime.now(JST).isoformat(),
                'dates': [day.isoformat() for day in days], 'forecast': {'errors': [], 'finalized': 0},
                'updates': [], 'settlements': [], 'errors': [], 'discovery_errors': [],
                'restore_deferred': restore_deferred, 'dependent_work_started': False},
                ensure_ascii=False, indent=2))
            return 1
        report = run(args.out, days, model=args.model, card_seeds=args.jra_card_seed,
                     result_seeds=args.jra_result_seed, mode=args.mode, lookback=args.settle_lookback,
                     versions=args.version, all_saved_versions=args.all_saved_versions, refresh_results=args.refresh_results)
        report['restore_deferred'] = restore_deferred
        if args.archive:
            export_history(args.out, args.archive, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report['errors'] or report['discovery_errors'] or report['forecast']['errors']
                    or report['forecast'].get('deferred')
                    or report['restore_deferred']
                    or any(row.get('status') == 'DEFERRED_INSUFFICIENT_STORAGE'
                           for row in [*report['updates'], *report['settlements']])))


if __name__ == '__main__':
    sys.exit(main())
