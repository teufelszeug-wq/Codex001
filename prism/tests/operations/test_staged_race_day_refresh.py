"""Synthetic next-day restart regressions; no live forecasts are produced."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from run_race_day import _card_for_forecast, _feedback_paths, refresh_one
from run_forecast_batch import prepare_feedback_context, read_saved_feedback_context

NOW = datetime(2030, 11, 29, 6, tzinfo=timezone.utc)


class DayClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False) + '\n', encoding='utf-8')


@pytest.mark.parametrize('same_source_bytes', [False, True])
def test_next_day_refresh_preserves_staged_card_and_context_and_binds_settlement_input(tmp_path, same_source_bytes):
    race = '20301129-JRA-TOKYO-12'
    directory = tmp_path / race
    directory.mkdir()
    horse = {'horse_no': 1, 'frame_no': 1, 'horse_name': '合成馬', 'jockey_name': '合成騎手', 'status': 'DECLARED', 'win_odds': 5}
    staged = {'race_id': race, 'authority': 'JRA', 'race_date': '2030-11-29', 'venue': '東京',
              'off_at': '2030-11-29T15:40:00+09:00', 'captured_at': '2030-11-28T06:00:00+00:00',
              'source_sha256': 'a' * 64, 'runners': [horse]}
    write(directory / 'racecard.json', staged)
    write(directory / 'racecard-v3.json', staged)
    previous = {'race_id': race, 'version': 2, 'runners': [horse], 'off_at': staged['off_at'],
                'metadata': {'model_backend': 'local_program', 'source_sha256': staged['source_sha256'],
                             'captured_at': staged['captured_at'], 'win_odds': {'1': 5}}}
    old_context = {'schema': 'prism.local_feedback_context/v1', 'current_race_id': race,
                   'racecard_source_sha256': staged['source_sha256'], 'source_database_sha256': 'c' * 64,
                   'as_of': '2030-11-28T06:00:00+00:00', 'reviews': [], 'validated_calibration_candidates': []}
    zipped = directory / 'feedback-context-v3.json.gz'
    zipped.write_bytes(gzip.compress(json.dumps(old_context).encode(), mtime=0))
    originals = {path: path.read_bytes() for path in (directory / 'racecard-v3.json', zipped)}
    (tmp_path / 'learning.sqlite').write_bytes(b'synthetic database fixture; reader is stubbed')
    fresh = {**deepcopy(staged), 'captured_at': NOW.isoformat(),
             'source_sha256': 'a' * 64 if same_source_bytes else 'b' * 64,
             'runners': [{**horse, 'win_odds': 5 if same_source_bytes else 6}]}
    track = {'status': 'PARTIAL', 'cushion': {'status': 'AVAILABLE',
             'measured_at': '2030-11-29T07:00:00+09:00', 'turf_value': 9.5}}
    fresh['official_track_observations'] = track
    forecast = {}
    def predict(history, card_path, model, update_from):
        current = json.loads(card_path.read_text())
        assert card_path != directory / 'racecard-v3.json'
        assert current == fresh
        context_path = prepare_feedback_context(history, card_path, update_from)
        assert context_path != zipped
        _, context = read_saved_feedback_context(context_path)
        assert context['racecard_source_sha256'] == fresh['source_sha256']
        assert context['as_of'] == NOW.isoformat()
        forecast.update(race_id=race, version=3, metadata={
            'source_sha256': fresh['source_sha256'], 'captured_at': fresh['captured_at']})
        write(directory / 'v3.json', forecast)
        return {'version': 3, 'saved_at': NOW.isoformat(), 'changes': {}}
    context = {'schema': 'prism.local_feedback_context/v1', 'current_race_id': race,
               'as_of': NOW.isoformat(), 'reviews': [], 'validated_calibration_candidates': []}
    with patch('run_race_day.datetime', DayClock), patch('run_forecast_batch.datetime', DayClock), \
         patch('run_race_day.target', return_value=(race, lambda: deepcopy(fresh))) as fetch, \
         patch('run_race_day.verify_racecard_source', return_value=True), \
         patch('run_race_day.fetch_track_observations', return_value=track), \
         patch('run_race_day.run_panel', side_effect=predict), \
         patch('run_race_day.validate_panel_output'), \
         patch('run_forecast_batch.read_feedback_context', return_value=context):
        assert refresh_one(tmp_path, directory, previous, 'synthetic-url')['status'] == 'UPDATED'
    assert fetch.call_args.kwargs['raw_dir'] == directory / 'official-sources'
    assert all(path.read_bytes() == before for path, before in originals.items())
    # This is the actual selector used by settlement and feedback ingestion.
    selected = _card_for_forecast(directory, forecast)
    assert json.loads(selected.read_text()) == fresh
    assert selected != directory / 'racecard-v3.json'
    with pytest.raises(ValueError, match='exact racecard source'):
        _card_for_forecast(directory, {**forecast, 'metadata': {'source_sha256': 'f' * 64}})


def test_existing_unproven_refresh_is_rejected_before_any_model_execution(tmp_path):
    race = '20301129-JRA-TOKYO-12'
    directory = tmp_path / race
    directory.mkdir()
    card = {'authority': 'JRA', 'race_id': race, 'captured_at': NOW.isoformat()}
    write(directory / 'racecard-v3.json', card)
    before = (directory / 'racecard-v3.json').read_bytes()
    with patch('run_race_day.datetime', DayClock), patch('run_race_day.run_panel') as model:
        with pytest.raises(ValueError, match='raw source or capture metadata missing'):
            refresh_one(tmp_path, directory, {'version': 2}, 'synthetic-url')
    model.assert_not_called()
    assert (directory / 'racecard-v3.json').read_bytes() == before


def test_feedback_restore_rejects_staged_card_even_when_receipt_points_to_it(tmp_path):
    race = '20301129-JRA-TOKYO-12'
    directory = tmp_path / race
    directory.mkdir()
    staged = {'race_id': race, 'source_sha256': 'a' * 64, 'captured_at': '2030-11-28T06:00:00+00:00'}
    fresh = {**staged, 'source_sha256': 'b' * 64, 'captured_at': NOW.isoformat()}
    forecast = {'race_id': race, 'version': 3, 'content_sha256': 'c' * 64,
                'metadata': {'source_sha256': fresh['source_sha256'], 'captured_at': fresh['captured_at']}}
    result = {'race_id': race, 'source_sha256': 'd' * 64}
    settlement = {'race_id': race, 'forecast_sha256': forecast['content_sha256'],
                  'official_result_source_sha256': result['source_sha256']}
    write(directory / 'racecard-v3.json', staged)
    current = directory / ('racecard-v3-source-' + fresh['source_sha256'] + '-synthetic.json')
    write(current, fresh)
    write(directory / 'v3.json', forecast)
    write(directory / 'official-result.json', result)
    write(directory / 'settlement.json', settlement)
    receipt = {'forecast_sha256': forecast['content_sha256'], 'result_source_sha256': result['source_sha256'],
               'result_file': 'official-result.json', 'settlement_file': 'settlement.json', 'card_file': 'racecard-v3.json'}
    with pytest.raises(ValueError, match='does not match the saved forecast source'):
        _feedback_paths(directory, receipt)
    assert _feedback_paths(directory, {**receipt, 'card_file': current.name})[3] == fresh
