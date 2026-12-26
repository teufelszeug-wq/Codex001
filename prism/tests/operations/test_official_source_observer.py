"""Bounded observation of synthetic official selections; no model/DB/network work."""
from copy import deepcopy
from datetime import date, datetime, timezone
import errno
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_nar_racecard as nar
import fetch_official_result as result_source
import observe_official_sources as observer
import run_race_day


NOW = datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 12)
RACE = '20261212-NAR-KOCHI-11'
OTHER = '20261212-NAR-KOCHI-12'
URL = 'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_raceDate=2026%2F12%2F12&k_raceNo=11&k_babaCode=31'


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False) + '\n')


def card_at(folder, race=RACE, *, going=None, captured=None, label='baseline'):
    captured = captured or datetime(2026, 12, 11, 0, 14, tzinfo=timezone.utc)
    url = URL.replace('k_raceNo=11', 'k_raceNo=' + race[-2:].lstrip('0'))
    body = ('SYNTHETIC source ' + label).encode()
    source = nar._capture_forecast_source(folder, url, url, body, captured)
    return {'race_id': race, 'authority': 'NAR', 'source_verified': True,
            'official_url': url, 'captured_at': captured.isoformat(),
            'source_sha256': sha256(body).hexdigest(), **source,
            'off_at': '2026-12-12T20:20:00+09:00', 'track_condition': going,
            'runners': [{'horse_no': 1, 'horse_name': '架空観測馬', 'status': 'DECLARED',
                         'jockey_name': '架空騎手', 'win_odds': 5, 'body_weight': None}]}


def edition(card, version, *, phase=None):
    return {'race_id': card['race_id'], 'version': version, 'runners': card['runners'],
            'saved_at': '2026-12-11T01:00:00+00:00' if version == 2 else '2026-12-12T01:00:00+00:00',
            'off_at': card['off_at'], 'metadata': {
                'phase': phase or ('FINAL' if version == 2 else 'UPDATE'),
                'source_sha256': card['source_sha256'], 'captured_at': card['captured_at'],
                'track_condition': card['track_condition'], 'win_odds': {'1': 5},
                'body_weights': {'1': None}, 'entry_status': card['runners']}}


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setattr(observer, 'datetime', Clock)
    monkeypatch.setattr(run_race_day, 'datetime', Clock)
    monkeypatch.setattr(nar, 'datetime', Clock)
    history = tmp_path / 'canonical'
    history.mkdir()
    (history / '.race-day.lock').write_bytes(b'SYNTHETIC retained lock\n')
    folder = history / RACE
    folder.mkdir()
    initial = card_at(folder / 'official-sources')
    write(folder / 'racecard.json', initial)
    write(folder / 'v2.json', edition(initial, 2))
    return history, folder, tmp_path / 'observations', initial


def observe(saved, cards=(), results=(), **kwargs):
    history, _, out, _ = saved
    return observer.observe(history, out, list(cards), list(results), operation_date=DAY,
                            reserve=20_000_000, now=NOW,
                            free_probe=kwargs.pop('free_probe', lambda _: 50_000_000), **kwargs)


def network_card(monkeypatch, fresh):
    """Keep target identity validation real; replace only its live fetch closure."""
    target = observer.target
    calls = []
    def selected(url, **kwargs):
        identity, _ = target(url, **kwargs)
        if kwargs.get('raw_dir') is None:
            return identity, lambda: pytest.fail('baseline must not fetch')
        def fetch():
            calls.append((url, kwargs))
            return fresh(Path(kwargs['raw_dir']))
        return identity, fetch
    monkeypatch.setattr(observer, 'target', selected)
    return calls


def test_latest_v3_capture_is_baseline_and_original_heavy_change_is_not_repeated(saved, monkeypatch):
    history, folder, _, original = saved
    latest = card_at(folder / 'official-sources', going='重',
                     captured=datetime(2026, 12, 12, 0, 14, tzinfo=timezone.utc), label='executed UPDATE')
    write(folder / 'racecard-v3.json', latest)
    write(folder / 'v3.json', edition(latest, 3))
    before = {p: p.read_bytes() for p in folder.rglob('*') if p.is_file()}
    calls = network_card(monkeypatch, lambda raw: card_at(raw, going='重', captured=NOW, label='fresh same heavy'))
    report = observe(saved, cards=[RACE])
    row = report['rows'][0]
    assert row['status'] == 'NO_MATERIAL_CHANGE' and row['baseline_version'] == 3
    assert row['baseline_source_sha256'] == latest['source_sha256'] != original['source_sha256']
    assert row['pending_version'] is None and len(calls) == 1
    assert json.loads(__import__('gzip').decompress(Path(row['gzip_path']).read_bytes()))['track_condition'] == '重'
    assert all(p.read_bytes() == value for p, value in before.items())
    assert report['new_model_execution_ids'] == report['new_forecasts'] == 0


