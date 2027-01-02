"""Collect dated JRA track measurements without inventing horse assessments.

The public track page can retain a stale heading while its linked fragments
contain the current measurements. Bind the page's course code to the fragment's
venue title and select only the requested calendar date. Retrieval times are
availability boundaries; measurement times are never used as publication times.
"""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from lxml import etree, html


JST = ZoneInfo('Asia/Tokyo')
BASE = 'https://www.jra.go.jp/keiba/baba/'
SOURCE_URLS = {'page': BASE, 'moisture': BASE + '_data_moist.html', 'cushion': BASE + '_data_cushion.html'}
VENUES = dict(zip(('SAPPORO', 'HAKODATE', 'FUKUSHIMA', 'NIIGATA', 'TOKYO', 'NAKAYAMA',
                   'CHUKYO', 'KYOTO', 'HANSHIN', 'KOKURA'),
                  ('札幌', '函館', '福島', '新潟', '東京', '中山', '中京', '京都', '阪神', '小倉')))
MAX_BYTES = 3_000_000


def _target(race_id, venue, race_date):
    parsed = date.fromisoformat(race_date)
    match = re.fullmatch(r'(\d{8})-JRA-([A-Z]+)-(\d{2})', race_id)
    if (not match or match[1] != parsed.strftime('%Y%m%d') or VENUES.get(match[2]) != venue
            or not 1 <= int(match[3]) <= 12):
        raise ValueError('race_id, venue and race_date must identify the same JRA race')
    return parsed


