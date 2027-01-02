"""Run a supplied list of official racecards in scheduled post-time order."""
import argparse
from datetime import datetime, timezone
import errno
import json
import os
import re
import hashlib
import gzip
import sqlite3
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_learning.local_feedback import read_feedback_context
from storage_policy import StorageAdmissionError, require_forecast_storage

from fetch_jra_racecard import fetch_for_forecast as fetch_jra, racecard_identity as jra_identity
from fetch_nar_racecard import fetch_for_forecast as fetch_nar, racecard_identity as nar_identity, VENUES

PANEL = Path(__file__).with_name('run_forecast_panel.mjs')
from prism_records.feedback_context import (MAX_FEEDBACK_BYTES, SHARED_FEEDBACK_SCHEMA,
    SHARED_PARTS_SCHEMA, FEEDBACK_BINDINGS, _feedback_path, _feedback_bindings,
    feedback_bytes, read_saved_feedback_context)


def is_banei_race_id(race):
    return isinstance(race, str) and re.fullmatch(r'\d{8}-NAR-OBIHIRO-\d{2}', race) is not None


def banei_dispatch_record(race, *, source=None, model=None):
    return {'race_id': race, 'status': 'BANEI_SEPARATE_MODEL_REQUIRED',
            'source': source, 'requested_model': model,
            'reason': 'ordinary forecast models do not execute BANEI; a separate model route is required',
            'ordinary_model_executed': False}


class BaneiSeparateModelRequired(ValueError):
    def __init__(self, race):
        self.race_id = race
        super().__init__('BANEI requires a separate model route: ' + str(race))


def _banei_url_race(url):
    # Classify the official URL before prepare can make a raw/race directory.
    # Keep target()'s legacy fetcher call shape and synthetic ordinary stubs.
    if urlsplit(url).hostname != 'www.keiba.go.jp':
        return None
    day, venue, number = nar_identity(url)
    race = f'{day.replace("-", "")}-NAR-{VENUES[venue][1]}-{number:02d}'
    return race if is_banei_race_id(race) else None


def _ordinary_card(card):
    if not isinstance(card, dict):
        raise ValueError('racecard must be an object')
    race = card.get('race_id')
    authority = card.get('authority')
    course = card.get('course')
    surface = course.get('surface') if isinstance(course, dict) else None
    if authority == 'JRA' and surface == 'BANEI':
        raise ValueError('JRA racecard cannot use BANEI surface')
    if is_banei_race_id(race):
        if authority not in (None, 'NAR'):
            raise ValueError('BANEI racecard authority mismatch')
        raise BaneiSeparateModelRequired(race)
    if authority == 'NAR' and surface == 'BANEI':
        raise BaneiSeparateModelRequired(race)


