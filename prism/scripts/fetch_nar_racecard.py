"""Fetch and verify a numbered pre-race NAR racecard."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml import html as lxml_html
from jra_forecast_card import JST, nodes, number, text

VENUES = {
    3: ('帯広', 'OBIHIRO'), 4: ('旭川', 'ASAHIKAWA'), 5: ('門別', 'MONBETSU'),
    6: ('札幌', 'SAPPORO'), 10: ('盛岡', 'MORIOKA'), 11: ('水沢', 'MIZUSAWA'),
    18: ('浦和', 'URAWA'), 19: ('船橋', 'FUNABASHI'), 20: ('大井', 'OI'),
    21: ('川崎', 'KAWASAKI'), 22: ('金沢', 'KANAZAWA'), 23: ('笠松', 'KASAMATSU'),
    24: ('名古屋', 'NAGOYA'), 27: ('園田', 'SONODA'), 28: ('姫路', 'HIMEJI'),
    31: ('高知', 'KOCHI'), 32: ('佐賀', 'SAGA'),
}
NAR_ORIGIN = 'https://www.keiba.go.jp'
MAX_SOURCE_BYTES = 3_000_000
PROFILE_TYPES = {
    'jockey': ('RiderMark', 'k_riderLicenseNo', 'NAR_RIDER_LICENSE_NUMBER'),
    'trainer': ('TrainerMark', 'k_trainerLicenseNo', 'NAR_TRAINER_LICENSE_NUMBER'),
}


def profile_fields(links, role):
    """Read an opaque NAR license only from that role's current-race link.

    A displayed name, horse lineage code, JRA profile key, or historical rider
    is never a substitute for this official query attribute. Preserve leading
    zeroes; do not infer an identity when the URL or role is unconfirmed.
    """
    endpoint, parameter, identity_type = PROFILE_TYPES[role]
    profiles = {}
    for link in links:
        try:
            parts = urlsplit(urljoin(NAR_ORIGIN + '/KeibaWeb/TodayRaceInfo/DebaTable', link.get('href', '')))
            if (parts.scheme != 'https' or parts.hostname != 'www.keiba.go.jp'
                    or parts.username or parts.password or parts.port not in (None, 443)
                    or parts.path != '/KeibaWeb/DataRoom/' + endpoint or parts.fragment):
                continue
            query = parse_qs(parts.query, keep_blank_values=True)
            values = query.get(parameter, [])
            if set(query) != {parameter} or len(values) != 1 or not re.fullmatch(r'[0-9]{1,8}', values[0]):
                continue
        except ValueError:
            continue
        license_no = values[0]
        profiles[license_no] = {
            'id': license_no, 'authority': 'NAR', 'type': identity_type,
            'license_number': license_no, 'extracted_from': 'HREF_QUERY',
            'source_url': NAR_ORIGIN + '/KeibaWeb/DataRoom/' + endpoint + '?' + urlencode({parameter: license_no}),
        }
    # Multiple role profiles in a single current-race cell cannot be resolved
    # from names; leave this identity unconfirmed rather than select one.
    profile = next(iter(profiles.values())) if len(profiles) == 1 else None
    return {role + '_id': profile['id'] if profile else None, role + '_identity': profile}


def current_carried_weight(parts):
    """Read the second runner row's rider column, never a prior-start row."""
    if len(parts) < 2 or len(parts[1]) < 4:
        return None
    cells = parts[1]
    # Bind the otherwise unclassed weight cell to the official demographics
    # preceding it. A changed table layout must not turn a historic weight,
    # odds, body weight or birth date into the current assigned weight.
    if (not re.fullmatch(r'(?:牡|牝|セン|セ|騙)\s*\d{1,2}', text(cells[0]))
            or not re.fullmatch(r'\d{2}\.\d{2}生', text(cells[2]))):
        return None
    value = re.fullmatch(r'([1-9]\d{1,3}(?:\.\d)?)(?:\s+\d+-\d+-\d+-\d+)?', text(cells[3]))
    return float(value[1]) if value else None


