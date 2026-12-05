"""Synthetic round trips; none of these forecasts are live race predictions."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from unittest.mock import patch
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from fetch_official_result import fetch, parse_jra, result_record, verify_saved_source
from fetch_jra_racecard import racecard_identity as jra_identity
from lxml import html
from run_race_day import (export_history, refresh_one, require_settlement_checkpoint, restore_history,
                          saved_editions, settle_one, settle_saved_versions, _saved_results, _select_saved_result)

RACE = '20261108-JRA-FUKUSHIMA-11'
URL = 'https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1003202603021120261108/0A'
SOURCE = '''<div class="race_header"><div class="date">2026年11月8日（日曜） 3回福島2日</div><img alt="11レース"></div>
<table><thead><tr><th class="place">着順</th><th class="horse">馬名</th></tr></thead><tbody>
<tr><td class="place">1</td><td class="num">2</td><td class="horse">架空馬甲</td></tr>
<tr><td class="place">2</td><td class="num">4</td><td class="horse">架空馬乙</td></tr>
</tbody></table><div class="refund_unit"><ul><li><dl><dt>単勝</dt><dd>
<div class="line"><div class="num">2</div><div class="yen">260円</div></div>
</dd></dl></li></ul></div>'''


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def source_bytes(source=SOURCE):
    return URL, source.encode('utf-8'), source


def originals(history):
    directory = history / RACE
    directory.mkdir(parents=True)
    runners = [{'horse_no': number, 'frame_no': number // 2, 'horse_name': name,
                'status': 'DECLARED', 'jockey_name': f'架空騎手{number}'}
               for number, name in [(2, '架空馬甲'), (4, '架空馬乙')]]
    card = {'race_id': RACE, 'authority': 'JRA', 'venue': '福島', 'race_date': '2026-11-08',
            'course': {'surface': 'TURF', 'distance_m': 2000}, 'runners': runners,
            'off_at': '2026-11-08T15:40:00+09:00', 'captured_at': '2026-11-07T09:00:00+09:00'}
    write_json(directory / 'racecard.json', card)
    forecasts = []
    for version, top in [(2, 2), (3, 4)]:
        record = {'forecaster_id': 'SYNTHETIC-RULES', 'display_name': '合成試験枠',
                  'execution_id': f'synthetic-v{version}', 'execution': {'provider': 'local_rules'},
                  'independent_execution': False, 'mode': 'local_rule_calculation',
                  'picks': [{'horse_no': top, 'mark': '◎'}],
                  'diagnoses': [{**horse, 'score': 80, 'reason': '合成試験入力'} for horse in runners],
                  'tickets': [{'type': 'WIN', 'horse_nos': [top], 'stake_yen': 100}], 'skip_reason': None}
        forecast = {'schema': 'prism.forecast_history/v1', 'race_id': RACE,
                    'race_name': '合成試験レース', 'off_at': card['off_at'], 'runners': runners,
                    'records': [record], 'saved_at': f'2026-11-0{5 + version}T10:00:00+09:00',
                    'source_refs': [URL], 'version': version, 'status': 'EDITORIAL_PROVISIONAL',
                    'metadata': {'phase': 'FINAL' if version == 2 else 'UPDATE',
                                 'model_backend': 'local_rules', 'entry_status': runners}}
        if forecasts:
            forecast['previous_sha256'] = forecasts[-1]['content_sha256']
        forecast['content_sha256'] = sha256(json.dumps(forecast, ensure_ascii=False,
                                                       separators=(',', ':')).encode()).hexdigest()
        write_json(directory / f'v{version}.json', forecast)
        forecasts.append(forecast)
    return directory, forecasts


def test_versions_retries_and_official_corrections_preserve_each_original(tmp_path):
    directory, forecasts = originals(tmp_path / 'history')
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        first = settle_saved_versions(directory, forecasts, URL)
    assert not first['errors']
    assert [row['version'] for row in first['settlements']] == [2, 3]
    assert len({row['settlement_file'] for row in first['settlements']}) == 2
    original_bytes = {path: path.read_bytes() for path in directory.glob('*.json')}
    assert all(row['feedback_created'] for row in first['settlements'])
    for row, paid in zip(first['settlements'], [260, 0], strict=True):
        settlement = json.loads((directory / row['settlement_file']).read_text())
        assert settlement['summary'][0]['payout_yen'] == paid
        assert settlement['raw_source_verified'] is True
        assert settlement['actual_result_publication_time'] is None
    # Re-fetching identical official bytes changes the observation record only.
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        retry = settle_saved_versions(directory, forecasts, URL, refresh_result=True)
    assert not retry['errors']
    assert all(row['feedback_created'] is False for row in retry['settlements'])
    assert all(path.read_bytes() == data for path, data in original_bytes.items())
    correction = SOURCE.replace('260円', '280円')
    with patch('fetch_official_result.read_jra', return_value=source_bytes(correction)):
        revised = settle_saved_versions(directory, forecasts, URL, refresh_result=True)
    assert not revised['errors']
    assert all(row['feedback_created'] is True for row in revised['settlements'])
    assert len(_saved_results(directory)) == 2
    assert len(list(directory.glob('settlement-v*.json'))) == 4
    assert len(list(directory.glob('post-race-review-v*.json'))) == 4
    assert len(list(directory.glob('learning-feedback-v*.json'))) == 4
    assert all(path.read_bytes() == data for path, data in original_bytes.items())
    with sqlite3.connect(directory.parent / 'learning.sqlite') as con:
        assert con.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 4


def test_portable_zip_rebuilds_learning_without_rewriting_json_paths(tmp_path):
    history = tmp_path / 'history'
    directory, forecasts = originals(history)
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        rows = settle_saved_versions(directory, forecasts, URL)
    assert not rows['errors']
    archive = tmp_path / 'originals.zip'
    export_history(history, archive, {'fixture': 'synthetic-version-round-trip'})
    with ZipFile(archive) as package:
        assert any('/official-sources/' in name and name.endswith('.html') for name in package.namelist())
        assert any('/official-sources/' in name and name.endswith('.json') for name in package.namelist())
    all_originals = {path.name: path.read_bytes() for path in directory.glob('*.json')}
    # Exercise portability, not fallback to still-accessible absolute paths.
    shutil.rmtree(history)
    restored = tmp_path / 'restored'
    restored.mkdir()
    restore_history(restored, archive)
    restored_race = restored / RACE
    assert all((restored_race / name).read_bytes() == data for name, data in all_originals.items())
    for path in restored_race.glob('official-result-*.json'):
        result = json.loads(path.read_text())
        if result.get('schema') == 'prism.official_result/v1':
            assert verify_saved_source(result, restored_race)
    # A second restoration cannot append a second feedback event.
    restore_history(restored, archive)
    with sqlite3.connect(restored / 'learning.sqlite') as con:
        assert con.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 2
    with patch('run_race_day.fetch_result', side_effect=AssertionError('must use retained result')):
        repeated = settle_saved_versions(restored_race, forecasts, None)
    assert not repeated['errors']
    assert all(row['feedback_created'] is False for row in repeated['settlements'])


def test_restore_validates_official_raw_before_any_settlement_exists(tmp_path):
    history = tmp_path / 'history'
    directory, _ = originals(history)
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        result = fetch(URL, raw_dir=directory / 'official-sources')
    digest = result['source_sha256']
    write_json(directory / f'official-result-{digest}.json', result)
    archive = tmp_path / 'tampered.zip'
    with ZipFile(archive, 'w') as package:
        package.write(directory / f'official-result-{digest}.json', f'{RACE}/official-result-{digest}.json')
        package.writestr(f'{RACE}/official-result-source-{digest}.html', b'altered source')
        package.write(Path(result['source_snapshot']['metadata_path']), f'{RACE}/official-result-source-{digest}.json')
    shutil.rmtree(history)
    restored = tmp_path / 'restored'
    restored.mkdir()
    with pytest.raises(ValueError, match='raw source bytes changed'):
        restore_history(restored, archive)
    assert not (restored / 'learning.sqlite').exists()


def test_legacy_canonical_result_and_settlement_are_read_without_overwrite(tmp_path):
    directory, forecasts = originals(tmp_path / 'history')
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        result = fetch(URL)
    # A historical canonical original has no evidence for what this old
    # published_at field meant; do not relabel it as actual publication time.
    for field in ('published_at_basis', 'observed_at', 'actual_publication_time'):
        result.pop(field)
    write_json(directory / 'official-result.json', result)
    first = settle_one(directory, forecasts[0], None)
    settlement = directory / first['settlement_file']
    evidence = json.loads(settlement.read_text())
    assert evidence['raw_source_verified'] is False
    assert evidence['result_time_basis'] == 'LEGACY_UNSPECIFIED'
    assert evidence['actual_result_publication_time'] is None
    legacy = directory / 'settlement.json'
    legacy.write_bytes(settlement.read_bytes())
    settlement.unlink()
    canonical_bytes = (directory / 'official-result.json').read_bytes(), legacy.read_bytes()
    assert settle_one(directory, forecasts[0], None)['feedback_created'] is False
    assert settle_one(directory, forecasts[1], None)['feedback_created'] is True
    assert ((directory / 'official-result.json').read_bytes(), legacy.read_bytes()) == canonical_bytes


def test_result_reparse_is_required_by_settlement_cli(tmp_path):
    directory, forecasts = originals(tmp_path / 'history')
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        result = fetch(URL, raw_dir=directory / 'official-sources')
    result['payouts'][0]['payout_per_100_yen'] = 999  # Hash still matches raw, normalized payout does not.
    path = directory / 'tampered-result.json'
    write_json(path, result)
    out = directory / 'forbidden-settlement.json'
    check = subprocess.run(['node', str(Path(__file__).resolve().parents[2] / 'scripts' / 'settle_forecast.mjs'),
                            '--forecast', str(directory / 'v2.json'), '--result', str(path), '--out', str(out)],
                           capture_output=True, text=True, check=False)
    assert check.returncode != 0
    assert 'captured raw source' in check.stderr
    assert not out.exists()


def test_legacy_alias_of_same_source_deduplicates_but_conflicting_payouts_fail(tmp_path):
    directory, forecasts = originals(tmp_path / 'history')
    with patch('fetch_official_result.read_jra', return_value=source_bytes()):
        first = settle_one(directory, forecasts[0], URL)
    result_path = directory / first['result_file']
    legacy = json.loads(result_path.read_text())
    for field in ('source_snapshot', 'observed_at', 'published_at_basis', 'actual_publication_time'):
        legacy.pop(field)
    legacy['published_at'] = '2026-11-09T08:00:00+09:00'
    alias = directory / 'official-result.json'
    write_json(alias, legacy)
    before = {path: path.read_bytes() for path in (result_path, alias)}
    assert settle_one(directory, forecasts[0], None)['feedback_created'] is False
    assert all(path.read_bytes() == data for path, data in before.items())
    legacy['payouts'][0]['payout_per_100_yen'] += 100
    write_json(alias, legacy)
    with pytest.raises(ValueError, match='conflicting originals'):
        settle_one(directory, forecasts[0], None)


def test_saved_version_selection_and_exact_jc_gate(tmp_path):
    directory, forecasts = originals(tmp_path / 'history')
    assert [f['version'] for f in saved_editions(directory)] == [3]
    assert [f['version'] for f in saved_editions(directory, all_saved_versions=True)] == [2, 3]
    assert [f['version'] for f in saved_editions(directory, versions=[2])] == [2]
    with pytest.raises(ValueError, match='missing'):
        saved_editions(directory, versions=[4])
    jc = tmp_path / '20261129-JRA-TOKYO-12'
    checkpoint = {'race_id': jc.name, 'required_version': 3, 'archive_verified': True,
                  'settlement_authorized': True, 'forecast_sha256': forecasts[1]['content_sha256']}
    with patch('run_race_day.read_json', return_value=checkpoint):
        require_settlement_checkpoint(jc, forecasts[1])
        for version in [forecasts[0], {**forecasts[1], 'content_sha256': 'a' * 64}]:
            with pytest.raises(ValueError, match='exact original'):
                settle_one(jc, version, URL)
        checkpoint['archive_verified'] = False
        with pytest.raises(ValueError, match='exact original'):
            settle_one(jc, forecasts[1], URL)


def track_fixture(value=9.0, available='2030-11-29T08:00:00+09:00'):
    return {'schema': 'prism.official_track_observations/v1', 'status': 'PARTIAL',
            'cushion': {'status': 'AVAILABLE', 'measured_at': '2030-11-29T07:00:00+09:00',
                        'available_at': available, 'turf_value': value}}


@pytest.mark.parametrize('same_measurement', [False, True])
def test_track_only_changes_trigger_update_and_retrieval_time_does_not(tmp_path, same_measurement):
    race = '20301129-JRA-TOKYO-12'
    directory = tmp_path / race
    directory.mkdir()
    horse = {'horse_no': 1, 'horse_name': '架空馬', 'jockey_name': '架空騎手', 'status': 'DECLARED'}
    card = {'race_id': race, 'authority': 'JRA', 'race_date': '2030-11-29', 'venue': '東京',
            'off_at': '2030-11-29T15:40:00+09:00', 'runners': [horse]}
    old_card = {**card, 'official_track_observations': track_fixture()}
    write_json(directory / 'racecard.json', old_card)
    previous = {'version': 2, 'runners': [horse], 'off_at': card['off_at'],
                'metadata': {'model_backend': 'local_program'}}
    incoming = track_fixture(9.0 if same_measurement else 9.2, '2030-11-29T09:00:00+09:00')
    with patch('run_race_day.target', return_value=(race, lambda: deepcopy(card))), \
         patch('run_race_day.verify_racecard_source', return_value=True), \
         patch('run_race_day.fetch_track_observations', return_value=incoming), \
         patch('run_race_day.validate_panel_output'), \
         patch('run_race_day.run_panel', return_value={'version': 3, 'saved_at': '2030-11-29T09:01:00+09:00', 'changes': {}}) as panel:
        output = refresh_one(tmp_path, directory, previous, 'synthetic-official-url')
    assert output['status'] == ('UNCHANGED' if same_measurement else 'UPDATED')
    assert panel.call_count == (0 if same_measurement else 1)
    if not same_measurement:
        assert json.loads((directory / 'racecard-v3.json').read_text())['official_track_observations'] == incoming


def test_track_fetch_failure_can_retry_and_preserves_old_measurements(tmp_path):
    race = '20301129-JRA-TOKYO-12'
    directory = tmp_path / race
    directory.mkdir()
    horse = {'horse_no': 1, 'horse_name': '架空馬', 'jockey_name': '架空騎手', 'status': 'DECLARED'}
    card = {'race_id': race, 'authority': 'JRA', 'race_date': '2030-11-29', 'venue': '東京',
            'off_at': '2030-11-29T15:40:00+09:00', 'runners': [horse]}
    write_json(directory / 'racecard.json', {**card, 'official_track_observations': track_fixture()})
    original = (directory / 'racecard.json').read_bytes()
    previous = {'version': 2, 'runners': [horse], 'off_at': card['off_at'], 'metadata': {'model_backend': 'local_program'}}
    with patch('run_race_day.target', return_value=(race, lambda: deepcopy(card))), \
         patch('run_race_day.verify_racecard_source', return_value=True), \
         patch('run_race_day.fetch_track_observations', side_effect=[OSError('synthetic offline'), track_fixture(9.2)]), \
         patch('run_race_day.validate_panel_output'), \
         patch('run_race_day.run_panel', return_value={'version': 3, 'saved_at': '2030-11-29T09:01:00+09:00', 'changes': {}}):
        assert refresh_one(tmp_path, directory, previous, 'synthetic-official-url')['status'] == 'UNCHANGED'
        assert not (directory / 'racecard-v3.json').exists()
        assert refresh_one(tmp_path, directory, previous, 'synthetic-official-url')['status'] == 'UPDATED'
    assert (directory / 'racecard.json').read_bytes() == original


def test_same_raw_v1_and_v2_normalizations_preserve_results_settlements_and_restore(tmp_path):
    history = tmp_path / 'history'
    directory, forecasts = originals(history)
    source = SOURCE.replace('<td class="num">2</td>', '<td class="waku"><img alt="枠1白"></td><td class="num">2</td>')
    source = source.replace('<td class="num">4</td>', '<td class="waku"><img alt="枠2黒"></td><td class="num">4</td>')
    source = source.replace('</ul></div>', '<li><dl><dt>枠連</dt><dd><div class="line"><div class="num">1-2</div><div class="yen">170円</div></div></dd></dl></li></ul></div>')
    with patch('fetch_official_result.read_jra', return_value=source_bytes(source)):
        normalized = fetch(URL, raw_dir=directory / 'official-sources')
    race, finishers, payouts = parse_jra(html.fromstring(source), jra_identity(URL, result=True), include_frames=False)
    legacy = result_record(race, finishers, payouts, URL, source.encode(), normalized['observed_at'], normalization_version=1)
    legacy['source_snapshot'] = deepcopy(normalized['source_snapshot'])
    digest = legacy['source_sha256']
    old_path = directory / f'official-result-{digest}.json'
    write_json(old_path, legacy)
    old_settlement = settle_one(directory, forecasts[0], None)
    assert old_settlement['result_normalization_version'] == 1
    before = {path: path.read_bytes() for path in directory.glob('*.json')}
    with patch('run_race_day.fetch_result', return_value=normalized):
        upgraded = settle_one(directory, forecasts[0], URL, refresh_result=True)
    assert upgraded['result_source_sha256'] == old_settlement['result_source_sha256']
    assert upgraded['result_normalization_version'] == 2
    assert upgraded['result_file'] == f'official-result-{digest}-n2.json'
    assert upgraded['settlement_file'] != old_settlement['settlement_file']
    assert upgraded['feedback_id'] != old_settlement['feedback_id']
    assert upgraded['feedback_created'] is True
    assert len(_saved_results(directory)) == 2
    # A compatible legacy alias may have another observation time. It must
    # not replace the version-bound derivative's retained original bytes.
    alias = deepcopy(normalized)
    alias.pop('source_snapshot')
    alias['published_at'] = '2026-11-10T09:00:00+09:00'
    alias['observed_at'] = alias['published_at']
    write_json(directory / 'official-result.json', alias)
    assert all(path.read_bytes() == payload for path, payload in before.items())
    assert settle_one(directory, forecasts[0], None)['feedback_created'] is False
    assert settle_one(directory, forecasts[0], None)['result_normalization_version'] == 2
    with sqlite3.connect(history / 'learning.sqlite') as con:
        assert con.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 2
    archive = tmp_path / 'both-normalizations.zip'
    export_history(history, archive, {'fixture': 'normalization-upgrade-preserves-originals'})
    originals_bytes = {path.name: path.read_bytes() for path in directory.glob('*.json')}
    shutil.rmtree(history)
    restored = tmp_path / 'restored';restored.mkdir()
    restore_history(restored, archive)
    restored_race = restored / RACE
    assert all((restored_race / name).read_bytes() == payload for name, payload in originals_bytes.items())
    assert len(_saved_results(restored_race)) == 2
    assert settle_one(restored_race, forecasts[0], None)['result_normalization_version'] == 2
    with sqlite3.connect(restored / 'learning.sqlite') as con:
        assert con.execute('SELECT count(*) FROM lf_feedback').fetchone()[0] == 2


def test_result_selection_prefers_latest_normalization_within_latest_raw_capture():
    old = {'source_sha256': 'a' * 64, 'published_at': '2026-11-08T18:00:00+09:00'}
    modern = {**old, 'normalization_version': 2, 'published_at': '2026-11-08T17:00:00+09:00'}
    assert _select_saved_result({'old': old, 'modern': modern}) is modern
    corrected = {'source_sha256': 'b' * 64, 'published_at': '2026-11-08T19:00:00+09:00'}
    assert _select_saved_result({'old': old, 'modern': modern, 'correction': corrected}) is corrected