def _aware(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('offset-aware retrieval timestamp required')
    return stamp


def _official_url(url):
    value = urlsplit(url)
    allowed = {'/keiba/baba/', '/keiba/baba/index.html', '/keiba/baba/index2.html',
               '/keiba/baba/index3.html', '/keiba/baba/_data_moist.html', '/keiba/baba/_data_cushion.html'}
    if (value.scheme != 'https' or value.hostname not in {'www.jra.go.jp', 'jra.go.jp'}
            or value.username or value.password or value.port not in (None, 443)
            or value.path not in allowed or value.query or value.fragment):
        raise ValueError('approved public JRA HTTPS track source required')
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _official_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_source(url, timeout):
    _official_url(url)
    request = Request(url, headers={'User-Agent': 'PRISM-Track-Research/1 (official-source reader)'})
    with build_opener(OfficialRedirect).open(request, timeout=timeout) as response:
        final = _official_url(response.geturl())
        raw = response.read(MAX_BYTES + 1)
        encoding = response.headers.get_content_charset() or 'cp932'
    if len(raw) > MAX_BYTES:
        raise ValueError('official track source exceeds size limit')
    if encoding.lower().replace('-', '_') in {'shift_jis', 'sjis', 'windows_31j'}:
        encoding = 'cp932'
    return raw, {'source_url': final, 'requested_url': url,
        'captured_at': datetime.now(timezone.utc).isoformat(), 'source_sha256': sha256(raw).hexdigest(),
        'bytes': len(raw), 'encoding': encoding}


def _tree(raw, capture):
    if raw is None:
        return None
    if capture.get('source_sha256') != sha256(raw).hexdigest():
        raise ValueError('track source bytes do not match saved SHA256')
    _official_url(capture['source_url'])
    _aware(capture['captured_at'])
    return html.fromstring(raw.decode(capture.get('encoding', 'cp932'), errors='strict'))


def _course(page):
    nodes = page.xpath('//*[@id="baba"]') if page is not None else []
    value = nodes[0].get('data-current-course') if len(nodes) == 1 else None
    return value if value in {'A', 'B', 'C'} else None


def _meeting_page_url(page, venue, base_url):
    """Select an observed track link, excluding identically labelled facility nav."""
    links = []
    for anchor in page.xpath('//a[@href]') if page is not None else []:
        if re.sub(r'\s+', '', anchor.text_content()) != venue + '競馬場':
            continue
        candidate = urljoin(base_url, anchor.get('href', ''))
        # The global navigation repeats every venue under /facilities/race/.
        # Only a link into the strict public track allowlist can change pages.
        if not urlsplit(candidate).path.startswith('/keiba/baba/'):
            continue
        _official_url(candidate)
        if candidate not in links:
            links.append(candidate)
    if len(links) > 1:
        raise ValueError('ambiguous observed JRA track meeting link')
    return links[0] if links else None


def _number(unit, xpath, upper):
    nodes = unit.xpath(xpath)
    if len(nodes) != 1:
        raise ValueError('missing or ambiguous measurement value')
    text = ' '.join(nodes[0].text_content().split())
    if not re.fullmatch(r'\d+(?:\.\d+)?', text):
        raise ValueError('invalid measurement value')
    value = float(text)
    if not math.isfinite(value) or not 0 <= value <= upper:
        raise ValueError('measurement outside physical range')
    return value


def _measurement(fragment, course, venue, target, capture, kind):
    missing = {'status': 'SOURCE_UNAVAILABLE', 'measured_at': None, 'available_at': None,
               'source_url': capture.get('source_url'), 'source_sha256': capture.get('source_sha256')}
    if fragment is None:
        return missing
    nodes = fragment.xpath(f'//div[@id="rc{course}"]') if course else []
    if len(nodes) != 1 or nodes[0].get('title') != venue:
        return {**missing, 'status': 'VENUE_BINDING_MISMATCH'}
    matches = []
    for unit in nodes[0].xpath('./div[contains(concat(" ",normalize-space(@class)," ")," unit ")]'):
        times = unit.xpath('./div[@class="time"]')
        if len(times) != 1:
            continue
        text = ' '.join(times[0].text_content().split())
        match = re.fullmatch(r'(\d{1,2})月(\d{1,2})日\s*（[^）]+）\s*(\d{1,2})時(\d{1,2})分', text)
        if match and (int(match[1]), int(match[2])) == (target.month, target.day):
            try:
                measured = datetime(target.year, target.month, target.day, int(match[3]), int(match[4]), tzinfo=JST)
            except ValueError:
                return {**missing, 'status': 'INVALID_MEASUREMENT'}
            matches.append((unit, measured))
    if not matches:
        return {**missing, 'status': 'NOT_PUBLISHED_FOR_TARGET_DATE'}
    if any(measured > _aware(capture['captured_at']) for _, measured in matches):
        return {**missing, 'status': 'MEASUREMENT_AFTER_RETRIEVAL'}
    latest = max(measured for _, measured in matches)
    matches = [(unit, measured) for unit, measured in matches if measured == latest]
    if len(matches) != 1:
        return {**missing, 'status': 'AMBIGUOUS_TARGET_DATE'}
    unit, measured = matches[0]
    try:
        data = {**missing, 'status': 'AVAILABLE', 'measured_at': measured.isoformat(),
                'available_at': capture['captured_at']}
        if kind == 'moisture':
            for surface in ('turf', 'dirt'):
                data[surface] = {'finish_percent': _number(unit, f'./div[@class="{surface}"]/span[@class="mg"]', 100),
                    'fourth_corner_percent': _number(unit, f'./div[@class="{surface}"]/span[@class="m4c"]', 100)}
            data['notes'] = [' '.join(node.text_content().split()) for node in unit.xpath('./ul/li')]
        else:
            data['turf_value'] = _number(unit, './div[@class="cushion"]', 30)
        return data
    except (ValueError, OverflowError):
        return {**missing, 'status': 'INVALID_MEASUREMENT'}


def parse_observations(page, moisture, cushion, *, race_id, venue, race_date, captures):
    """Parse raw bytes and matching capture metadata; never perform model scoring."""
    target = _target(race_id, venue, race_date)
    trees, parse_errors = {}, {}
    for key, raw in [('page', page), ('moisture', moisture), ('cushion', cushion)]:
        try:
            trees[key] = _tree(raw, captures.get(key, {}))
        except (ValueError, UnicodeError, KeyError, etree.ParserError) as error:
            trees[key] = None
            parse_errors[key] = str(error)
    course = _course(trees['page'])
    headings = trees['page'].xpath('//h2') if trees['page'] is not None else []
    page_dates = []
    for node in headings:
        if venue + '競馬' not in re.sub(r'\s+', '', node.text_content()):
            continue
        match = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', node.text_content())
        if match:
            try:
                page_dates.append(date(int(match[1]), int(match[2]), int(match[3])).isoformat())
            except ValueError:
                pass
    years = {int(value[:4]) for value in page_dates}
    sections = {}
    for key in ('moisture', 'cushion'):
        sections[key] = _measurement(trees[key], course, venue, target, captures.get(key, {}), key)
        if not course or years != {target.year}:
            sections[key] = {**sections[key], 'status': 'PAGE_YEAR_OR_COURSE_UNVERIFIED',
                             'measured_at': None, 'available_at': None}
            sections[key].pop('turf', None); sections[key].pop('dirt', None); sections[key].pop('turf_value', None)
    available = sum(value['status'] == 'AVAILABLE' for value in sections.values())
    cushion_value = sections['cushion'].get('turf_value')
    return {'schema': 'prism.official_track_observations/v1', 'authority': 'JRA',
        'race_id': race_id, 'venue': venue, 'race_date': race_date,
        'status': 'AVAILABLE' if available == 2 else 'PARTIAL' if available else 'UNAVAILABLE',
        **sections, 'source_discovery': {'parent_page': captures.get('page', {}).get('source_url'),
            'course_code': course, 'observed_binding': f'#baba data-current-course={course} -> #rc{course} title={venue}',
            'page_dates': page_dates, 'raw_page_heading_stale': race_date not in page_dates},
        'source_captures': captures, 'source_parse_errors': parse_errors,
        'interpretation': {'cushion_band': '標準（公式参考表の8〜10）' if cushion_value is not None and 8 <= cushion_value < 10 else None,
                           'horse_specific_fit': 'NOT_ASSESSED', 'track_bias': 'NOT_ESTIMATED'},
        'policy': '観測時刻と実取得時刻を区別。馬ごとの適性・走法・当日バイアスを作らず、欠損を旧日付の値で補わない。'}


def _save_json(path, value):
    with path.open('x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write('\n')


def fetch_observations(*, race_id, venue, race_date, out, raw_dir=None, timeout=15):
    """Fetch public sources, retain originals, and exclusively create `out`."""
    _target(race_id, venue, race_date)
    if not 0 < timeout <= 30:
        raise ValueError('timeout must be greater than zero and at most 30 seconds')
    out = Path(out)
    raw_dir = Path(raw_dir) if raw_dir is not None else out.parent / (out.stem + '-sources')
    expected = ('page.html', 'root_page.html', 'moisture.html', 'cushion.html', 'source-manifest.json')
    if out.exists() or any((raw_dir / name).exists() for name in expected):
        raise FileExistsError('track output or originals already exist; use a new versioned location')
    raw_dir.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    raws, captures, errors = {}, {}, {}
    for key, url in SOURCE_URLS.items():
        try:
            raw, capture = _fetch_source(url, timeout)
            if key == 'page':
                # Retain the navigation original even if selection is rejected.
                with (raw_dir / 'root_page.html').open('xb') as output:
                    output.write(raw)
                captures['root_page'] = capture
                try:
                    tree = _tree(raw, capture)
                except (ValueError, KeyError, etree.ParserError):
                    # Keep malformed page bytes as evidence; the parser below
                    # will report the unavailable binding rather than lose raw.
                    tree = None
                meeting_url = _meeting_page_url(tree, venue, capture['source_url'])
                if meeting_url is not None and meeting_url != capture['source_url']:
                    raw, capture = _fetch_source(meeting_url, timeout)
            with (raw_dir / (key + '.html')).open('xb') as output:
                output.write(raw)
            raws[key], captures[key] = raw, capture
        except FileExistsError:
            raise
        except (OSError, ValueError) as error:
            raws[key] = None
            captures[key] = {'source_url': url, 'retrieval_failed_at': datetime.now(timezone.utc).isoformat()}
            errors[key] = type(error).__name__ + ': ' + str(error)
    result = parse_observations(raws.get('page'), raws.get('moisture'), raws.get('cushion'),
        race_id=race_id, venue=venue, race_date=race_date, captures=captures)
    result['retrieval_errors'] = errors
    result['raw_directory'] = str(raw_dir.resolve())
    _save_json(raw_dir / 'source-manifest.json', {'captures': captures, 'errors': errors})
    _save_json(out, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--race-id', required=True)
    parser.add_argument('--venue', required=True)
    parser.add_argument('--race-date', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--raw-dir', type=Path)
    parser.add_argument('--timeout', type=float, default=15)
    args = parser.parse_args()
    result = fetch_observations(race_id=args.race_id, venue=args.venue, race_date=args.race_date,
        out=args.out, raw_dir=args.raw_dir, timeout=args.timeout)
    print(json.dumps({'race_id': result['race_id'], 'status': result['status'], 'out': str(args.out),
        'moisture': result['moisture']['status'], 'cushion': result['cushion']['status'],
        'retrieval_errors': result['retrieval_errors']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