def test_unexecuted_staged_card_does_not_replace_saved_final_baseline(saved, monkeypatch):
    _, folder, _, original = saved
    staged = card_at(folder / 'official-sources', going='重', captured=NOW, label='staged only')
    write(folder / 'racecard-v3.json', staged)
    before = (folder / 'racecard-v3.json').read_bytes()
    network_card(monkeypatch, lambda raw: card_at(raw, going='重', captured=NOW, label='new fresh heavy'))
    report = observe(saved, cards=[RACE])
    row = report['rows'][0]
    assert row['status'] == 'MATERIAL_CHANGE_STAGED_ONLY' and row['baseline_version'] == 2
    assert row['baseline_source_sha256'] == original['source_sha256'] and row['pending_version'] == 3
    assert not (folder / 'v3.json').exists() and (folder / 'racecard-v3.json').read_bytes() == before


def test_capacity_defers_before_live_fetch_or_per_race_directory(saved, monkeypatch):
    calls = network_card(monkeypatch, lambda raw: pytest.fail('capacity must be checked before HTTP'))
    required = 20_000_000 + observer.MAX_RAW_BYTES + observer.CARD_GZIP_LIMIT + observer.RECEIPT_ALLOWANCE
    report = observe(saved, cards=[RACE], free_probe=lambda _: required - 1)
    assert report['rows'][0]['status'] == 'NOT_FETCHED_CAPACITY_BUDGET'
    assert report['source_fetch_calls'] == 0 and calls == []
    assert not (saved[2] / ('card-' + RACE)).exists()
    assert report['status'] == 'INCOMPLETE'


def test_post_capture_output_budget_defer_retains_verified_raw(saved, monkeypatch):
    network_card(monkeypatch, lambda raw: card_at(raw, going='重', captured=NOW, label='captured before output defer'))
    levels = iter([50_000_000, 20_500_000, 20_500_000])
    report = observe(saved, cards=[RACE], free_probe=lambda _: next(levels))
    row = report['rows'][0]
    assert row['status'] == 'CAPTURED_OUTPUT_DEFERRED_CAPACITY' and row['raw_capture_retained']
    assert len(row['retained_raw_files']) == 2 and report['source_fetch_calls'] == 1
    assert not (saved[2] / ('card-' + RACE) / 'card.json.gz').exists()
    assert all(Path(x['path']).is_file() for x in row['retained_raw_files'])


def test_parse_failure_keeps_raw_without_claiming_no_change(saved, monkeypatch):
    def unavailable(raw):
        card_at(raw, captured=NOW, label='retained before synthetic markup failure')
        raise ValueError('SYNTHETIC unrecognized markup')
    network_card(monkeypatch, unavailable)
    report = observe(saved, cards=[RACE])
    row = report['rows'][0]
    assert row['status'] == 'SOURCE_OR_PARSE_UNAVAILABLE'
    assert len(row['retained_raw_files']) == 2 and report['status'] == 'INCOMPLETE'
    assert 'gzip_path' not in row and row['status'] not in observer.GOOD


def pending_fetch(monkeypatch, *, corrupt=False):
    calls = []
    def fetch(url, *, raw_dir):
        calls.append(url)
        raw = '<p>ご指定のレース成績の情報がありません</p>'.encode()
        snapshot = result_source._source_snapshot(raw_dir, RACE, url, url, raw, NOW.isoformat(), 'utf-8-sig')
        if corrupt:
            Path(snapshot['raw_path']).write_bytes(b'SYNTHETIC tampered pending evidence')
        raise observer.OfficialResultPending(RACE, snapshot)
    monkeypatch.setattr(observer, 'fetch_result', fetch)
    return calls


def test_fresh_pending_can_be_verified_when_old_baseline_raw_is_unavailable(saved, monkeypatch):
    _, _, _, old = saved
    Path(old['raw_source_path']).unlink()
    calls = pending_fetch(monkeypatch)
    report = observe(saved, results=[RACE])
    row = report['rows'][0]
    assert row['baseline_raw_capture_status'] == 'UNVERIFIED'
    assert row['status'] == 'PENDING_OFFICIAL_RESULT' and len(calls) == 1
    assert report['status'] == 'EXECUTED' and report['new_settlements'] == report['new_reviews'] == 0
    assert len(row['retained_raw_files']) == 2
    assert not Path(old['raw_source_path']).exists(), 'fresh evidence must not repair old capture'


