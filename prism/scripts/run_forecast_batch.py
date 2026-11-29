"""Run a supplied list of official racecards in scheduled post-time order."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import re
import hashlib
import sqlite3
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_learning.local_feedback import read_feedback_context

from fetch_jra_racecard import fetch_for_forecast as fetch_jra, racecard_identity as jra_identity
from fetch_nar_racecard import fetch_for_forecast as fetch_nar, racecard_identity as nar_identity, VENUES

PANEL = Path(__file__).with_name('run_forecast_panel.mjs')


def target(url, *, previous_runners=()):
    host = urlsplit(url).hostname
    if host in {'jra.go.jp', 'www.jra.go.jp'}:
        date, _, venue, _, _, race = jra_identity(url)
        return f'{date}-JRA-{venue}-{race:02d}', lambda: fetch_jra(url, allow_unframed=True, previous_runners=previous_runners)
    if host == 'www.keiba.go.jp':
        date, venue, race = nar_identity(url)
        return f'{date.replace("-", "")}-NAR-{VENUES[venue][1]}-{race:02d}', lambda: fetch_nar(url)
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


def prepare(directory, url):
    race, fetch = target(url)
    race_dir = directory / race
    race_dir.mkdir(parents=True, exist_ok=True)
    numbered = race_dir / 'racecard.json'
    early = race_dir / 'declarations-racecard.json'
    if numbered.exists():
        card = read_json(numbered)
    else:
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
    folder = directory / card['race_id']
    version = 2 if update_from is None else update_from + 1
    path = folder / f'feedback-context-v{version}.json'
    if not path.exists():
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
        save_input(path, value)
    value = read_json(path)
    if (value.get('schema') != 'prism.local_feedback_context/v1' or value.get('current_race_id') != card['race_id']
            or value.get('racecard_source_sha256') != card['source_sha256']):
        raise ValueError('learning context identity or card source mismatch')
    return path


def run_panel(directory, card_path, model, update_from=None):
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
    errors, prepared = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = [(url, pool.submit(prepare, directory, url)) for url in urls]
        for url, future in pending:
            try:
                race, card = future.result()
                prepared.append((datetime.fromisoformat(card['off_at']), race, card))
            except (OSError, ValueError) as error:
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
            })
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
            errors.append({'race_id': race, 'error': str(error)})
    # Distinguish completed local-rule forecasts from independently executed API models.
    # Unknown legacy backends must never be counted as verified external inference.
    backend_counts = {}
    for row in rows:
        backend = row['model_backend']
        backend_counts[backend] = backend_counts.get(backend, 0) + 1
    return {'generated_at': datetime.now(timezone.utc).isoformat(), 'requested_urls': len(urls),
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
            'declarations': sum(row['phase'] == 'DECLARATIONS' for row in rows), 'races': rows, 'errors': errors}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--url', action='append', required=True)
    parser.add_argument('--model', choices=['specialists', 'local', 'openai'], default='specialists')
    args = parser.parse_args()
    report = run(args.out, list(dict.fromkeys(args.url)), model=args.model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report['errors']))


if __name__ == '__main__':
    sys.exit(main())