def racecard_identity(url, *, result=False):
    parts = urlsplit(url)
    path = '/KeibaWeb/TodayRaceInfo/' + ('RaceMarkTable' if result else 'DebaTable')
    if (parts.scheme != 'https' or parts.hostname != 'www.keiba.go.jp'
            or parts.path != path
            or parts.username or parts.password or parts.port not in (None, 443)
            or parts.fragment):
        raise ValueError('NAR official race result URL required' if result else 'NAR official numbered racecard URL required')
    query = parse_qs(parts.query, keep_blank_values=True)
    values = [query.get(key, []) for key in ('k_raceDate', 'k_babaCode', 'k_raceNo')]
    if any(len(value) != 1 for value in values):
        raise ValueError('NAR race identity is missing')
    date = datetime.strptime(values[0][0], '%Y/%m/%d').date().isoformat()
    code, race_no = (int(value[0]) for value in values[1:])
    if code not in VENUES or not 1 <= race_no <= 12:
        raise ValueError('invalid NAR race identity')
    return date, code, race_no


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if racecard_identity(newurl) != racecard_identity(req.full_url):
            raise ValueError('NAR redirect changed race identity')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def parse_past(label, name, rider, timing, date, surface):
    line = re.match(r'(?:(\d{1,2})\s+)?(\d{2}\.\d{2}\.\d{2})\s+(\S+)\s+(\d{1,2})頭\s+(\S+)\s+[左右直](\d{3,4})', label)
    if not line:
        return None
    day = datetime.strptime(line[2], '%y.%m.%d').date().isoformat()
    if day >= date:
        raise ValueError('prior start is not before the target race date')
    corners = re.search(r' (\d{1,2}(?:-\d{1,2})+) ', timing)
    positions = [int(part) for part in corners[1].split('-')] if corners else []
    jockey = re.search(r'([\w.・]+)\s+\d+(?:\.\d+)?$', rider)
    return {
        'date': day, 'venue': line[5], 'race_name': name, 'surface': surface, 'distance_m': int(line[6]),
        'going': line[3], 'finish': int(line[1]) if line[1] else None, 'field_size': int(line[4]),
        'jockey_name': jockey[1] if jockey else None, 'carried_weight': None, 'rating': None,
        'last_3f': number(timing, r'.+\s(\d{2}\.\d)', float),
        'first_call': positions[0] if positions else None,
        'fourth_corner': positions[3] if len(positions) == 4 else None,
    }


def parse_runners(page, date, surface):
    tables = page.xpath('//table[not(contains(concat(" ", normalize-space(@class), " "), " sample "))'
                        ' and (./tr/td[@class="horseNum"] or ./tbody/tr/td[@class="horseNum"])]')
    if len(tables) != 1:
        raise ValueError('official NAR runner table required')
    rows = tables[0].xpath('./tr|./tbody/tr')
    runners, frame = [], None
    for index, row in enumerate(rows):
        horse_cell = nodes(row, 'horseNum', './')
        if not horse_cell:
            continue
        frame_cell = nodes(row, 'courseNum', './')
        if frame_cell:
            frame = number(text(frame_cell[0]), r'([1-8])')
        horse_no = number(text(horse_cell[0]), r'(\d{1,2})')
        links = nodes(row, 'horseName')
        name = text(links[0]) if links else ''
        if not name or horse_no is None or frame is None or len(rows) < index + 5:
            raise ValueError('incomplete official NAR runner row')
        horse_id = re.search(r'k_lineageLoginCode=(\d+)', links[0].get('href', ''))
        jockey_links = row.xpath('./td/a[contains(concat(" ", normalize-space(@class), " "), " jockeyName ")]')
        jockey = ' '.join(''.join(jockey_links[0].xpath('./text()')).split()) if jockey_links else None
        parts = [row.xpath('./td') for row in rows[index:index + 5]]
        # The third runner row has a colspan=3 sire cell followed by the
        # trainer cell. Restrict links to that direct cell, excluding history.
        trainer_links = (parts[2][1].xpath('./a') if len(parts[2]) >= 2
                         and parts[2][0].get('colspan') == '3' else [])
        status_text = ' '.join(text(cell) for line in parts for cell in line if 'odds_weight' in cell.get('class', '') or 'info' in cell.get('class', '').split())
        status = 'SCRATCHED' if '取消' in status_text else 'EXCLUDED' if '除外' in status_text else 'DECLARED'
        odds = re.match(r'(\d+(?:\.\d+)?)\b', text(row, 'odds_weight'))
        win_odds = float(odds[1]) if odds else None
        weigh_in = [text(cell) for cell in parts[2] if 'odds_weight' in cell.get('class', '').split()]
        body_weight = number(weigh_in[0], r'(\d{3})\s*(?:[（(][+-]?\d+[)）])?') if weigh_in else None
        history = []
        if all(len(line) >= 5 for line in parts[:4]):
            for cells in zip(*(line[-5:] for line in parts[:4])):
                if start := parse_past(*(text(cell) for cell in cells), date, surface):
                    history.append(start)
        runners.append({
            'horse_no': horse_no, 'horse_name': name, 'horse_id': horse_id[1] if horse_id else None,
            'frame_no': frame, 'status': status, 'jockey_name': jockey,
            **profile_fields(jockey_links, 'jockey'), **profile_fields(trainer_links, 'trainer'),
            'carried_weight': current_carried_weight(parts), 'official_rating': None,
            'win_odds': win_odds if win_odds and win_odds >= 1 else None,
            'body_weight': body_weight,
            'pedigree': {
                'sire': text(parts[2][0]) or None,
                'damsire': text(parts[4][0]).strip('（）()') or None,
            },
            'history': sorted(history, key=lambda start: start['date'], reverse=True),
        })
    numbers = sorted(runner['horse_no'] for runner in runners)
    if not numbers or numbers != list(range(1, len(runners) + 1)) or len(runners) > 24:
        raise ValueError('official NAR runner numbers are incomplete or duplicated')
    return sorted(runners, key=lambda runner: runner['horse_no'])


