"""Synthetic track fragments only; none of these fixtures are real observations."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import fetch_jra_track_observations as collector


RACE = {'race_id': '20261129-JRA-TOKYO-12', 'venue': '東京', 'race_date': '2026-11-29'}
PAGE = '<div id="baba" data-current-course="A"><h2>第5回東京競馬第7日（2026年11月28日（土曜））</h2></div>'
MOISTURE = '''<div id="rcA" title="東京"><div class="unit">
<div class="time">11月29日（日曜）5時00分</div>
<div class="turf"><span class="mg">12.4</span><span class="m4c">14.1</span></div>
<div class="dirt"><span class="mg">5.9</span><span class="m4c">7.0</span></div>
<ul><li>合成注記</li></ul></div></div>'''
CUSHION = '<div id="rcA" title="東京"><div class="unit"><div class="time">11月29日（日曜）7時00分</div><div class="cushion">9.6</div></div></div>'


def sources(page=PAGE, moisture=MOISTURE, cushion=CUSHION, captured='2026-11-29T00:20:00+00:00'):
    raws = dict(zip(('page', 'moisture', 'cushion'), (s.encode('cp932') for s in (page, moisture, cushion))))
    captures = {key: {'source_url': collector.SOURCE_URLS[key], 'captured_at': captured,
        'source_sha256': sha256(value).hexdigest(), 'bytes': len(value), 'encoding': 'cp932'}
        for key, value in raws.items()}
    return raws, captures


def parsed(page=PAGE, moisture=MOISTURE, cushion=CUSHION, **kwargs):
    raw, captures = sources(page, moisture, cushion, **kwargs)
    return collector.parse_observations(**raw, **RACE, captures=captures)


def test_current_dated_fragment_survives_stale_page_heading_and_keeps_availability_separate():
    result = parsed()
    assert result['schema'] == 'prism.official_track_observations/v1'
    assert result['status'] == 'AVAILABLE'
    assert result['source_discovery']['raw_page_heading_stale'] is True
    assert result['moisture']['measured_at'] == '2026-11-29T05:00:00+09:00'
    assert result['moisture']['available_at'] == '2026-11-29T00:20:00+00:00'
    assert result['moisture']['turf'] == {'finish_percent': 12.4, 'fourth_corner_percent': 14.1}
    assert result['cushion']['turf_value'] == 9.6
    assert result['interpretation']['horse_specific_fit'] == 'NOT_ASSESSED'
    assert result['interpretation']['track_bias'] == 'NOT_ESTIMATED'


def test_old_measurements_are_missing_instead_of_relabelled_as_today():
    result = parsed(moisture=MOISTURE.replace('11月29日', '11月28日'),
                    cushion=CUSHION.replace('11月29日', '11月28日'))
    assert result['status'] == 'UNAVAILABLE'
    for key in ('moisture', 'cushion'):
        assert result[key]['status'] == 'NOT_PUBLISHED_FOR_TARGET_DATE'
        assert result[key]['measured_at'] is None
        assert result[key]['available_at'] is None
    assert 'turf_value' not in result['cushion']


def test_venue_binding_and_page_year_must_match():
    result = parsed(moisture=MOISTURE.replace('title="東京"', 'title="京都"'))
    assert result['moisture']['status'] == 'VENUE_BINDING_MISMATCH'
    assert result['status'] == 'PARTIAL'
    wrong_year = parsed(page=PAGE.replace('2026年', '2025年'))
    assert wrong_year['status'] == 'UNAVAILABLE'
    assert wrong_year['cushion']['status'] == 'PAGE_YEAR_OR_COURSE_UNVERIFIED'
    assert 'turf_value' not in wrong_year['cushion']
    assert wrong_year['interpretation']['cushion_band'] is None
    wrong_page_venue = parsed(page=PAGE.replace('東京', '京都'))
    assert wrong_page_venue['status'] == 'UNAVAILABLE'
    assert wrong_page_venue['moisture'].get('turf') is None


def test_duplicate_target_date_or_future_measurement_is_not_selected_arbitrarily():
    duplicate = '<div id="rcA" title="東京">' + ''.join(
        f'<div class="unit"><div class="time">11月29日（日曜）7時00分</div><div class="cushion">{value}</div></div>'
        for value in (9.6, 9.5)) + '</div>'
    result = parsed(cushion=duplicate)
    assert result['cushion']['status'] == 'AMBIGUOUS_TARGET_DATE'
    early = parsed(captured='2026-11-28T19:59:00Z')
    assert early['moisture']['status'] == 'MEASUREMENT_AFTER_RETRIEVAL'
    assert early['cushion']['status'] == 'MEASUREMENT_AFTER_RETRIEVAL'


def test_latest_available_measurement_on_the_same_day_is_selected_by_time():
    several = '<div id="rcA" title="東京">' + ''.join(
        f'<div class="unit"><div class="time">11月29日（日曜）{hour}時00分</div><div class="cushion">{value}</div></div>'
        for hour, value in [(8, 9.5), (7, 9.6)]) + '</div>'
    result = parsed(cushion=several)
    assert result['cushion']['turf_value'] == 9.5
    assert result['cushion']['measured_at'] == '2026-11-29T08:00:00+09:00'


def test_bad_numbers_and_mismatched_source_hash_never_become_model_values():
    result = parsed(moisture=MOISTURE.replace('12.4', 'NaN'))
    assert result['moisture']['status'] == 'INVALID_MEASUREMENT'
    raw, captures = sources()
    captures['cushion']['source_sha256'] = '0' * 64
    result = collector.parse_observations(**raw, **RACE, captures=captures)
    assert result['cushion']['status'] == 'SOURCE_UNAVAILABLE'
    assert 'SHA256' in result['source_parse_errors']['cushion']


def test_wrong_race_identity_and_nonofficial_or_insecure_sources_are_rejected():
    raw, captures = sources()
    with pytest.raises(ValueError, match='same JRA race'):
        collector.parse_observations(**raw, **{**RACE, 'venue': '京都'}, captures=captures)
    for url in ['http://www.jra.go.jp/keiba/baba/', 'https://example.test/keiba/baba/',
                'https://www.jra.go.jp@evil.test/keiba/baba/',
                'https://www.jra.go.jp:8443/keiba/baba/', 'https://www.jra.go.jp/news/202611/112804.html']:
        with pytest.raises(ValueError, match='public JRA HTTPS'):
            collector._official_url(url)


def test_fetch_persists_original_bytes_and_refuses_to_overwrite_on_retry(tmp_path, monkeypatch):
    raw, captures = sources()
    calls = []
    def fake_fetch(url, timeout):
        calls.append(url)
        key = next(key for key, value in collector.SOURCE_URLS.items() if value == url)
        return raw[key], captures[key]
    monkeypatch.setattr(collector, '_fetch_source', fake_fetch)
    output = tmp_path / 'observations.json'
    result = collector.fetch_observations(**RACE, out=output)
    assert result['status'] == 'AVAILABLE'
    original = output.read_bytes()
    raw_dir = tmp_path / 'observations-sources'
    for key in raw:
        assert (raw_dir / (key + '.html')).read_bytes() == raw[key]
    with pytest.raises(FileExistsError, match='already exist'):
        collector.fetch_observations(**RACE, out=output)
    assert output.read_bytes() == original
    assert len(calls) == 3


def test_network_failure_writes_explicit_missing_observations(tmp_path, monkeypatch):
    def unavailable(url, timeout):
        raise OSError('synthetic transport outage')
    monkeypatch.setattr(collector, '_fetch_source', unavailable)
    result = collector.fetch_observations(**RACE, out=tmp_path / 'unavailable.json')
    assert result['status'] == 'UNAVAILABLE'
    assert len(result['retrieval_errors']) == 3
    assert result['moisture']['measured_at'] is None
    assert result['cushion'].get('turf_value') is None
    assert (tmp_path / 'unavailable.json').is_file()


def test_observed_navigation_selects_the_requested_meeting_page(tmp_path, monkeypatch):
    root_page = (PAGE + '<a href="/facilities/race/kyoto/">京都競馬場</a>'
                 '<a href="index2.html">京都競馬場</a>')
    kyoto_page = PAGE.replace('data-current-course="A"', 'data-current-course="B"').replace('東京', '京都')
    raw, captures = sources(root_page,
        MOISTURE + MOISTURE.replace('rcA', 'rcB').replace('東京', '京都'),
        CUSHION + CUSHION.replace('rcA', 'rcB').replace('東京', '京都'))
    def fake_fetch(url, timeout):
        if url.endswith('index2.html'):
            value = kyoto_page.encode('cp932')
            return value, {**captures['page'], 'source_url': url, 'source_sha256': sha256(value).hexdigest()}
        key = next(key for key, value in collector.SOURCE_URLS.items() if value == url)
        return raw[key], captures[key]
    monkeypatch.setattr(collector, '_fetch_source', fake_fetch)
    result = collector.fetch_observations(race_id='20261129-JRA-KYOTO-12', venue='京都',
        race_date='2026-11-29', out=tmp_path / 'kyoto.json')
    assert result['status'] == 'AVAILABLE'
    assert result['source_discovery']['course_code'] == 'B'
    assert result['source_discovery']['parent_page'].endswith('index2.html')
    assert (tmp_path / 'kyoto-sources/root_page.html').read_bytes() == raw['page']


@pytest.mark.parametrize('links', [
    '<a href="index2.html">京都競馬場</a><a href="index3.html">京都競馬場</a>',
    '<a href="https://evil.test/keiba/baba/index2.html">京都競馬場</a>',
    '<a href="unknown.html">京都競馬場</a>',
])
def test_unknown_or_ambiguous_track_links_fail_closed_and_keep_navigation_raw(tmp_path, monkeypatch, links):
    raw, captures = sources(PAGE + links)
    calls = []
    def fake_fetch(url, timeout):
        calls.append(url)
        key = next(key for key, value in collector.SOURCE_URLS.items() if value == url)
        return raw[key], captures[key]
    monkeypatch.setattr(collector, '_fetch_source', fake_fetch)
    result = collector.fetch_observations(race_id='20261129-JRA-KYOTO-12', venue='京都',
        race_date='2026-11-29', out=tmp_path / 'rejected.json')
    assert result['status'] == 'UNAVAILABLE'
    assert result['moisture'].get('turf') is None
    assert 'page' in result['retrieval_errors']
    assert len(calls) == 3
    assert (tmp_path / 'rejected-sources/root_page.html').read_bytes() == raw['page']
    assert result['source_captures']['root_page']['source_sha256'] == sha256(raw['page']).hexdigest()


def test_selected_track_page_still_requires_requested_venue_and_fragment_binding(tmp_path, monkeypatch):
    raw, captures = sources(PAGE + '<a href="index2.html">京都競馬場</a>')
    def fake_fetch(url, timeout):
        if url.endswith('index2.html'):
            wrong_page = PAGE.encode('cp932')
            return wrong_page, {**captures['page'], 'source_url': url,
                'source_sha256': sha256(wrong_page).hexdigest()}
        key = next(key for key, value in collector.SOURCE_URLS.items() if value == url)
        return raw[key], captures[key]
    monkeypatch.setattr(collector, '_fetch_source', fake_fetch)
    result = collector.fetch_observations(race_id='20261129-JRA-KYOTO-12', venue='京都',
        race_date='2026-11-29', out=tmp_path / 'wrong-venue.json')
    assert result['status'] == 'UNAVAILABLE'
    assert result['cushion'].get('turf_value') is None
    assert result['source_discovery']['parent_page'].endswith('index2.html')
    assert (tmp_path / 'wrong-venue-sources/page.html').read_bytes() == PAGE.encode('cp932')


def test_http_reader_enforces_size_limit_and_redirect_host(monkeypatch):
    class Headers:
        def get_content_charset(self):
            return None
    class OversizedResponse:
        headers = Headers()
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def geturl(self):
            return collector.BASE
        def read(self, amount):
            return b'x' * amount
    class Opener:
        def open(self, request, timeout):
            assert timeout == 5
            return OversizedResponse()
    monkeypatch.setattr(collector, 'MAX_BYTES', 8)
    monkeypatch.setattr(collector, 'build_opener', lambda *args: Opener())
    with pytest.raises(ValueError, match='size limit'):
        collector._fetch_source(collector.BASE, 5)
    with pytest.raises(ValueError, match='public JRA HTTPS'):
        collector.OfficialRedirect().redirect_request(None, None, 302, '', {}, 'https://evil.test/keiba/baba/')


def test_empty_or_invalid_page_heading_fails_as_missing_without_using_fragment_values():
    result = parsed(page='')
    assert result['status'] == 'UNAVAILABLE'
    assert 'page' in result['source_parse_errors']
    result = parsed(page=PAGE.replace('11月28日', '13月99日'))
    assert result['status'] == 'UNAVAILABLE'
    assert result['cushion'].get('turf_value') is None