def test_invalid_pending_capture_is_unverified_not_successful_pending(saved, monkeypatch):
    pending_fetch(monkeypatch, corrupt=True)
    report = observe(saved, results=[RACE])
    assert report['rows'][0]['status'] == 'PENDING_SOURCE_UNVERIFIED'
    assert report['status'] == 'INCOMPLETE' and 'PENDING_OFFICIAL_RESULT' not in report['counts']


def test_stricter_result_response_bound_allows_small_pending_without_lowering_reserve(saved, monkeypatch):
    history, _, out, _ = saved
    calls = []
    def bounded(url, *, raw_dir, max_source_bytes):
        calls.append(max_source_bytes)
        body = '<p>ご指定のレース成績の情報がありません</p>'.encode()
        assert len(body) < max_source_bytes
        snapshot = result_source._source_snapshot(raw_dir, RACE, url, url, body, NOW.isoformat(), 'utf-8-sig')
        raise observer.OfficialResultPending(RACE, snapshot)
    monkeypatch.setattr(observer, 'fetch_result', bounded)
    default = observe(saved, results=[RACE], free_probe=lambda _: 22_000_000)
    assert default['counts'] == {'NOT_FETCHED_CAPACITY_BUDGET': 1} and calls == []
    report = observer.observe(history, out.with_name('bounded-results'), [], [RACE],
        operation_date=DAY, reserve=20_000_000, now=NOW, free_probe=lambda _: 22_000_000,
        result_max_source_bytes=1_000_000)
    assert report['reserve_bytes'] == default['reserve_bytes'] == 20_000_000
    assert report['maximum_result_raw_bytes_per_fetch'] == 1_000_000
    assert report['counts'] == {'PENDING_OFFICIAL_RESULT': 1} and calls == [1_000_000]
    assert report['rows'][0]['raw_source_byte_limit'] == 1_000_000
    assert report['new_model_execution_ids'] == report['new_settlements'] == 0


@pytest.mark.parametrize('limit', [True, 0, -1, 3_000_001, 1.5, '1000000'])
def test_result_response_limit_rejects_invalid_values_before_output(saved, limit):
    with pytest.raises(ValueError, match='result source byte limit'):
        observe(saved, results=[RACE], result_max_source_bytes=limit)
    assert not saved[2].exists()


def test_ready_result_is_saved_without_opening_database_or_settling(saved, monkeypatch):
    history, _, _, _ = saved
    db = history / 'learning.sqlite'; db.write_bytes(b'SYNTHETIC DB sentinel, never opened by observation')
    def no_database(*args, **kwargs):
        pytest.fail('observation must not connect to a database')
    monkeypatch.setattr(sqlite3, 'connect', no_database)
    def ready(url, *, raw_dir):
        snapshot = result_source._source_snapshot(raw_dir, RACE, url, url, b'SYNTHETIC result bytes', NOW.isoformat(), 'utf-8-sig')
        return {'race_id': RACE, 'source_sha256': snapshot['sha256'],
                'observed_at': NOW.isoformat(), 'source_snapshot': snapshot}
    monkeypatch.setattr(observer, 'fetch_result', ready)
    monkeypatch.setattr(observer, 'verify_saved_source', lambda value, folder, card: bool(value['source_snapshot']))
    before = db.read_bytes()
    report = observe(saved, results=[RACE])
    row = report['rows'][0]
    assert row['status'] == 'RESULT_READY_SETTLEMENT_NOT_INVOKED' and Path(row['gzip_path']).is_file()
    assert report['new_settlements'] == report['new_reviews'] == report['new_model_execution_ids'] == 0
    assert db.read_bytes() == before and not any(history.rglob('settlement*.json'))


def test_ENOSPC_preserves_capture_and_stops_later_source_requests(saved, monkeypatch):
    history, _, _, _ = saved
    other = history / OTHER; other.mkdir()
    card = card_at(other / 'official-sources', OTHER)
    write(other / 'racecard.json', card); write(other / 'v2.json', edition(card, 2))
    calls = network_card(monkeypatch, lambda raw: card_at(raw, going='重', captured=NOW, label='before ENOSPC'))
    normal_write = observer._write
    def full(path, data):
        if Path(path).name == 'card.json.gz':
            Path(path).write_bytes(b'SYNTHETIC partial gzip')
            raise OSError(errno.ENOSPC, 'SYNTHETIC no space')
        normal_write(path, data)
    monkeypatch.setattr(observer, '_write', full)
    report = observe(saved, cards=[RACE, OTHER])
    first, second = report['rows']
    assert first['status'] == 'NOT_COMPLETED_ENOSPC' and first['partial_work_may_exist']
    assert second['status'] == 'NOT_FETCHED_CAPACITY_BUDGET' and second['stopped_after_ENOSPC']
    assert len(calls) == 1 and report['source_fetch_calls'] == 1
    assert (saved[2] / ('card-' + RACE) / 'card.json.gz').read_bytes() == b'SYNTHETIC partial gzip'
    assert not (saved[2] / ('card-' + OTHER)).exists()