def parse_card(body, identity, captured_at):
    page = lxml_html.fromstring(body.decode('utf-8-sig'))
    date, venue_code, race_no = identity
    venue, venue_id = VENUES[venue_code]
    titles = nodes(page, 'raceTitle')
    if len(titles) != 1:
        raise ValueError('official NAR race header required')
    title = titles[0]
    headers = title.getparent().xpath('./h4')
    heading = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日\([^)]+\)(.+?)第(\d{1,2})競走(\d{1,2}):(\d{2})発走',
                        re.sub(r'\s+', '', text(headers[0])).replace('（', '(').replace('）', ')') if headers else '')
    if not heading or heading[4] != venue or int(heading[5]) != race_no:
        raise ValueError('NAR race header does not match the requested race identity')
    year, month, day = (int(part) for part in heading.groups()[:3])
    off_at = datetime(year, month, day, int(heading[6]), int(heading[7]), tzinfo=JST)
    if off_at.date().isoformat() != date or captured_at.tzinfo is None or captured_at >= off_at:
        raise ValueError('official card must match the race date and be captured before scheduled off')
    race_name = title.xpath('normalize-space(./h3)')
    course_text = text(title, 'dataArea')
    distance = re.search(r'(\d{3,4})\s*[ｍm]', course_text)
    if not race_name or not distance:
        raise ValueError('official NAR race name or distance missing')
    surface = 'BANEI' if venue_code == 3 else 'TURF' if '芝' in course_text else 'DIRT'
    going = re.search(r'馬場[：:]\s*([\d.]+|良|稍重|重|不良)', course_text)
    return {
        'schema': 'prism.official_racecard/v1', 'authority': 'NAR',
        'race_id': f'{date.replace("-", "")}-NAR-{venue_id}-{race_no:02d}', 'race_name': race_name,
        'race_date': date, 'venue': venue, 'race_no': race_no, 'off_at': off_at.isoformat(),
        'captured_at': captured_at.isoformat(), 'source_verified': True,
        'source_verification': 'NAR_RACECARD_IDENTITY_MATCH',
        'course': {
            'surface': surface, 'distance_m': int(distance[1]),
            'direction': 'RIGHT' if '右' in course_text else 'LEFT' if '左' in course_text else 'STRAIGHT',
        },
        'track_condition': going[1] if going else None,
        'runners': parse_runners(page, date, surface),
    }


def _save_source_once(path, body):
    """Publish complete evidence atomically and never replace earlier bytes."""
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != body:
                raise ValueError('official NAR evidence already exists with different bytes or a symlink')
    finally:
        if temporary is not None:
            temporary.unlink()


def _capture_forecast_source(directory, requested_url, final_url, body, captured_at):
    """Retain NAR response bytes before parsing without replacing evidence."""
    directory = Path(directory).absolute()
    if any(path.is_symlink() for path in (directory, *directory.parents)):
        raise ValueError('official NAR evidence directory symlink is forbidden')
    directory = directory.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    digest = sha256(body).hexdigest()
    raw_path = directory / f'{digest}.html'
    date, venue, race = racecard_identity(final_url)
    snapshot = {
        'schema': 'prism.official_source_snapshot/v1', 'authority': 'NAR',
        'race_id': f'{date.replace("-", "")}-NAR-{VENUES[venue][1]}-{race:02d}',
        'requested_url': requested_url, 'official_url': final_url,
        'captured_at': captured_at.isoformat(), 'source_sha256': digest,
        'body_path': str(raw_path), 'encoding': 'utf-8-sig',
        'mode': 'LIVE_FETCH', 'identity_verified': False,
        'response_identity_verified': True,
        'actual_publication_time': None, 'timestamp_basis': 'observed_at_collection',
    }
    metadata = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    suffix = sha256(metadata).hexdigest()[:16]
    metadata_path = directory / f'{digest}-{suffix}.json'
    _save_source_once(raw_path, body)
    _save_source_once(metadata_path, metadata)
    return {'source_evidence': snapshot, 'raw_source_path': str(raw_path),
            'raw_source_metadata_path': str(metadata_path)}


