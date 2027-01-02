"""Ordinary Python forecast routes keep BANEI separate without touching originals."""
from datetime import date, datetime
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import run_forecast_batch as batch
import run_race_day as day


def url(code, number=4):
    return ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
            f'k_babaCode={code}&k_raceDate=2030%2F11%2F14&k_raceNo={number}')


BANEI = '20301114-NAR-OBIHIRO-04'
ORDINARY = '20301114-NAR-KOCHI-04'


@pytest.mark.parametrize('model', ['specialists', 'local', 'openai'])
def test_banei_only_direct_batch_never_prepares_fetches_admits_or_models(tmp_path, monkeypatch, model):
    prepare = Mock(side_effect=AssertionError('BANEI reached ordinary prepare'))
    panel = Mock(side_effect=AssertionError('BANEI reached ordinary model'))
    admission = Mock(side_effect=AssertionError('BANEI mislabeled as capacity deferral'))
    monkeypatch.setattr(batch, 'prepare', prepare)
    monkeypatch.setattr(batch, 'run_panel', panel)
    monkeypatch.setattr(batch, 'require_forecast_storage', admission)
    directory = tmp_path / 'not-created'

    result = batch.run(directory, [url(3)], model=model)

    assert result['input_urls'] == 1 and result['requested_urls'] == 0
    assert result['errors'] == result['deferred'] == result['races'] == []
    assert result['newly_completed_races'] == result['reused_existing_races'] == 0
    assert result['finalized'] == result['external_model_races'] == result['local_specialist_races'] == 0
    assert result['separate_model_targets'] == [batch.banei_dispatch_record(BANEI, source=url(3), model=model)]
    assert not directory.exists()
    prepare.assert_not_called(); panel.assert_not_called(); admission.assert_not_called()


def test_direct_prepare_blocks_banei_before_mkdir_raw_or_capacity(tmp_path, monkeypatch):
    admission = Mock(side_effect=AssertionError('BANEI reached ordinary admission'))
    fetch = Mock(side_effect=AssertionError('BANEI raw acquired'))
    monkeypatch.setattr(batch, 'require_forecast_storage', admission)
    monkeypatch.setattr(batch, 'fetch_nar', fetch)

    with pytest.raises(batch.BaneiSeparateModelRequired) as separate:
        batch.prepare(tmp_path, url(3))

    assert separate.value.race_id == BANEI and list(tmp_path.iterdir()) == []
    admission.assert_not_called(); fetch.assert_not_called()


def test_duplicate_banei_urls_are_one_separate_target_without_ordinary_inputs(tmp_path, monkeypatch):
    prepare = Mock(side_effect=AssertionError('BANEI reached prepare'))
    monkeypatch.setattr(batch, 'prepare', prepare)

    result = batch.run(tmp_path, [url(3), url(3)])

    assert result['input_urls'] == result['separate_model_input_urls'] == 2
    assert result['requested_urls'] == 0 and len(result['separate_model_targets']) == 1
    assert result['separate_model_targets'][0]['race_id'] == BANEI
    prepare.assert_not_called()


@pytest.mark.parametrize('card', [
    {'race_id': BANEI, 'authority': 'NAR', 'course': {'surface': 'BANEI'}},
    {'race_id': '20301114-NAR-KOCHI-04', 'authority': 'NAR', 'course': {'surface': 'BANEI'}},
])
def test_stored_banei_card_cannot_bypass_direct_panel_boundary(tmp_path, monkeypatch, card):
    path = tmp_path / 'racecard.json'; original = json.dumps(card).encode(); path.write_bytes(original)
    cache = Mock(side_effect=AssertionError('BANEI reached completed-panel reuse'))
    model = Mock(side_effect=AssertionError('BANEI reached model subprocess'))
    monkeypatch.setattr(batch, '_completed_panel', cache)
    monkeypatch.setattr(batch.subprocess, 'run', model)

    with pytest.raises(batch.BaneiSeparateModelRequired):
        batch.run_panel(tmp_path, path, 'specialists')

    assert path.read_bytes() == original
    cache.assert_not_called(); model.assert_not_called()


def test_corrupt_jra_banei_surface_is_validation_error_not_a_banei_target(tmp_path, monkeypatch):
    path = tmp_path / 'racecard.json'
    path.write_text(json.dumps({'race_id': '20301114-JRA-TOKYO-11', 'authority': 'JRA',
                                'course': {'surface': 'BANEI'}}))
    model = Mock(side_effect=AssertionError('corrupt JRA reached model'))
    monkeypatch.setattr(batch.subprocess, 'run', model)

    with pytest.raises(ValueError, match='JRA racecard cannot use BANEI surface') as error:
        batch.run_panel(tmp_path, path, 'specialists')

    assert not isinstance(error.value, batch.BaneiSeparateModelRequired)
    model.assert_not_called()


def test_mismatched_jra_authority_in_banei_directory_remains_validation_error(tmp_path, monkeypatch):
    directory = tmp_path / BANEI; directory.mkdir()
    path = directory / 'racecard.json'
    path.write_text(json.dumps({'race_id': BANEI, 'authority': 'JRA', 'course': {'surface': 'DIRT'}}))
    model = Mock(side_effect=AssertionError('corrupt authority reached model'))
    monkeypatch.setattr(batch.subprocess, 'run', model)

    with pytest.raises(ValueError, match='BANEI racecard authority mismatch') as error:
        batch.run_panel(tmp_path, path, 'specialists')

    assert not isinstance(error.value, batch.BaneiSeparateModelRequired)
    model.assert_not_called()