def test_date_mismatch_and_target_limit_fail_before_output(saved):
    history, _, out, _ = saved
    with pytest.raises(ValueError, match='actual JST'):
        observer.observe(history, out, [RACE], [], operation_date=date(2026, 12, 11), reserve=20_000_000, now=NOW)
    with pytest.raises(ValueError, match='too many'):
        observe(saved, cards=[RACE] * 33)
    assert not out.exists()


@pytest.mark.parametrize('invalid', ['../../outside', '20261212-NAR-KOCHI-11/../../x'])
def test_unsafe_target_cannot_read_or_create_paths(saved, invalid):
    with pytest.raises(ValueError, match='invalid saved race'):
        observe(saved, cards=[invalid])
    assert not saved[2].exists()


def test_existing_lock_prevents_competing_observer_without_output(saved):
    history, _, out, _ = saved
    path = history / '.race-day.lock'; before = path.read_bytes()
    with path.open('rb') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            observe(saved, cards=[RACE])
    assert path.read_bytes() == before and not out.exists()


def test_output_must_be_unused_separate_and_not_a_symlink(tmp_path):
    source = tmp_path / 'source'; source.mkdir()
    with pytest.raises(ValueError, match='separate'):
        observer.validate_output(source / 'new-observations', {'source_root': str(source)})
    existing = tmp_path / 'existing'; existing.mkdir()
    with pytest.raises(ValueError, match='unused'):
        observer.validate_output(existing, {'source_root': str(source)})
    link = tmp_path / 'linked'; link.symlink_to(existing, target_is_directory=True)
    with pytest.raises(ValueError, match='non-symlink'):
        observer.validate_output(link / 'new-observations', {'source_root': str(source)})


def test_main_uses_explicit_symlink_config_over_stale_environment_and_compact_stdout(tmp_path, monkeypatch, capsys):
    real = tmp_path / 'private' / 'operations.json'; real.parent.mkdir()
    write(real, {'schema': 'prism.operations_config/v1', 'storage_policy': {'reserve_bytes': 20_000_000}})
    explicit = tmp_path / 'operations.json'; explicit.symlink_to(real)
    stale = tmp_path / 'stale.json'; write(stale, {'schema': 'wrong'})
    monkeypatch.setenv('PRISM_OPERATIONS_CONFIG', str(stale))
    history = tmp_path / 'history'; history.mkdir()
    source = tmp_path / 'source'; source.mkdir()
    out = tmp_path / 'observations'; captured = {}
    def preflight(config, selected, **kwargs):
        captured.update(selected=selected, dates=kwargs['dates'], mode=kwargs['mode'])
        return {'preflight': {'readiness': 'READY'}, 'paths': {'history': str(history), 'source_root': str(source)},
                'source': {'head': 'a' * 40}, 'observed_at': NOW.isoformat()}
    def observed(history_arg, output, races, results, **kwargs):
        captured.update(history=history_arg, output=output, reserve=kwargs['reserve'], context=kwargs['execution_context'],
                        result_limit=kwargs['result_max_source_bytes'])
        return {'schema': 'prism.official_observation/v1', 'status': 'EXECUTED', 'counts': {}, 'source_fetch_calls': 0,
                'private_payload': {'official_url': 'https://example.invalid/private-detail', 'card': 'SYNTHETIC full card'}}
    monkeypatch.setattr(observer, 'preflight', preflight)
    monkeypatch.setattr(observer, 'observe', observed)
    monkeypatch.setattr(sys, 'argv', ['observe_official_sources.py', '--config', str(explicit), '--date', str(DAY), '--out', str(out), '--race-id', RACE,
                                    '--result-max-source-bytes', '1000000'])
    assert observer.main() == 0
    summary = json.loads(capsys.readouterr().out)
    assert captured['selected'] == real.resolve() and captured['context']['config_path'] == str(real.resolve())
    assert captured['dates'] == [str(DAY)] and captured['reserve'] == 20_000_000
    assert captured['result_limit'] == 1_000_000
    assert summary['new_model_execution_ids'] == summary['new_settlements'] == 0
    assert 'private_payload' not in summary and 'official_url' not in json.dumps(summary)