def verify_racecard_source(card, *, source_resolver=None):
    """Bind a card to its retained response, optionally in a pinned restore.

    A supplied RestoredSourceResolver reads unchanged original path strings
    through an explicit manifest/root. There is no automatic relocation.
    """
    raw_path = Path(card.get('raw_source_path', ''))
    metadata_path = Path(card.get('raw_source_metadata_path', ''))
    if source_resolver is None:
        if (raw_path.is_symlink() or metadata_path.is_symlink()
                or not raw_path.is_file() or not metadata_path.is_file()):
            raise ValueError('official NAR raw source or capture metadata missing or symlinked')
        with raw_path.open('rb') as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
        metadata = metadata_path.read_text(encoding='utf-8')
    else:
        from restored_source import MAX_METADATA_BYTES, RestoredSourceResolver
        if not isinstance(source_resolver, RestoredSourceResolver):
            raise ValueError('explicit pinned RestoredSourceResolver required')
        raw = source_resolver.read(card.get('raw_source_path'), max_bytes=MAX_SOURCE_BYTES)
        metadata = source_resolver.read(card.get('raw_source_metadata_path'),
                                        max_bytes=MAX_METADATA_BYTES).decode('utf-8')
    if not raw or len(raw) > MAX_SOURCE_BYTES or sha256(raw).hexdigest() != card.get('source_sha256'):
        raise ValueError('official NAR source bytes do not match saved SHA or byte limit')
    snapshot = json.loads(metadata)
    original_path_matches = (snapshot.get('body_path') == card.get('raw_source_path')
                             if source_resolver is not None else
                             Path(snapshot.get('body_path', '')).resolve() == raw_path.resolve())
    identity = racecard_identity(card['official_url'])
    date, venue, race = identity
    race_id = f'{date.replace("-", "")}-NAR-{VENUES[venue][1]}-{race:02d}'
    if (snapshot != card.get('source_evidence')
            or snapshot.get('schema') != 'prism.official_source_snapshot/v1'
            or snapshot.get('authority') != 'NAR' or card.get('authority') != 'NAR'
            or snapshot.get('race_id') != race_id or card.get('race_id') != race_id
            or racecard_identity(snapshot.get('requested_url', '')) != identity
            or snapshot.get('official_url') != card['official_url']
            or snapshot.get('source_sha256') != card.get('source_sha256')
            or snapshot.get('captured_at') != card.get('captured_at')
            or not original_path_matches
            or snapshot.get('encoding') != 'utf-8-sig'
            or snapshot.get('mode') != 'LIVE_FETCH'
            or snapshot.get('response_identity_verified') is not True
            or snapshot.get('timestamp_basis') != 'observed_at_collection'
            or card.get('source_verified') is not True):
        raise ValueError('official NAR capture metadata mismatch')
    observed = datetime.fromisoformat(snapshot['captured_at'])
    if (observed.tzinfo is None or observed > datetime.now(timezone.utc)
            or observed >= datetime.fromisoformat(card['off_at'])):
        raise ValueError('official NAR source was not captured before off')
    raw.decode(snapshot['encoding'], errors='strict')
    return True


def fetch_for_forecast(url, timeout=15, *, raw_dir=None):
    identity = racecard_identity(url)
    request = Request(url, headers={'User-Agent': 'PRISM-Racecard-Research/0.1 (official-source reader)'})
    with build_opener(OfficialRedirect).open(request, timeout=timeout) as response:
        final_url = response.geturl()
        if racecard_identity(final_url) != identity:
            raise ValueError('NAR response changed race identity')
        body = response.read(MAX_SOURCE_BYTES + 1)
    if len(body) > MAX_SOURCE_BYTES:
        raise ValueError('source too large')
    captured_at = datetime.now(timezone.utc)
    source = (_capture_forecast_source(raw_dir, url, final_url, body, captured_at)
              if raw_dir is not None else {})
    card = parse_card(body, identity, captured_at)
    value = {**card, 'official_url': final_url, 'source_sha256': sha256(body).hexdigest(), **source}
    if raw_dir is not None:
        verify_racecard_source(value)
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    card = fetch_for_forecast(args.url)
    with Path(args.out).open('x', encoding='utf-8') as target:
        json.dump(card, target, ensure_ascii=False, indent=2)
        target.write('\n')
    print(json.dumps({'race_id': card['race_id'], 'runners': len(card['runners']), 'captured_at': card['captured_at']}))


if __name__ == '__main__':
    main()