def target(url, *, previous_runners=(), raw_dir=None):
    host = urlsplit(url).hostname
    if host in {'jra.go.jp', 'www.jra.go.jp'}:
        date, _, venue, _, _, race = jra_identity(url)
        return f'{date}-JRA-{venue}-{race:02d}', lambda: fetch_jra(
            url, allow_unframed=True, previous_runners=previous_runners,
            **({'raw_dir': raw_dir} if raw_dir is not None else {}))
    if host == 'www.keiba.go.jp':
        date, venue, race = nar_identity(url)
        return f'{date.replace("-", "")}-NAR-{VENUES[venue][1]}-{race:02d}', lambda: fetch_nar(
            url, **({'raw_dir': raw_dir} if raw_dir is not None else {}))
    raise ValueError('official JRA or NAR racecard URL required')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save_bytes_once(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temporary = Path(out.name)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    finally:
        if temporary is not None:
            temporary.unlink()
    return path.read_bytes()


def save_input(path, card):
    data = (json.dumps(card, ensure_ascii=False) + '\n').encode('utf-8')
    return json.loads(save_bytes_once(path, data))


def save_feedback_context_bytes(path, data):
    """Atomically create an immutable gzip copy without altering one input byte."""
    path = _feedback_path(path)
    if not path.name.endswith('.json.gz'):
        raise ValueError('new feedback context requires .json.gz')
    if len(data) > MAX_FEEDBACK_BYTES:
        raise ValueError('expanded feedback context exceeds byte limit')
    json.loads(data.decode('utf-8'))
    save_bytes_once(path, gzip.compress(data, mtime=0))
    selected, _ = read_saved_feedback_context(path)
    if feedback_bytes(selected) != data:
        raise ValueError('immutable feedback context bytes disagree')
    return selected


def save_shared_feedback_context_bytes(path, data, *, minimum_bytes=1024 * 1024):
    """Share only new large contexts; never transform a saved raw/gzip original.

    Raw JSON value fragments retain float spelling and insertion order across
    Python and JavaScript. Reconstructed bytes must equal the existing writer's
    complete input, rather than merely parse to a similar object.
    """
    path = _feedback_path(path)
    if not path.name.endswith('.json.gz'):
        raise ValueError('new feedback context requires .json.gz')
    raw = Path(str(path)[:-3])
    if raw.exists() or raw.is_symlink() or path.exists():
        selected, _ = read_saved_feedback_context(path)
        if feedback_bytes(selected) != data:
            raise ValueError('immutable feedback context bytes disagree')
        return selected
    if len(data) > MAX_FEEDBACK_BYTES:
        raise ValueError('expanded feedback context exceeds byte limit')
    value = json.loads(data.decode('utf-8'))
    if (len(data) < minimum_bytes or not isinstance(value, dict)
            or value.get('schema') != 'prism.local_feedback_context/v1'
            or not _feedback_bindings({key: value.get(key) for key in FEEDBACK_BINDINGS})):
        return save_feedback_context_bytes(path, data)
    parts = {key: json.dumps(item, ensure_ascii=False) for key, item in value.items()
             if key not in FEEDBACK_BINDINGS}
    bindings = {key: item for key, item in value.items()
                if key in FEEDBACK_BINDINGS}
    merged = {**parts, **{key: json.dumps(item, ensure_ascii=False) for key, item in bindings.items()}}
    restored = ('{' + ', '.join(json.dumps(key, ensure_ascii=False) + ': ' + merged[key]
                              for key in value) + '}\n').encode('utf-8')
    common_data = (json.dumps({'schema': SHARED_PARTS_SCHEMA, 'parts': parts}, ensure_ascii=False) + '\n').encode('utf-8')
    if restored != data or len(common_data) > MAX_FEEDBACK_BYTES:
        return save_feedback_context_bytes(path, data)
    digest = hashlib.sha256(common_data).hexdigest()
    pool = _feedback_path(raw.parent.parent / '.feedback-context-pool')
    pool.mkdir(mode=0o700, exist_ok=True)
    blob = _feedback_path(pool / (digest + '.json.gz'))
    if not blob.exists():
        save_bytes_once(blob, gzip.compress(common_data, mtime=0))
    if feedback_bytes(blob, _resolve_reference=False) != common_data:
        raise ValueError('immutable shared feedback blob bytes disagree')
    reference = {'schema': SHARED_FEEDBACK_SCHEMA,
                 'common': {'file': blob.name, 'sha256': digest, 'bytes': len(common_data)},
                 'bindings': bindings, 'key_order': list(value), 'expanded_bytes': len(data),
                 'expanded_sha256': hashlib.sha256(data).hexdigest()}
    save_input(raw, reference)
    if feedback_bytes(raw) != data:
        raise ValueError('immutable shared feedback context bytes disagree')
    return raw


def feedback_stage(card):
    stage = card.get('entry_stage')
    if stage not in {None, 'DRAW_CONFIRMED', 'DECLARATIONS'}:
        raise ValueError('unsupported feedback racecard entry_stage')
    return 'declarations' if stage == 'DECLARATIONS' else 'numbered'


def validate_feedback_identity(value, card):
    cutoff = datetime.fromisoformat(value.get('as_of', '').replace('Z', '+00:00'))
    off = datetime.fromisoformat(card['off_at'].replace('Z', '+00:00'))
    if (value.get('schema') != 'prism.local_feedback_context/v1' or value.get('current_race_id') != card['race_id']
            or value.get('racecard_source_sha256') != card['source_sha256']
            or not re.fullmatch(r'[a-f0-9]{64}', value.get('source_database_sha256', ''))
            or cutoff.tzinfo is None or cutoff >= off or cutoff > datetime.now(timezone.utc)):
        raise ValueError('learning context identity or card source mismatch')


def prepare(directory, url):
    race, _ = target(url)
    if is_banei_race_id(race):
        raise BaneiSeparateModelRequired(race)
    race_dir = directory / race
    numbered = race_dir / 'racecard.json'
    early = race_dir / 'declarations-racecard.json'
    if numbered.exists():
        card = read_json(numbered)
    else:
        # Bound new raw/card writes before mkdir or any network request.  A
        # saved numbered card remains readable even when new work is deferred.
        require_forecast_storage(directory, stage='prepare')
        race_dir.mkdir(parents=True, exist_ok=True)
        capture_race, fetch = target(url, raw_dir=race_dir / 'official-sources')
        if capture_race != race:
            raise ValueError('official capture race identity changed')
        try:
            card = fetch()
        except OSError:
            if not early.exists():
                raise
            card = read_json(early)
        path = early if card.get('entry_stage') == 'DECLARATIONS' else numbered
        if card['race_id'] != race:
            raise ValueError('racecard identity changed')
        card = save_input(path, card)
    if card['race_id'] != race:
        raise ValueError('saved racecard identity mismatch')
    _ordinary_card(card)
    return race, card


def prepare_feedback_context(directory, card_path, update_from=None):
    """Freeze an available prior-race context for this new edition only.

    Saved editions without a context stay unchanged. Descriptive reviews are
    supplied for audit; they are not silently adopted as scoring rules.
    """
    database = directory / 'learning.sqlite'
    if not database.is_file():
        return None
    card = read_json(card_path)
    stage = feedback_stage(card)
    if not re.fullmatch(r'[a-f0-9]{64}', card.get('source_sha256', '')):
        raise ValueError('feedback racecard source SHA256 required')
    folder = directory / card['race_id']
    version = 2 if update_from is None else update_from + 1
    path = folder / f'feedback-context-v{version}.json'
    if path.exists() or Path(str(path) + '.gz').exists():
        selected, legacy = read_saved_feedback_context(path)
        current_update_day = (update_from is None or
            datetime.fromisoformat(legacy['as_of']).astimezone(ZoneInfo('Asia/Tokyo')).date()
            == datetime.now(ZoneInfo('Asia/Tokyo')).date())
        if legacy.get('racecard_source_sha256') == card['source_sha256'] and current_update_day:
            validate_feedback_identity(legacy, card)
            return selected
        # Declaration v2 was historically frozen even though its forecast was
        # declarations-v1. A numbered final is a distinct source identity.
        declarations_path = folder / 'declarations-racecard.json'
        if stage != 'numbered':
            raise ValueError('learning context identity or card source mismatch')
        if update_from is not None:
            if (folder / f'v{version}.json').exists():
                raise ValueError('saved UPDATE cannot acquire another input context')
            originals = [folder / 'racecard.json', *folder.glob('racecard-*.json')]
            matches = []
            for original in originals:
                if original.is_file():
                    retained = read_json(original)
                    if retained.get('source_sha256') == legacy.get('racecard_source_sha256'):
                        matches.append(retained)
            if not matches:
                raise ValueError('learning context identity or card source mismatch: staged original missing')
            validate_feedback_identity(legacy, matches[0])
            capture_key = hashlib.sha256(card['captured_at'].encode()).hexdigest()[:16]
            path = folder / f'feedback-context-numbered-v{version}-{card["source_sha256"]}-{capture_key}.json'
        else:
            if not declarations_path.is_file():
                raise ValueError('learning context identity or card source mismatch')
            declarations = read_json(declarations_path)
            if feedback_stage(declarations) != 'declarations' or declarations['race_id'] != card['race_id']:
                raise ValueError('learning context declaration source identity mismatch')
            validate_feedback_identity(legacy, declarations)
            path = folder / f'feedback-context-numbered-v{version}-{card["source_sha256"]}.json'
    if not path.exists() and not Path(str(path) + '.gz').exists():
        if update_from is None and any(folder.glob('v[12].json')):
            return None
        cutoff = datetime.now(timezone.utc)
        if cutoff >= datetime.fromisoformat(card['off_at'].replace('Z', '+00:00')):
            raise ValueError('new learning context must be frozen before off')
        try:
            value = read_feedback_context(database, as_of=cutoff.isoformat(), current_race_id=card['race_id'])
        except (OSError, sqlite3.DatabaseError) as error:
            folder.mkdir(parents=True, exist_ok=True)
            save_input(folder / f'feedback-context-unavailable-v{version}.json', {
                'race_id': card['race_id'], 'recorded_at': cutoff.isoformat(),
                'status': 'UNAVAILABLE_NOT_ADOPTED', 'error': f'{type(error).__name__}: {error}',
                'source_database_sha256': hashlib.sha256(database.read_bytes()).hexdigest(),
            })
            return None
        value.update({'source_database_sha256': hashlib.sha256(database.read_bytes()).hexdigest(),
                      'racecard_source_sha256': card['source_sha256'],
                      'usage': 'AUDIT_CONTEXT_NOT_SCORE_ADOPTION'})
        folder.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(value, ensure_ascii=False) + '\n').encode('utf-8')
        save_shared_feedback_context_bytes(Path(str(path) + '.gz'), data)
    selected, value = read_saved_feedback_context(path)
    validate_feedback_identity(value, card)
    return selected