@pytest.mark.parametrize('race', ['20301114-NAR-OBIHIROX-04', '20301114-JRA-OBIHIRO-04',
                                  'x20301114-NAR-OBIHIRO-04', '20301114-NAR-KOCHI-04'])
def test_separation_identity_is_exact_not_venue_substring(race):
    assert not batch.is_banei_race_id(race)


def test_mixed_batch_keeps_ordinary_capacity_state_and_counts_separate(tmp_path, monkeypatch):
    calls = []
    decision = {'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'free_bytes': 39_000_000,
                'required_free_bytes': 40_000_000, 'stage': 'prepare'}
    def prepare(directory, source):
        calls.append(source)
        raise batch.StorageAdmissionError(decision)
    monkeypatch.setattr(batch, 'prepare', prepare)

    result = batch.run(tmp_path, [url(3), url(31)], model='specialists')

    assert calls == [url(31)]
    assert result['input_urls'] == 2 and result['requested_urls'] == 1
    assert len(result['deferred']) == 1 and result['deferred'][0]['race_id'] == ORDINARY
    assert result['errors'] == [] and result['finalized'] == 0
    assert [r['race_id'] for r in result['separate_model_targets']] == [BANEI]


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        value = cls(2030, 11, 14, 9, tzinfo=day.JST)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)


def forecast(race, hour=15):
    return {'race_id': race, 'version': 2, 'off_at': f'2030-11-14T{hour:02d}:00:00+09:00',
            'metadata': {'phase': 'FINAL'}}


def setup_day(monkeypatch, tmp_path, *, off_hour=15):
    existing = {race: forecast(race, off_hour) for race in (BANEI, ORDINARY)}
    directories = [tmp_path / race for race in existing]
    for p in directories:p.mkdir()
    monkeypatch.setattr(day, 'datetime', Clock)
    monkeypatch.setattr(day, 'active_history', lambda *args: directories)
    monkeypatch.setattr(day, 'latest_edition', lambda p: existing[p.name])
    monkeypatch.setattr(day, 'official_jra_seeds', lambda *args: [])
    monkeypatch.setattr(day, 'discover_jra', lambda *args: ({}, []))
    monkeypatch.setattr(day, 'discover_nar', lambda *args: ({BANEI: url(3), ORDINARY: url(31)}, []))
    return existing


def test_scheduler_excludes_new_and_existing_banei_from_forecast_refresh_only(tmp_path, monkeypatch):
    setup_day(monkeypatch, tmp_path)
    new_race = '20301114-NAR-SAGA-04'
    monkeypatch.setattr(day, 'discover_nar', lambda *args: ({BANEI: url(3), ORDINARY: url(31), new_race: url(32)}, []))
    batch_call = Mock(return_value={'finalized': 0, 'declarations': 0, 'races': [], 'errors': []})
    refresh = Mock(side_effect=lambda history, directory, previous, source: {'race_id': directory.name, 'status': 'UNCHANGED'})
    monkeypatch.setattr(day, 'forecast_batch', batch_call)
    monkeypatch.setattr(day, 'refresh_one', refresh)

    result = day.run(tmp_path, [date(2030,11,14)], model='specialists', card_seeds=[],
                     result_seeds=[], mode='forecast', lookback=0)

    assert batch_call.call_args.args[1] == [url(32)]
    assert refresh.call_count == 1 and refresh.call_args.args[1].name == ORDINARY
    assert result['discovered_all'] == 3 and result['discovered'] == 2
    assert result['already_final'] == [ORDINARY]
    assert [r['race_id'] for r in result['separate_model_targets']] == [BANEI]
    assert result['errors'] == result['discovery_errors'] == []


def test_direct_refresh_of_banei_returns_separate_without_read_fetch_or_model(tmp_path, monkeypatch):
    directory = tmp_path / BANEI
    select = Mock(side_effect=AssertionError('BANEI refresh fetched raw'))
    panel = Mock(side_effect=AssertionError('BANEI refresh ran model'))
    monkeypatch.setattr(day, 'target', select); monkeypatch.setattr(day, 'run_panel', panel)

    result = day.refresh_one(tmp_path, directory, forecast(BANEI), url(3))

    assert result['status'] == 'BANEI_SEPARATE_MODEL_REQUIRED' and not directory.exists()
    select.assert_not_called(); panel.assert_not_called()


def test_generic_saved_banei_settlement_and_originals_remain_available(tmp_path, monkeypatch):
    originals = setup_day(monkeypatch, tmp_path, off_hour=8)
    marker = tmp_path / BANEI / 'retained-original.json'; marker.write_bytes(b'original bytes')
    monkeypatch.setattr(day, 'forecast_batch', Mock(return_value={'finalized': 0, 'declarations': 0, 'races': [], 'errors': []}))
    monkeypatch.setattr(day, 'saved_editions', lambda directory, **kwargs: [originals[directory.name]])
    monkeypatch.setattr(day, 'prior_result_urls', lambda *args, **kwargs: ({}, []))
    settlement = Mock(side_effect=lambda directory, values, result_url: {
        'settlements': [{'race_id': directory.name, 'status': 'SYNTHETIC_EXISTING_SETTLEMENT'}], 'errors': []})
    monkeypatch.setattr(day, 'settle_saved_versions', settlement)

    result = day.run(tmp_path, [date(2030,11,14)], model='specialists', card_seeds=[],
                     result_seeds=[], mode='all', lookback=0)

    assert {call.args[0].name for call in settlement.call_args_list} == {BANEI, ORDINARY}
    assert {row['race_id'] for row in result['settlements']} == {BANEI, ORDINARY}
    assert marker.read_bytes() == b'original bytes'
    assert result['errors'] == [] and result['updates'] == []
