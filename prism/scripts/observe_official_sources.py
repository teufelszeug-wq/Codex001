"""Bounded official observations using the common config, without model/DB writes."""
import argparse
from datetime import date, datetime, timedelta, timezone
import errno
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from zoneinfo import ZoneInfo

from operations_runtime import config_path, load_config, preflight
from storage_policy import load_storage_policy
from run_race_day import latest_edition, _card_for_forecast, race_day_changes
from run_forecast_batch import target
from discover_official_races import discover_jra, discover_nar, nar_result_url
from fetch_jra_racecard import verify_racecard_source as verify_jra
from fetch_nar_racecard import verify_racecard_source as verify_nar
from fetch_official_result import (fetch as fetch_result, OfficialResultPending,
                                   verify_pending_source, verify_saved_source)

JST = ZoneInfo('Asia/Tokyo')
RACE_ID = re.compile(r'\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}')
MAX_TARGETS = 32
MAX_RAW_BYTES = 3_000_000  # Both official fetchers enforce this HTTP response cap.
RECEIPT_ALLOWANCE = 500_000
CARD_GZIP_LIMIT = 100_000
RESULT_GZIP_LIMIT = 100_000
GOOD = {'NO_MATERIAL_CHANGE', 'MATERIAL_CHANGE_STAGED_ONLY', 'PENDING_OFFICIAL_RESULT',
        'RESULT_READY_SETTLEMENT_NOT_INVOKED', 'SKIPPED_AFTER_OFF'}


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def _write(path, data):
    # Keep incomplete files on unexpected ENOSPC; never replace an old observation.
    with Path(path).open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _free(path):
    return shutil.disk_usage(path).free


def validate_output(output, paths):
    output = Path(output).expanduser().absolute()
    if output.exists() or any(p.is_symlink() for p in (output, *output.parents)):
        raise ValueError('an unused non-symlink observation output is required')
    if not output.parent.is_dir():
        raise ValueError('observation output parent must already exist')
    for value in paths.values():
        private = Path(value).resolve()
        if output == private or output.is_relative_to(private) or private.is_relative_to(output):
            raise ValueError('observation output must be separate from source and canonical data')
    return output


def _baseline(history, race, *, require_raw=True):
    directory = history / race
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError('saved race directory is unavailable')
    saved = latest_edition(directory)
    if saved is None:
        raise ValueError('saved final or UPDATE edition is unavailable')
    card_path = _card_for_forecast(directory, saved)
    card = json.loads(card_path.read_text(encoding='utf8'))
    if saved['race_id'] != race or card.get('race_id') != race:
        raise ValueError('saved card race mismatch')
    metadata = saved.get('metadata', {})
    if (not metadata.get('source_sha256') or not metadata.get('captured_at')
            or card.get('source_sha256') != metadata['source_sha256']
            or card.get('captured_at') != metadata['captured_at']):
        raise ValueError('latest saved edition exact source/capture binding required')
    if require_raw:
        (verify_nar if card.get('authority') == 'NAR' else verify_jra)(card)
    identity, _ = target(card['official_url'])
    if identity != race:
        raise ValueError('saved official URL race mismatch')
    return saved, card, card_path


