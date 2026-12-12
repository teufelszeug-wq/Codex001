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
        'evidence_id': 'SYNTHETIC-PAPER-VIDEO', 'method': 'BROWSER_VISUAL_SAMPLES', 'material_kind': 'REAL',
        'horse_no': 1, 'horse_name': value['card']['runners'][0]['horse_name'],
        'source_url': 'https://jra.webcdn.stream.ne.jp/web/jra/onetag2020/eqPcPlayer2.html?target=synthetic',
        'source_date': '2026-11-26', 'checked_at': '2026-11-29T08:30:00+09:00',
        'status': 'PARTIAL_REVIEW', 'whole_video_review_verified': False,
        'video_duration_seconds': 40, 'frames': [{'sha256': 'f' * 64}],
        'confirmed_intervals': [{'start_seconds': 0, 'end_seconds': 0}],
        'observations': [{'start_seconds': 0, 'end_seconds': 0,
                          'fact': '合成試験用の一場面を確認。', 'interpretation': '優劣比較は保留。',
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


def local_day_payload():
    value = day_payload()
    video = value['card']['video_observations'][0]
    video.update(method='LOCAL_OPENCV_FRAME_SAMPLING', source_url='https://www.jra.go.jp/keiba/g1/jc/movie.html',
        video_sha256='a' * 64, api_requests=0, verified_playback_seconds=0,
        semantic_horse_analysis_verified=False, fps=30,
        requested_interval={'start_seconds': 0, 'end_seconds': 10},
        frames=[{'sha256': 'f' * 64, 'frame_index': 267, 'approx_seconds': 8.9}],
        confirmed_intervals=[{'start_seconds': 8.9, 'end_seconds': 8.9}],
        observations=[{'start_seconds': 8.9, 'end_seconds': 8.9,
            'fact': '合成試験用の抽出済み単一時点。', 'interpretation': '意味解析は未実施。',
            'prediction_impact': '採点に加えない。'}])
    value['forecast']['metadata']['unscored_video_observations'] = [deepcopy(video)]
    return value


def test_local_point_samples_from_official_source_survive_real_render_unscored(tmp_path):
    if not FONT.exists():
        pytest.skip('Japanese font needed')
    value = local_day_payload()
    original = deepcopy(value)
    pdf, pngs, layout = render_newspaper(value, tmp_path, FONT)
    assert verify_newspaper(value, pdf, pngs, layout)['passed']
    assert value == original
    with fitz.open(pdf) as doc:
        text = comparison_text(''.join(page.get_text() for page in doc))
    for expected in ['約8.90秒', '合成試験用の抽出済み単一時点', '意味解析は未実施', '部分確認・採点加算なし']:
        assert comparison_text(expected) in text


@pytest.mark.parametrize('mutate', [
    lambda r: r.update(method='BROWSER_VISUAL_SAMPLES'),
    lambda r: r.update(source_url='https://example.test/video'),
    lambda r: r.update(source_url='https://user:pass@www.jra.go.jp/video'),
    lambda r: r.update(source_url='https://www.jra.go.jp:8443/video'),
    lambda r: r.update(source_url='https://www.jra.go.jp:0/video'),
    lambda r: r.update(horse_no=True),
    lambda r: r.update(video_sha256='invalid'),
    lambda r: r['frames'][0].update(sha256='invalid'),
    lambda r: r['frames'][0].update(frame_index=268),
    lambda r: r['frames'][0].update(frame_index=True),
    lambda r: r['frames'][0].update(approx_seconds=8),
    lambda r: r['requested_interval'].update(end_seconds=8.9),
    lambda r: r['confirmed_intervals'][0].update(end_seconds=9),
    lambda r: r['observations'][0].update(start_seconds=9, end_seconds=9),
    lambda r: r.update(whole_video_review_verified=True),
    lambda r: r.update(semantic_horse_analysis_verified=True),
    lambda r: r.update(verified_playback_seconds=10),
    lambda r: r.update(api_requests=1),
    lambda r: r.update(fps=0),
    lambda r: r.update(score=99),
    lambda r: r.update(components={}),
    lambda r: r.update(checked_at='2026-11-29T10:00:00+09:00'),
    lambda r: r.update(checked_at='2026-11-29T15:40:00+09:00'),
    lambda r: r.update(source_date='2026-11-30'),
])
def test_local_video_rejects_forged_or_unobserved_claims_even_when_saved_copies_match(mutate):
    if not FONT.exists():
        pytest.skip('Japanese font needed')
    value = local_day_payload()
    mutate(value['card']['video_observations'][0])
    value['forecast']['metadata']['unscored_video_observations'] = deepcopy(value['card']['video_observations'])
    with pytest.raises(ValueError, match='paper.*video'):
        Newspaper(value, FONT)


def test_video_check_at_off_is_rejected_even_when_forecast_save_time_is_later():
    if not FONT.exists():
        pytest.skip('Japanese font needed')
    value = local_day_payload()
    value['forecast']['saved_at'] = '2026-11-29T16:00:00+09:00'
    value['card']['video_observations'][0]['checked_at'] = value['card']['off_at']
    value['forecast']['metadata']['unscored_video_observations'] = deepcopy(value['card']['video_observations'])
    with pytest.raises(ValueError, match='paper video.*availability mismatch'):
        Newspaper(value, FONT)