def _completed_panel(directory, card_path, model, update_from=None):
    """Identify an exact saved completed panel before applying a write gate.

    The Node reader still validates the ledger, dialogue and input hash.  This
    check only prevents a capacity estimate from blocking that read-only path.
    """
    if not card_path.is_file():
        return False
    card = read_json(card_path)
    folder = directory / card['race_id']
    early = card.get('entry_stage') == 'DECLARATIONS'
    version = 1 if early else 2 if update_from is None else update_from + 1
    saved_path = folder / (f'declarations-v{version}.json' if early else f'v{version}.json')
    discussion = folder / (f'declarations-roundtable-v{version}.json' if early else 'roundtable-v1.json')
    if not saved_path.is_file() or not discussion.is_file():
        return False
    saved = read_json(saved_path)
    source = saved if early else saved.get('metadata', {})
    expected_backend = 'local_program' if model == 'specialists' else 'local_rules' if model == 'local' else None
    if model == 'openai' and os.environ.get('PRISM_OPENAI_MODEL'):
        expected_backend = 'openai:' + os.environ['PRISM_OPENAI_MODEL']
    return (saved.get('race_id') == card['race_id'] and saved.get('version') == version
            and source.get('source_sha256') == card.get('source_sha256')
            and source.get('captured_at') == card.get('captured_at')
            and (early or source.get('phase') == ('FINAL' if update_from is None else 'UPDATE'))
            and expected_backend is not None and source.get('model_backend') == expected_backend)


