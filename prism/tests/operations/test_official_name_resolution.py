from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from resolve_official_horse_names import resolve_names, carry_forward_names, resolve_result_names


CARD = {'race_id': '20301129-JRA-TOKYO-12', 'race_date': '2030-11-29', 'race_name': '第1回架空記念',
        'off_at': '2030-11-29T15:40:00+09:00', 'captured_at': '2030-11-28T10:00:00+09:00',
        'runners': [{'horse_no': 18, 'frame_no': 8, 'horse_id': '9999999999', 'horse_name': '架空外国馬'}]}
HTML = '<h1>2030年 架空記念</h1><table><tr><th>8</th><td>18</td><td>架空外国馬ロング</td></tr></table>'.encode('cp932')
URL = 'https://www.jra.go.jp/news/203011/112606.html'


def test_full_name_is_source_bound_and_original_is_unchanged():
    original = deepcopy(CARD)
    result = resolve_names(CARD, HTML, URL, '2030-11-28T11:00:00+09:00')
    assert CARD == original
    assert result['runners'][0]['horse_name'] == '架空外国馬ロング'
    assert result['captured_at'] == '2030-11-28T11:00:00+09:00'
    assert result['name_corrections'][0]['horse_id'] == '9999999999'
    assert len(result['name_corrections'][0]['source_sha256']) == 64


def test_does_not_join_another_slot_or_an_unrelated_name():
    for body in [HTML.replace(b'<td>18</td>', b'<td>17</td>'),
                 HTML.replace('架空外国馬ロング'.encode('cp932'), '別の馬'.encode('cp932'))]:
        assert resolve_names(CARD, body, URL, '2030-11-28T11:00:00+09:00') == CARD


def test_rejects_wrong_source_race_or_post_off_input():
    for body, url, captured in [(HTML, 'https://example.com/news/203011/112606.html', '2030-11-28T11:00:00+09:00'),
        (HTML.replace('架空記念'.encode('cp932'), '別競走'.encode('cp932')), URL, '2030-11-28T11:00:00+09:00'),
        (HTML, URL, CARD['off_at'])]:
        with pytest.raises(ValueError):
            resolve_names(CARD, body, url, captured)


def test_refresh_keeps_exact_verified_full_name_and_rejects_identity_change():
    previous = resolve_names(CARD, HTML, URL, '2030-11-28T11:00:00+09:00')
    refreshed = deepcopy(CARD)
    refreshed['captured_at'] = '2030-11-29T12:00:00+09:00'
    assert carry_forward_names(refreshed, previous)['runners'][0]['horse_name'] == '架空外国馬ロング'
    assert refreshed['runners'][0]['horse_name'] == '架空外国馬'
    for change in [{'horse_id': '8888888888'}, {'horse_name': '別の馬'}, {'frame_no': 7}]:
        bad = deepcopy(refreshed)
        bad['runners'][0].update(change)
        with pytest.raises(ValueError, match='identity mismatch'):
            carry_forward_names(bad, previous)
    refreshed['captured_at'] = '2030-11-28T10:30:00+09:00'
    with pytest.raises(ValueError, match='unavailable'):
        carry_forward_names(refreshed, previous)


def test_settlement_resolves_only_the_saved_exact_display_pair_and_retains_raw_result():
    previous = resolve_names(CARD, HTML, URL, '2030-11-28T11:00:00+09:00')
    result = {'race_id': CARD['race_id'], 'published_at': '2030-11-29T16:00:00+09:00',
        'source_sha256': 'f' * 64, 'finishers': [{'horse_no': 18, 'horse_name': '架空外国馬', 'finish': 2}]}
    output = resolve_result_names(result, previous)
    assert output['finishers'][0]['horse_name'] == '架空外国馬ロング'
    assert result['finishers'][0]['horse_name'] == '架空外国馬'
    assert output['source_sha256'] == result['source_sha256']
    bad = deepcopy(result)
    bad['finishers'][0]['horse_name'] = '架空外国馬別名'
    with pytest.raises(ValueError, match='identity mismatch'):
        resolve_result_names(bad, previous)
