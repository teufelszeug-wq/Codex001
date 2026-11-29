"""Synthetic day-edition assertions; not live video or probability claims."""
from copy import deepcopy
from pathlib import Path

import pytest

fitz = pytest.importorskip('fitz')
from prism_paper.newspaper import Newspaper, comparison_text, render_newspaper, verify_newspaper
from .test_local_newspaper import payload

FONT = Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')


def day_payload():
    value = payload()
    value['card']['venue'] = '東京'
    value['forecast']['saved_at'] = '2026-11-29T09:00:00+09:00'
    video = {'schema': 'prism.local_video_evidence/v1', 'race_id': value['race_id'],
        'horse_no': 1, 'horse_name': value['card']['runners'][0]['horse_name'],
        'source_url': 'https://jra.webcdn.stream.ne.jp/web/jra/onetag2020/eqPcPlayer2.html?target=synthetic',
        'source_date': '2026-11-26', 'checked_at': '2026-11-29T08:30:00+09:00',
        'status': 'PARTIAL_REVIEW', 'whole_video_review_verified': False,
        'confirmed_intervals': [{'start_seconds': 0, 'end_seconds': 0}],
        'observations': [{'fact': '合成試験用の一場面を確認。', 'interpretation': '優劣比較は保留。',
                          'prediction_impact': '採点に加えない。'}]}
    value['card']['video_observations'] = [video]
    value['forecast']['metadata'] = {'unscored_video_observations': [deepcopy(video)]}
    value['card']['official_track_observations'] = {'race_id': value['race_id'], 'race_date': '2026-11-29', 'venue': '東京',
        'moisture': {'measured_at': '2026-11-29T05:00:00+09:00', 'available_at': '2026-11-29T08:00:00+09:00',
            'source_url': 'https://www.jra.go.jp/keiba/baba/_data_moist.html', 'turf': {'finish_percent': 12.4, 'fourth_corner_percent': 14.1}},
        'cushion': {'measured_at': '2026-11-29T07:00:00+09:00', 'available_at': '2026-11-29T08:00:00+09:00',
            'source_url': 'https://www.jra.go.jp/keiba/baba/_data_cushion.html', 'turf_value': 9.6}}
    record = value['forecast']['records'][0]
    record['probability_model'] = {'calibrated': False, 'trained': False}
    record['win_probabilities'] = {str(i): 1 / 18 for i in range(1, 19)}
    return value


def test_actual_render_keeps_partial_video_untrained_probability_and_measured_vs_available_dates(tmp_path):
    if not FONT.exists():
        pytest.skip('Japanese font needed')
    value = day_payload()
    pdf, pngs, layout = render_newspaper(value, tmp_path, FONT)
    result = verify_newspaper(value, pdf, pngs, layout)
    assert result['passed'], result['failures']
    with fitz.open(pdf) as doc:
        text = comparison_text(''.join(page.get_text() for page in doc))
    for expected in ['未校正参考確率', '未学習・未校正', '部分確認', '概略0秒', '合成試験用の一場面を確認',
                     'ゴール前12.4％', '入手11月29日8時00分', '緑棒が掲載値の最速']:
        assert comparison_text(expected) in text


def test_future_mismatched_and_changed_observation_inputs_are_rejected_before_layout():
    if not FONT.exists():
        pytest.skip('Japanese font needed')
    for mutate in [
        lambda p: p['card']['official_track_observations'].update(race_date='2026-11-28'),
        lambda p: p['card']['official_track_observations']['moisture'].update(available_at='2026-11-29T10:00:00+09:00'),
        lambda p: p['card']['video_observations'][0].update(horse_name='別の馬'),
        lambda p: p['forecast']['metadata']['unscored_video_observations'][0].update(checked_at='2026-11-29T10:00:00+09:00'),
    ]:
        value = day_payload(); mutate(value)
        with pytest.raises(ValueError, match='mismatch|differ'):
            Newspaper(value, FONT)
