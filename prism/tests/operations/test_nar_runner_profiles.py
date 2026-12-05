"""Synthetic NAR layout fragments; no live card is included in these fixtures."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from fetch_nar_racecard import parse_card, racecard_identity

URL = ('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?'
       'k_babaCode=32&k_raceDate=2026%2F11%2F14&k_raceNo=4')
CAPTURED = datetime(2026, 11, 13, 10, tzinfo=timezone.utc)
RIDER = '../DataRoom/RiderMark?k_riderLicenseNo=00301'
TRAINER = '../DataRoom/TrainerMark?k_trainerLicenseNo=00102'


def runner(*, rider=RIDER, trainer=TRAINER, weight='56.0 1-2-3-4', birth='03.09生',
           rider_extra='', trainer_extra='', trainer_colspan='3'):
    body = f'''<div><h4>2026年11月14日（土）佐賀第4競走17:00発走</h4>
    <section class="raceTitle"><h3>合成試験特別</h3>
    <ul class="dataArea"><li>ダート1860ｍ（右）</li></ul></section></div>
    <table><tbody>
    <tr><td class="courseNum">1</td><td class="horseNum">1</td>
      <td colspan="3"><a class="horseName" href="?k_lineageLoginCode=00000000001">架空馬</a></td>
      <td><a class="jockeyName" href="{escape(rider, quote=True)}">架空騎手<span>（所属）</span></a>{rider_extra}</td>
      <td class="odds_weight">8.0</td><td></td>
      <td><div><a class="jockeyName" href="../DataRoom/RiderMark?k_riderLicenseNo=99999">過去騎手</a></div></td>
      <td></td><td></td><td></td><td></td></tr>
    <tr><td class="noBorder">牡5</td><td class="noBorder">鹿毛</td><td>{escape(birth)}</td>
      <td>{escape(weight)}</td><td>架空の過去レース</td><td></td><td></td><td></td><td></td></tr>
    <tr><td colspan="{escape(trainer_colspan)}">架空父</td>
      <td><a href="{escape(trainer, quote=True)}">架空調教師（所属）</a>{trainer_extra}</td>
      <td class="odds_weight">480</td><td>過去騎手 53.0</td>
      <td><a href="../DataRoom/TrainerMark?k_trainerLicenseNo=88888">過去調教師</a></td><td></td><td></td><td></td></tr>
    <tr><td colspan="3">架空母</td><td>架空馬主</td><td></td><td></td><td></td><td></td><td></td></tr>
    <tr><td colspan="3">（架空母父）</td><td>架空牧場</td><td class="info"></td>
      <td></td><td></td><td></td><td></td><td></td></tr>
    </tbody></table>
    <table class="sample"><tr><td class="horseNum">馬番</td>
      <td><a class="jockeyName" href="../DataRoom/RiderMark?k_riderLicenseNo=77777">凡例騎手</a></td></tr></table>'''
    card = parse_card(body.encode(), racecard_identity(URL), CAPTURED)
    return card['runners'][0]


def test_current_nar_profiles_preserve_license_zeroes_and_role_provenance():
    row = runner()
    assert row['jockey_name'] == '架空騎手'
    assert row['jockey_id'] == '00301'
    assert row['trainer_id'] == '00102'
    assert row['jockey_identity'] == {
        'id': '00301', 'authority': 'NAR', 'type': 'NAR_RIDER_LICENSE_NUMBER',
        'license_number': '00301', 'extracted_from': 'HREF_QUERY',
        'source_url': 'https://www.keiba.go.jp/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    }
    assert row['trainer_identity']['type'] == 'NAR_TRAINER_LICENSE_NUMBER'
    assert row['trainer_identity']['source_url'].endswith('/TrainerMark?k_trainerLicenseNo=00102')
    assert row['carried_weight'] == 56.0
    assert row['body_weight'] == 480


@pytest.mark.parametrize('url', [
    '', 'https://untrusted.example/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    'http://www.keiba.go.jp/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    'https://user@www.keiba.go.jp/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    'https://www.keiba.go.jp:444/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    'https://www.keiba.go.jp:bad/KeibaWeb/DataRoom/RiderMark?k_riderLicenseNo=00301',
    RIDER + '#different', RIDER + '&k_riderLicenseNo=00301', RIDER + '&other=1',
    '../DataRoom/RiderMark?k_riderLicenseNo=',
    '../DataRoom/RiderMark?k_riderLicenseNo=not-a-number',
    '../DataRoom/RiderMark?k_riderLicenseNo=123456789',
    '../DataRoom/RiderMark?k_riderLicenseNo=１２３４５',
    '../DataRoom/TrainerMark?k_riderLicenseNo=00301',
    '../DataRoom/RiderMark?k_trainerLicenseNo=00102',
    'https://www.jra.go.jp/JRADB/accessK.html?CNAME=pw04kmk000001/AB',
])
def test_unconfirmed_or_other_authority_rider_identity_stays_null(url):
    row = runner(rider=url)
    assert row['jockey_id'] is None
    assert row['jockey_identity'] is None
    assert row['jockey_name'] == '架空騎手'
    assert row['trainer_id'] == '00102'


@pytest.mark.parametrize('url', ['', RIDER, TRAINER + '&k_trainerLicenseNo=00103',
                               '../DataRoom/TrainerMark?k_lineageLoginCode=00000000001'])
def test_trainer_identity_uses_only_current_trainer_role_cell(url):
    row = runner(trainer=url)
    assert row['trainer_id'] is None
    assert row['trainer_identity'] is None
    assert row['jockey_id'] == '00301'


def test_ambiguous_profiles_and_unverified_trainer_structure_stay_null():
    row = runner(rider_extra='<a class="jockeyName" href="../DataRoom/RiderMark?k_riderLicenseNo=00302">別の騎手</a>',
                 trainer_extra='<a href="../DataRoom/TrainerMark?k_trainerLicenseNo=00103">別の調教師</a>')
    assert row['jockey_id'] is None
    assert row['trainer_id'] is None
    assert runner(trainer_colspan='2')['trainer_id'] is None


@pytest.mark.parametrize(('weight', 'expected'), [('55.0', 55.0), ('58.0 0-0-0-0', 58.0),
                                                ('600 0-1-2-3', 600.0), ('', None),
                                                ('取消', None), ('-56.0', None),
                                                ('56.00', None), ('8.0倍', None),
                                                ('480(+2)', None), ('56.0 1-2-3', None)])
def test_current_weight_is_separate_from_odds_body_weight_and_rider_record(weight, expected):
    assert runner(weight=weight)['carried_weight'] == expected


def test_unrecognized_demographic_layout_does_not_guess_current_weight():
    assert runner(birth='未確認')['carried_weight'] is None
