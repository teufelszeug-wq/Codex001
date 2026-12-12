"""Synthetic identity fixtures; no live racing result or rider lookup occurs."""
from pathlib import Path
import sys

from lxml import html
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from jra_forecast_card import card_runners, jockey_profile_fields, prior_start


def cell(body):
    return html.fromstring('<div class="jockey">' + body + '</div>')


def action(key='pw04kmk000666', checksum='8B'):
    return f'''<a href="#" onclick="return doAction('/JRADB/accessK.html', '{key}/{checksum}');">架空騎手</a>'''


def test_action_retains_full_opaque_profile_identity_and_provenance():
    value = jockey_profile_fields(cell(action()))
    assert value['jockey_id'] == 'pw04kmk000666'
    assert value['jockey_identity'] == {
        'id': 'pw04kmk000666', 'type': 'JRA_JOCKEY_PROFILE_CNAME_KEY',
        'profile_cname': 'pw04kmk000666/8B', 'extracted_from': 'ONCLICK_DOACTION',
        'source_url': 'https://www.jra.go.jp/JRADB/accessK.html?CNAME=pw04kmk000666%2F8B',
    }


def test_direct_profile_link_and_foreign_profile_family_are_supported():
    foreign = jockey_profile_fields(cell(
        '<a href="https://www.jra.go.jp/JRADB/accessK.html?CNAME=pw04krc015495%2F8A">架空外国騎手</a>'))
    assert foreign['jockey_id'] == 'pw04krc015495'
    assert foreign['jockey_identity']['extracted_from'] == 'HREF_CNAME'
    # Keep source namespaces even if a future source happens to repeat digits.
    normal = jockey_profile_fields(cell(action('pw04kmk015495', '8A')))
    assert normal['jockey_id'] != foreign['jockey_id']


@pytest.mark.parametrize('link', [
    '<span>架空騎手</span>',
    '<a href="https://example.test/JRADB/accessK.html?CNAME=pw04kmk000666%2F8B">架空騎手</a>',
    '<a href="https://www.jra.go.jp.evil.test/JRADB/accessK.html?CNAME=pw04kmk000666%2F8B">架空騎手</a>',
    '<a href="https://www.jra.go.jp/JRADB/accessU.html?CNAME=pw01dud002021105521%2F7D">架空馬</a>',
    '<a href="/JRADB/accessK.html?CNAME=pw01dud002021105521%2F7D">架空馬</a>',
    '<a href="/JRADB/accessK.html?CNAME=pw04kmk666%2F8B">不完全ID</a>',
    '''<a href="#" onclick="doAction('/JRADB/accessK.html', 'pw04kmk000666/8B'); otherCode();">不明</a>''',
])
def test_missing_or_unverified_identity_is_not_inferred_from_the_name(link):
    assert jockey_profile_fields(cell(link)) == {}


def test_conflicting_rider_links_are_rejected_but_duplicate_identical_links_are_safe():
    with pytest.raises(ValueError, match='ambiguous official jockey'):
        jockey_profile_fields(cell(action() + action('pw04kmk001091', '7D')))
    assert jockey_profile_fields(cell(action() + action()))['jockey_id'] == 'pw04kmk000666'


def test_prior_rider_identity_is_extracted_only_from_its_own_link():
    prior = html.fromstring('''<td class="past">
        <div class="date_line"><span class="date">2030年10月4日</span><span class="rc">東京</span></div>
        <div class="dist">2400芝</div>
        <div class="info_line1"><div class="jockey">''' + action() + '''</div><div class="weight">58.0 kg</div></div>
        </td>''')
    value = prior_start(prior, '2030-11-29')
    assert value['jockey_id'] == 'pw04kmk000666'
    assert value['jockey_identity']['profile_cname'] == 'pw04kmk000666/8B'
    prior.xpath('.//*[@class="jockey"]')[0].clear()
    prior.xpath('.//*[@class="info_line1"]')[0].append(html.fromstring('<div class="jockey">架空騎手</div>'))
    value = prior_start(prior, '2030-11-29')
    assert 'jockey_id' not in value


def test_current_card_preserves_identity_without_backfilling_unlinked_prior_rides():
    table = html.fromstring('''<table><tbody><tr>
        <td class="waku">1</td><td class="num">1</td>
        <td class="horse"><div class="name_line"><div class="name">架空馬</div></div></td>
        <td class="jockey"><p class="jockey">''' + action() + '''</p><p class="weight">58.0 kg</p></td>
        <td class="past"><div class="date_line"><span class="date">2030年10月4日</span></div>
        <div class="dist">2400芝</div><div class="info_line1"><div class="jockey">架空騎手</div></div></td>
        </tr></tbody></table>''')
    runner = card_runners(table, '2030-11-29')[0]
    assert runner['jockey_id'] == 'pw04kmk000666'
    assert runner['jockey_name'] == '架空騎手'
    assert 'jockey_id' not in runner['history'][0]
    table.xpath('.//tr')[0].set('class', 'cancel')
    runner = card_runners(table, '2030-11-29')[0]
    assert runner['status'] == 'SCRATCHED'
    assert runner['jockey_name'] is None
    assert 'jockey_id' not in runner