def _raw_inventory(folder):
    return [{'path': str(p), 'bytes': p.stat().st_size,
             'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(folder.glob('*')) if p.is_file() and not p.is_symlink()]


def _save_compressed(value, path, *, limit, reserve, output, free_probe):
    encoded = _json_bytes(value)
    if len(encoded) > 4_000_000:
        return {'status': 'OBSERVATION_OUTPUT_TOO_LARGE', 'raw_capture_retained': True}
    data = gzip.compress(encoded, mtime=0)
    if len(data) > limit:
        return {'status': 'OBSERVATION_OUTPUT_TOO_LARGE', 'raw_capture_retained': True}
    free = free_probe(output)
    required = reserve + len(data) + RECEIPT_ALLOWANCE
    if free < required:
        return {'status': 'CAPTURED_OUTPUT_DEFERRED_CAPACITY', 'free_bytes': free,
                'required_free_bytes': required, 'raw_capture_retained': True}
    _write(path, data)
    return {'gzip_path': str(path), 'gzip_bytes': len(data),
            'gzip_sha256': hashlib.sha256(data).hexdigest(),
            'expanded_sha256': hashlib.sha256(encoded).hexdigest(),
            'format': 'gzip JSON observation; not an executed forecast input'}


def observe(history, output, race_ids, pending_ids, *, operation_date, reserve,
            discovery=False, now=None, free_probe=None, execution_context=None,
            result_max_source_bytes=MAX_RAW_BYTES):
    """The caller validates the common preflight/output; the existing lock is never created."""
    now = now or datetime.now(timezone.utc)
    free_probe = free_probe or _free
    history, output = Path(history), Path(output)
    if now.astimezone(JST).date() != operation_date:
        raise ValueError('explicit date differs from actual JST date')
    if type(reserve) is not int or reserve < 0:
        raise ValueError('reserve must be nonnegative integer decimal bytes')
    if type(result_max_source_bytes) is not int or not 0 < result_max_source_bytes <= MAX_RAW_BYTES:
        raise ValueError('result source byte limit must be a positive integer at most3000000')
    if len(race_ids) + len(pending_ids) > MAX_TARGETS:
        raise ValueError('too many observation targets')
    if any(not RACE_ID.fullmatch(race) for race in [*race_ids, *pending_ids]):
        raise ValueError('invalid saved race identity')
    if len(set(race_ids)) != len(race_ids) or len(set(pending_ids)) != len(pending_ids):
        raise ValueError('duplicate observation targets')
    if any('-NAR-' not in race for race in pending_ids):
        raise ValueError('pending-result observation currently supports saved NAR only')
    lock = history / '.race-day.lock'
    if not lock.is_file() or lock.is_symlink():
        raise ValueError('existing race-day lock is required')
    report = {'schema': 'prism.official_observation/v1', 'operation_day_jst': str(operation_date),
              'started_at': now.isoformat(), 'forecast_execution': 'NOT_REQUESTED',
              'new_model_execution_ids': 0, 'new_forecasts': 0, 'new_papers': 0,
              'new_settlements': 0, 'new_reviews': 0, 'real_purchases': 0,
              'reserve_bytes': reserve, 'maximum_raw_bytes_per_fetch': MAX_RAW_BYTES,
              'maximum_result_raw_bytes_per_fetch': result_max_source_bytes,
              'source_fetch_calls': 0, 'rows': [], 'discovery': {},
              'entry': execution_context,
              'baseline_scope': 'latest saved edition shape/time plus exact raw/capture binding; not a full cryptographic ledger audit'}
    with lock.open('rb') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output.mkdir(mode=0o700)
        if discovery:
            urls, errors = discover_jra([operation_date, operation_date + timedelta(days=1)])
            report['discovery']['JRA'] = {'status': 'VERIFIED_LINKS' if urls and not errors else 'INCOMPLETE',
                'official_navigation_links': len(urls), 'urls': urls, 'errors': errors,
                'parsed_cards': 0, 'navigation_raw_archived': False}
            urls, errors = discover_nar([operation_date])
            report['discovery']['NAR'] = {'status': 'VERIFIED_LINKS' if urls and not errors else 'INCOMPLETE',
                'ordinary_links': sum('OBIHIRO' not in race for race in urls),
                'BANEI_links_separate': sum('OBIHIRO' in race for race in urls),
                'urls': urls, 'errors': errors, 'parsed_cards': 0, 'navigation_raw_archived': False}
        disk_full = False
        for kind, races in (('card', race_ids), ('result', pending_ids)):
            limit = CARD_GZIP_LIMIT if kind == 'card' else RESULT_GZIP_LIMIT
            raw_limit = MAX_RAW_BYTES if kind == 'card' else result_max_source_bytes
            # Allow the full bounded raw response, gzip output, and capture/receipt metadata.
            required = reserve + raw_limit + limit + RECEIPT_ALLOWANCE
            for race in races:
                row = {'race_id': race, 'kind': kind, 'forecast_execution': 'NOT_REQUESTED',
                       'raw_source_byte_limit': raw_limit}
                try:
                    saved, old_card, old_path = _baseline(history, race, require_raw=kind == 'card')
                    row.update(baseline_version=saved['version'], baseline_card=str(old_path),
                               baseline_source_sha256=old_card['source_sha256'],
                               baseline_captured_at=old_card['captured_at'],
                               baseline_forecast_sha256=hashlib.sha256((history / race / f"v{saved['version']}.json").read_bytes()).hexdigest())
                    row['baseline_raw_capture_status'] = 'VERIFIED'
                    if kind == 'result':
                        # Official result availability can be observed independently
                        # when an old capture is unavailable. Never turn that into
                        # permission to settle or to repair the old raw with new bytes.
                        try:
                            verify_nar(old_card)
                        except (OSError, ValueError, KeyError, TypeError) as error:
                            row.update(baseline_raw_capture_status='UNVERIFIED',
                                       baseline_raw_error=str(error)[:2000])
                except (OSError, ValueError, KeyError, TypeError) as error:
                    row.update(status='BASELINE_UNVERIFIED', error_type=type(error).__name__, error=str(error)[:2000])
                    report['rows'].append(row)
                    continue
                if kind == 'card' and datetime.fromisoformat(saved['off_at']) <= now:
                    row['status'] = 'SKIPPED_AFTER_OFF'
                    report['rows'].append(row)
                    continue
                free = free_probe(output)
                if disk_full or free < required:
                    row.update(status='NOT_FETCHED_CAPACITY_BUDGET', free_bytes=free,
                               required_free_bytes=required, stopped_after_ENOSPC=disk_full)
                    report['rows'].append(row)
                    continue
                folder = output / f'{kind}-{race}'
                raw = folder / 'official-sources'
                folder.mkdir()
                try:
                    report['source_fetch_calls'] += 1
                    if kind == 'card':
                        identity, fetch = target(old_card['official_url'],
                            previous_runners=saved['metadata'].get('entry_status', ()), raw_dir=raw)
                        if identity != race:
                            raise ValueError('official request race identity mismatch')
                        value = fetch()
                        (verify_nar if value.get('authority') == 'NAR' else verify_jra)(value)
                        if value.get('race_id') != race:
                            raise ValueError('fresh card race identity mismatch')
                        changed = race_day_changes(saved, value)
                        status = 'MATERIAL_CHANGE_STAGED_ONLY' if changed else 'NO_MATERIAL_CHANGE'
                    else:
                        fetch_options = ({'max_source_bytes': raw_limit} if raw_limit != MAX_RAW_BYTES else {})
                        value = fetch_result(nar_result_url(old_card['official_url']), raw_dir=raw, **fetch_options)
                        if value.get('race_id') != race:
                            raise ValueError('official result race identity mismatch')
                        if not verify_saved_source(value, folder, card=old_card):
                            raise ValueError('fresh official result raw capture required')
                        status = 'RESULT_READY_SETTLEMENT_NOT_INVOKED'
                    persisted = _save_compressed(value, folder / f'{kind}.json.gz', limit=limit,
                        reserve=reserve, output=output, free_probe=free_probe)
                    row.update(status=persisted.pop('status', status), **persisted,
                               captured_at=value.get('captured_at') or value.get('observed_at'),
                               source_sha256=value.get('source_sha256'))
                    if kind == 'card':
                        row.update(track_condition=value.get('track_condition'), pending_version=saved['version'] + 1 if changed else None)
                except OfficialResultPending as pending:
                    try:
                        verify_pending_source(pending)
                        if pending.race_id != race:
                            raise ValueError('pending result identity mismatch')
                        row.update(status='PENDING_OFFICIAL_RESULT', source_snapshot=pending.source_snapshot)
                    except (OSError, ValueError, KeyError, TypeError) as error:
                        row.update(status='PENDING_SOURCE_UNVERIFIED',
                                   error_type=type(error).__name__, error=str(error)[:2000])
                except (OSError, ValueError, KeyError, TypeError) as error:
                    disk_full = isinstance(error, OSError) and error.errno == errno.ENOSPC
                    row.update(status='NOT_COMPLETED_ENOSPC' if disk_full else 'SOURCE_OR_PARSE_UNAVAILABLE',
                               error_type=type(error).__name__, error=str(error)[:2000],
                               partial_work_may_exist=disk_full)
                finally:
                    row['retained_raw_files'] = _raw_inventory(raw)
                report['rows'].append(row)
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        report['free_bytes_after'] = free_probe(output)
        report['counts'] = {status: sum(row['status'] == status for row in report['rows'])
                            for status in sorted({row['status'] for row in report['rows']})}
        report['status'] = ('EXECUTED' if all(row['status'] in GOOD for row in report['rows'])
                            and all(x['status'] == 'VERIFIED_LINKS' for x in report['discovery'].values()) else 'INCOMPLETE')
        receipt = _json_bytes(report)
        if len(receipt) > RECEIPT_ALLOWANCE:
            raise ValueError('observation receipt exceeds retained budget')
        _write(output / 'receipt.json', receipt)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config'); p.add_argument('--date', required=True, type=date.fromisoformat)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--race-id', action='append', default=[])
    p.add_argument('--pending-result-race-id', action='append', default=[])
    p.add_argument('--result-max-source-bytes', type=int, default=MAX_RAW_BYTES,
                   help='Opt in to a stricter result HTTP/read cap, at most3000000 bytes; reserve/model policy is unchanged')
    p.add_argument('--discover', action='store_true')
    a = p.parse_args()
    try:
        if not a.race_id and not a.pending_result_race_id and not a.discover:
            raise ValueError('explicit observation targets or discovery required')
        selected = config_path(a.config); cfg = load_config(selected)
        before = preflight(cfg, selected, execute=False, dates=[str(a.date)], mode='forecast')
        if before['preflight']['readiness'] != 'READY':
            raise ValueError('common runtime preflight is blocked')
        output = validate_output(a.out, before['paths'])
        policy = load_storage_policy(selected)
        report = observe(before['paths']['history'], output, a.race_id, a.pending_result_race_id,
                         operation_date=a.date, reserve=policy['reserve_bytes'], discovery=a.discover,
                         result_max_source_bytes=a.result_max_source_bytes,
                         execution_context={'argv': sys.argv, 'config_path': str(selected),
                             'source': before.get('source'), 'python': sys.executable,
                             'preflight_observed_at': before['observed_at']})
        print(json.dumps({'schema': report['schema'], 'status': report['status'],
                          'receipt': str(output / 'receipt.json'), 'counts': report['counts'],
                          'source_fetch_calls': report['source_fetch_calls'],
                          'new_model_execution_ids': 0, 'new_settlements': 0}))
        return int(report['status'] != 'EXECUTED')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'BUSY' if isinstance(error, BlockingIOError) else 'INCOMPLETE',
                          'error_type': type(error).__name__, 'new_model_execution_ids': 0,
                          'new_settlements': 0, 'receipt_saved': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