def run_panel(directory, card_path, model, update_from=None):
    if card_path.is_file():
        card = read_json(card_path)
        if not isinstance(card, dict):
            raise ValueError('racecard must be an object')
        if is_banei_race_id(card_path.parent.name) and card.get('authority') not in (None, 'NAR'):
            raise ValueError('BANEI racecard authority mismatch')
        _ordinary_card(card)
    if is_banei_race_id(card_path.parent.name):
        raise BaneiSeparateModelRequired(card_path.parent.name)
    if not _completed_panel(directory, card_path, model, update_from):
        require_forecast_storage(directory, stage='panel')
    arguments = ['node', str(PANEL), '--card', str(card_path), '--out', str(directory), '--model', model]
    context = prepare_feedback_context(directory, card_path, update_from)
    if context:
        arguments.extend(('--feedback-context', str(context)))
    evidence = card_path.parent / 'specialist-evidence.json'
    if card_path.name != 'declarations-racecard.json' and evidence.is_file():
        arguments.extend(('--evidence', str(evidence)))
    if update_from is not None:
        arguments.extend(('--update-from', str(update_from)))
    result = subprocess.run(arguments, capture_output=True, text=True, timeout=600, check=False)
    if result.returncode != 0:
        # Node reports filesystem errors through stderr.  Preserve its failure
        # rather than trying every remaining new panel after a full filesystem.
        if re.search(r'\bENOSPC:\s*no space left on device|\[Errno 28\]', result.stderr, re.IGNORECASE):
            raise OSError(errno.ENOSPC, result.stderr.strip() or 'child reported ENOSPC')
        raise ValueError(result.stderr.strip() or 'forecast command failed')
    return json.loads(result.stdout)


def validate_panel_output(value, race, card, expected_phase):
    # A successful subprocess is not evidence of a completed forecast.
    forecasts = value.get('forecasts')
    if not isinstance(forecasts, list) or not forecasts:
        raise ValueError('forecast output has no forecaster records')
    if not value.get('saved_at'):
        raise ValueError('forecast output has no saved_at')
    if value.get('race_id') != race:
        raise ValueError('forecast output race_id mismatch')
    if value.get('runners') != sum(row.get('status') not in {'SCRATCHED', 'EXCLUDED'} for row in card['runners']):
        raise ValueError('forecast output runner count mismatch')
    if any(not isinstance(row, dict) for row in forecasts):
        raise ValueError('forecast output contains malformed forecaster record')
    identities = [row.get('execution_id') for row in forecasts]
    if len(identities) != len(forecasts) or any(not isinstance(key, str) or not key.strip() for key in identities):
        raise ValueError('forecast output missing execution_id')
    if len(set(identities)) != len(identities):
        raise ValueError('forecast output duplicate execution_id')
    saved = datetime.fromisoformat(value['saved_at'].replace('Z', '+00:00'))
    off = datetime.fromisoformat(card['off_at'].replace('Z', '+00:00'))
    if saved.tzinfo is None or off.tzinfo is None or saved >= off:
        raise ValueError('forecast output not saved before scheduled start')
    if saved > datetime.now(timezone.utc):
        raise ValueError('forecast output saved_at is in the future')
    if value['phase'] != expected_phase:
        raise ValueError('forecast output phase does not match racecard stage')
    if expected_phase == 'FINAL':
        window = value.get('publication_window')
        if window not in {'PRE_DAY', 'RACE_DAY_PRE'}:
            raise ValueError('final forecast is not a PRE_DAY edition or labelled RACE_DAY_PRE edition')
        saved_day, off_day = (stamp.astimezone(ZoneInfo('Asia/Tokyo')).date() for stamp in (saved, off))
        if window == 'PRE_DAY' and saved_day >= off_day:
            raise ValueError('final forecast saved_at is not before race-local calendar day')
        if window == 'RACE_DAY_PRE' and saved_day != off_day:
            raise ValueError('RACE_DAY_PRE forecast saved_at is not on race-local calendar day')
    if any(not isinstance(row.get('tickets'), list) for row in forecasts):
        raise ValueError('forecast output missing tickets list')
    roster_path = Path(__file__).resolve().parents[1] / 'data' / 'operations' / 'forecast_roster.json'
    roster = read_json(roster_path)['forecasters']
    if len(forecasts) != len(roster):
        raise ValueError(f'forecast output incomplete forecaster roster: {len(forecasts)}/{len(roster)}')
    # New output carries stable IDs; legacy name-only records remain readable.
    if any('forecaster_id' in row for row in forecasts):
        expected_pairs = {(agent['id'], agent['name']) for agent in roster}
        actual_pairs = [(row.get('forecaster_id'), row.get('name')) for row in forecasts]
        if len(set(actual_pairs)) != len(actual_pairs) or set(actual_pairs) != expected_pairs:
            raise ValueError('forecast output forecaster ID/name mismatch')
    names = [row.get('name') for row in forecasts]
    expected_names = {row['name'] for row in roster}
    if len(set(names)) != len(names) or set(names) != expected_names:
        raise ValueError('forecast output forecaster roster names mismatch')


def verified_api_panel(forecasts):
    # A backend label alone is not evidence of separate provider responses.
    ids = [row.get('response_id') for row in forecasts]
    return bool(forecasts) and all(row.get('provider') == 'openai' for row in forecasts) and all(isinstance(i, str) and i.strip() for i in ids) and len(set(ids)) == len(ids)


def verified_local_program_panel(forecasts):
    roster = read_json(Path(__file__).resolve().parents[1] / 'data/operations/forecast_roster.json')['forecasters']
    expected = {row['id']: 'prism-specialist-' + row['method'] for row in roster}
    if not forecasts or len(forecasts) != len(expected) or {row.get('forecaster_id') for row in forecasts} != set(expected):
        return False
    return all(row.get('provider') == 'local_program' and row.get('mode') == 'independent_specialist_program'
               and row.get('program_id') == expected[row['forecaster_id']]
               and isinstance(row.get('program_version'), str) and row['program_version'].strip()
               and all(re.fullmatch(r'[a-f0-9]{64}', row.get(field, '') or '') for field in ('implementation_sha256', 'input_sha256'))
               and row.get('validation', {}).get('level') == 'STRUCTURAL_REGRESSION'
               for row in forecasts)


def run(directory, urls, *, model='specialists'):
    errors, prepared, deferred = [], [], []
    separate_model_targets = []
    separate_model_inputs = 0
    separated_races = set()
    def separate(race, source=None):
        nonlocal separate_model_inputs
        separate_model_inputs += 1
        if race not in separated_races:
            separate_model_targets.append(banei_dispatch_record(race, source=source, model=model))
            separated_races.add(race)
    exhausted = False
    def source_deferral(url, decision):
        try:
            race, _ = target(url)
        except ValueError:
            race = None
        return {'source': url, 'race_id': race, **decision}
    for url in urls:
        try:
            if banei := _banei_url_race(url):
                separate(banei, url)
                continue
            # After an actual write failure, a saved numbered card can still be
            # read.  Do not acquire more raw data for unsaved candidates.
            if exhausted:
                race, _ = target(url)
                if not (directory / race / 'racecard.json').is_file():
                    deferred.append({'source': url, 'race_id': race,
                                     'status': 'DEFERRED_INSUFFICIENT_STORAGE',
                                     'stage': 'prepare', 'reason': 'prior_ENOSPC_partial_files_preserved'})
                    continue
            race, card = prepare(directory, url)
            prepared.append((datetime.fromisoformat(card['off_at']), race, card))
        except BaneiSeparateModelRequired as error:
            separate(error.race_id, url)
        except StorageAdmissionError as error:
            deferred.append(source_deferral(url, error.decision))
        except OSError as error:
            if error.errno == errno.ENOSPC:
                exhausted = True
                deferred.append(source_deferral(url, {'status': 'DEFERRED_INSUFFICIENT_STORAGE',
                                 'stage': 'prepare', 'reason': 'ENOSPC_partial_files_preserved',
                                 'partial_work_may_exist': True}))
            else:
                errors.append({'source': url, 'error': str(error)})
        except ValueError as error:
            errors.append({'source': url, 'error': str(error)})
    rows = []
    seen = set()
    for _, race, card in sorted(prepared, key=lambda item: item[0]):
        if race in seen:
            continue
        seen.add(race)
        race_dir = directory / race
        early = card.get('entry_stage') == 'DECLARATIONS'
        card_path = race_dir / ('declarations-racecard.json' if early else 'racecard.json')
        stage_model = 'specialists' if early and model == 'openai' else model
        try:
            reused = _completed_panel(directory, card_path, stage_model)
            if exhausted and not reused:
                deferred.append({'race_id': race, 'status': 'DEFERRED_INSUFFICIENT_STORAGE',
                                 'stage': 'panel', 'reason': 'prior_ENOSPC_partial_files_preserved'})
                continue
            value = run_panel(directory, card_path, stage_model)
            validate_panel_output(value, race, card, 'DECLARATIONS' if early else 'FINAL')
            rows.append({
                'race_id': race, 'race_name': card['race_name'], 'off_at': card['off_at'],
                'phase': value['phase'], 'publication_window': value['publication_window'],
                'model_backend': value.get('model_backend') if isinstance(value.get('model_backend'), str) and value.get('model_backend').strip() else 'unverified',
                'verified_api_panel': verified_api_panel(value['forecasts']),
                'verified_local_program_panel': verified_local_program_panel(value['forecasts']),
                'runners': value['runners'], 'forecasters': len(value['forecasts']),
                'tickets': sum(len(row['tickets']) for row in value['forecasts']),
                'roundtable': value['roundtable'], 'saved_at': value['saved_at'],
                'reused_existing': reused,
            })
        except BaneiSeparateModelRequired as error:
            separate(error.race_id)
        except StorageAdmissionError as error:
            deferred.append({'race_id': race, **error.decision})
        except OSError as error:
            if error.errno == errno.ENOSPC:
                exhausted = True
                deferred.append({'race_id': race, 'status': 'DEFERRED_INSUFFICIENT_STORAGE',
                                 'stage': 'panel', 'reason': 'ENOSPC_partial_files_preserved',
                                 'partial_work_may_exist': True})
            else:
                errors.append({'race_id': race, 'error': str(error)})
        except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
            errors.append({'race_id': race, 'error': str(error)})
    # Distinguish completed local-rule forecasts from independently executed API models.
    # Unknown legacy backends must never be counted as verified external inference.
    backend_counts = {}
    for row in rows:
        backend = row['model_backend']
        backend_counts[backend] = backend_counts.get(backend, 0) + 1
    return {'generated_at': datetime.now(timezone.utc).isoformat(),
            'input_urls': len(urls), 'requested_urls': len(urls) - separate_model_inputs,
            'separate_model_input_urls': separate_model_inputs,
            'separate_model_targets': separate_model_targets,
            'model_backend_counts': backend_counts,
            'external_model_races': sum(row['verified_api_panel'] for row in rows),
            'local_specialist_races': sum(row['verified_local_program_panel'] for row in rows),
            'local_or_unverified_races': sum(not row['verified_api_panel'] for row in rows),
            'formal_api_finalized': sum(row['phase'] == 'FINAL' and row['verified_api_panel'] for row in rows),
            'formal_local_finalized': sum(row['phase'] == 'FINAL' and row['verified_local_program_panel'] for row in rows),
            'pre_day_finalized': sum(row['phase'] == 'FINAL' and row['publication_window'] == 'PRE_DAY' for row in rows),
            'race_day_pre_finalized': sum(row['phase'] == 'FINAL' and row['publication_window'] == 'RACE_DAY_PRE' for row in rows),
            'provisional_finalized': sum(row['phase'] == 'FINAL' and not (row['verified_api_panel'] or row['verified_local_program_panel']) for row in rows),
            # Retain upstream legacy counters without calling every non-API
            # execution provisional. Certification remains a separate gate.
            'unverified_finalized': sum(row['phase'] == 'FINAL' and not row['verified_api_panel'] for row in rows),
            'local_finalized_pending_certification': sum(row['phase'] == 'FINAL' and row['model_backend'] == 'local_rules' for row in rows),
            'finalized': sum(row['phase'] == 'FINAL' for row in rows),
            'declarations': sum(row['phase'] == 'DECLARATIONS' for row in rows),
            'reused_existing_races': sum(row['reused_existing'] for row in rows),
            'newly_completed_races': sum(not row['reused_existing'] for row in rows),
            'races': rows, 'errors': errors, 'deferred': deferred,
            'storage_exhausted': exhausted}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--url', action='append', required=True)
    parser.add_argument('--model', choices=['specialists', 'local', 'openai'], default='specialists')
    args = parser.parse_args()
    report = run(args.out, list(dict.fromkeys(args.url)), model=args.model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report['errors'] or report['deferred']))


if __name__ == '__main__':
    sys.exit(main())
