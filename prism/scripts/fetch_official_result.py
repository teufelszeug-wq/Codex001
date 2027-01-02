"""Read final horse-number and frame-quinella payouts for a verified JRA/NAR race."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from unicodedata import normalize
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml import html
from fetch_jra_racecard import (MAX_SOURCE_BYTES, racecard_identity as jra_identity,
                               read_jra, validate_source_byte_limit)
from fetch_nar_racecard import racecard_identity as nar_identity, VENUES
from jra_forecast_card import date_digits, nodes, number, text
from storage_policy import assess_settlement_storage, load_storage_policy

TYPES = {'単勝': ('WIN', 1), '複勝': ('PLACE', 1), '馬連': ('QUINELLA', 2), '馬連複': ('QUINELLA', 2),
         '馬単': ('EXACTA', 2), '馬連単': ('EXACTA', 2), 'ワイド': ('WIDE', 2), '3連複': ('TRIO', 3),
         '三連複': ('TRIO', 3), '3連単': ('TRIFECTA', 3), '三連単': ('TRIFECTA', 3),
         '枠連': ('FRAME', 2), '枠連複': ('FRAME', 2)}
REFUNDED = {'取消', '出走取消', '除外', '競走除外'}
NAR_UNRANKED_STATUSES = frozenset({'中止', '競走中止', '失格'})


class OfficialResultPending(ValueError):
    """The verified official selection explicitly has no published result yet."""

    def __init__(self, race_id, source_snapshot=None):
        super().__init__('official NAR result is not yet published')
        self.race_id = race_id
        self.source_snapshot = source_snapshot


def _nar_result_pending(page):
    message = re.sub(r'\s+', '', page.text_content())
    return ('ご指定のレース成績の情報がありません' in message
            and not any(nodes(page, name) for name in ('raceTitle', 'gradeTable', 'newRefundTable')))


def verify_pending_source(pending):
    """Validate retained no-result evidence without inventing a final result."""
    snapshot = pending.source_snapshot
    if not isinstance(snapshot, dict):
        raise ValueError('pending official result raw source required')
    raw = Path(snapshot['raw_path']).read_bytes()
    if sha256(raw).hexdigest() != snapshot.get('sha256'):
        raise ValueError('pending official result raw source hash mismatch')
    metadata = json.loads(Path(snapshot['metadata_path']).read_text(encoding='utf-8'))
    if metadata != {key: value for key, value in snapshot.items() if key != 'metadata_path'}:
        raise ValueError('pending official result capture metadata mismatch')
    day, venue_code, race_no = nar_identity(snapshot['official_url'], result=True)
    race_id = f'{day.replace("-", "")}-NAR-{VENUES[venue_code][1]}-{race_no:02d}'
    if pending.race_id != race_id or snapshot.get('race_id') != race_id:
        raise ValueError('pending official result race identity mismatch')
    if nar_identity(snapshot['requested_url'], result=True) != (day, venue_code, race_no):
        raise ValueError('pending official result request identity mismatch')
    observed = datetime.fromisoformat(snapshot['captured_at'])
    if observed.tzinfo is None:
        raise ValueError('pending official result observation timestamp requires timezone')
    page = html.fromstring(raw.decode(snapshot['encoding'], errors='strict'))
    if not _nar_result_pending(page):
        raise ValueError('pending official result message missing from retained source')
    return True


def payout(label, legs, amount):
    kind, length = TYPES[label]
    legs = normalize('NFKC', legs)
    if not re.fullmatch(r'\d{1,2}(?:\s*[-–−]\s*\d{1,2})*', legs):
        raise ValueError(f'unreadable official {label} combination')
    numbers = [int(value) for value in re.findall(r'\d+', legs)]
    yen = number(amount.replace(',', ''), r'(\d+)\s*円')
    if (len(numbers) != length or (kind != 'FRAME' and len(set(numbers)) != length) or
            not yen or min(numbers) < 1 or (kind == 'FRAME' and max(numbers) > 8)):
        raise ValueError(f'invalid official {label} payout')
    return {'type': kind, 'frame_nos' if kind == 'FRAME' else 'horse_nos': numbers, 'payout_per_100_yen': yen}


def finish(position, horse_no, name, frame=None):
    horse_no = number(normalize('NFKC', horse_no), r'(\d{1,2})')
    place = number(normalize('NFKC', position), r'(\d{1,2})(?:\s*(?:着|同着))?')
    if not horse_no or not name or place == 0 or not position:
        raise ValueError('incomplete official finisher identity')
    result = {'horse_no': horse_no, 'horse_name': name, 'finish': place, 'status': position}
    if frame not in (None, ''):
        frame_no = number(normalize('NFKC', frame), r'[^0-9]*([1-8])[^0-9]*')
        if frame_no is None:
            raise ValueError('invalid official frame identity')
        result['frame_no'] = frame_no
    return result


def parse_jra(page, identity, *, include_frames=True):
    date, venue, venue_id, meeting, day, race = identity
    headers = nodes(page, 'race_header')
    if len(headers) != 1:
        raise ValueError('official JRA result header required')
    heading = text(headers[0], 'date')
    number_alt = headers[0].xpath('.//img[contains(@alt,"レース")]/@alt')
    if (date_digits(heading).replace('-', '') != date or f'{meeting}回{venue}{day}日' not in heading or
            f'{race}レース' not in number_alt):
        raise ValueError('JRA result header does not match requested race')
    tables = page.xpath('//table[thead//th[@class="place"] and thead//th[@class="horse"]]')
    # JRA publishes a separate refund_unit.restoration for scratched runners.
    # It is an explanatory refund notice, not a second dividend table.
    units = []
    for unit in nodes(page, 'refund_unit'):
        if 'restoration' in (unit.get('class') or '').split():
            labels = [label.xpath('normalize-space(.)') for label in unit.xpath('.//li/dl/dt')]
            if labels != ['返還']:
                raise ValueError('unrecognized JRA restoration notice')
        else:
            units.append(unit)
    if len(tables) != 1 or len(units) != 1:
        raise ValueError('final JRA finish and payout tables required')
    finishers = []
    for row in tables[0].xpath('./tbody/tr[td]'):
        frame = None
        if include_frames:
            labels = row.xpath('.//td[@class="waku"]//img/@alt')
            frame = labels[0] if labels else text(row, 'waku')
        finishers.append(finish(*(text(row, key) for key in ('place', 'num', 'horse')), frame))
    payouts = []
    for item in units[0].xpath('.//li[dl/dt]'):
        label = item.xpath('normalize-space(./dl/dt)')
        if label in TYPES and (include_frames or TYPES[label][0] != 'FRAME'):
            for line in nodes(item, 'line'):
                legs, amount = text(line, 'num'), text(line, 'yen')
                if legs in {'', '－', '-'} and amount in {'', '－', '-'}:
                    continue
                payouts.append(payout(label, legs, amount))
    return f'{date}-JRA-{venue_id}-{race:02d}', finishers, payouts


def parse_nar(page, identity, *, include_frames=True):
    date, venue_code, race = identity
    venue, venue_id = VENUES[venue_code]
    headers = nodes(page, 'raceTitle')
    if len(headers) != 1:
        raise ValueError('official NAR result header required')
    headings = headers[0].getparent().xpath('./h4')
    heading = re.sub(r'\s+', '', text(headings[0])) if headings else ''
    if date_digits(heading) != date or f'{venue}第{race}競走競走成績' not in heading:
        raise ValueError('NAR result header does not match requested race')
    grades, dividends = nodes(page, 'gradeTable'), nodes(page, 'newRefundTable')
    if len(grades) != 1 or len(dividends) != 1:
        raise ValueError('final NAR finish and payout tables required')
    finishers = []
    for row in grades[0].xpath('./table/tbody/tr[td]|./tbody/tr[td]'):
        cells = row.xpath('./td')
        if len(cells) < 4:
            raise ValueError('incomplete NAR finisher row')
        position = text(cells[0])
        # NAR leaves the rank blank for a nonfinisher and publishes its status
        # in the margin column. Retain that explicit official status; an empty
        # rank without a recognized status remains an incomplete identity.
        margin = text(row, 'l')
        if not position and margin in NAR_UNRANKED_STATUSES:
            position = margin
        finishers.append(finish(position, text(cells[2]), text(cells[3]), text(cells[1]) if include_frames else None))
    payouts = []
    for table in dividends[0].xpath('.//table'):
        label = None
        for row in table.xpath('./tbody/tr|./tr'):
            cells = row.xpath('./td')
            if not cells:
                continue
            if 'title' in (cells[0].get('class') or '').split():
                label = text(cells.pop(0))
            if label in TYPES and (include_frames or TYPES[label][0] != 'FRAME'):
                legs, amount = text(cells[0]), text(row, 'refundMoney')
                if legs in {'', '－', '-'} and amount in {'', '－', '-'}:
                    continue
                payouts.append(payout(label, legs, amount))
    return f'{date.replace("-", "")}-NAR-{venue_id}-{race:02d}', finishers, payouts


class NarResultRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        nar_identity(newurl, result=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _write_once(path, payload):
    """Create evidence exclusively; a byte-identical prior capture may be reused."""
    try:
        with path.open('xb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError(f'official source evidence already exists with different bytes: {path}')


def _source_snapshot(raw_dir, race, requested_url, final_url, raw, timestamp, encoding):
    directory = Path(raw_dir)
    directory.mkdir(parents=True, exist_ok=True)
    digest = sha256(raw).hexdigest()
    raw_path = (directory / f'{digest}.html').resolve()
    _write_once(raw_path, raw)
    record = {
        'schema': 'prism.official_result_source/v1', 'race_id': race,
        'raw_path': str(raw_path), 'sha256': digest, 'official_url': final_url,
        'requested_url': requested_url, 'captured_at': timestamp, 'encoding': encoding,
        'actual_publication_time': None, 'timestamp_basis': 'observed_at_collection',
    }
    suffix = sha256(timestamp.encode('utf-8')).hexdigest()[:16]
    metadata_path = (directory / f'{digest}-{suffix}.json').resolve()
    _write_once(metadata_path, (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8'))
    return {**record, 'metadata_path': str(metadata_path)}


def _encoding_for(raw, decoded):
    # read_jra returns the response-decoded source, but not the charset header.
    # Keep a charset which reproduces that exact source for later revalidation.
    for encoding in ('cp932', 'utf-8-sig', 'utf-8', 'shift_jis'):
        try:
            if raw.decode(encoding, errors='strict') == decoded:
                return encoding
        except UnicodeError:
            continue
    raise ValueError('cannot preserve the official JRA response decoding')


def fetch(url, timeout=15, raw_dir=None, *, max_source_bytes=MAX_SOURCE_BYTES):
    max_source_bytes = validate_source_byte_limit(max_source_bytes)
    snapshot = None
    host = urlsplit(url).hostname
    if host in {'jra.go.jp', 'www.jra.go.jp'}:
        identity = jra_identity(url, result=True)
        if max_source_bytes == MAX_SOURCE_BYTES:
            final_url, raw, body = read_jra(url, timeout)
        else:
            final_url, raw, body = read_jra(url, timeout, max_source_bytes=max_source_bytes)
        if len(raw) > max_source_bytes:
            raise ValueError('result source too large')
        if jra_identity(final_url, result=True) != identity:
            raise ValueError('JRA response changed result identity')
        captured_at = datetime.now(timezone.utc).isoformat()
        if raw_dir is not None:
            day, _, venue, _, _, race_no = identity
            snapshot = _source_snapshot(raw_dir, f'{day}-JRA-{venue}-{race_no:02d}',
                                        url, final_url, raw, captured_at, _encoding_for(raw, body))
        race, finishers, payouts = parse_jra(html.fromstring(body), identity)
    else:
        identity = nar_identity(url, result=True)
        request = Request(url, headers={'User-Agent': 'PRISM-Racecard-Research/0.1 (official-source reader)'})
        with build_opener(NarResultRedirect).open(request, timeout=timeout) as response:
            final_url = response.geturl()
            if nar_identity(final_url, result=True) != identity:
                raise ValueError('NAR response changed result identity')
            raw = response.read(max_source_bytes + 1)
        if len(raw) > max_source_bytes:
            raise ValueError('result source too large')
        captured_at = datetime.now(timezone.utc).isoformat()
        if raw_dir is not None:
            day, venue_code, race_no = identity
            venue = VENUES[venue_code][1]
            snapshot = _source_snapshot(raw_dir, f'{day.replace("-", "")}-NAR-{venue}-{race_no:02d}',
                                        url, final_url, raw, captured_at, 'utf-8-sig')
        page = html.fromstring(raw.decode('utf-8-sig'))
        if _nar_result_pending(page):
            day, venue_code, race_no = identity
            race_id = f'{day.replace("-", "")}-NAR-{VENUES[venue_code][1]}-{race_no:02d}'
            raise OfficialResultPending(race_id, snapshot)
        race, finishers, payouts = parse_nar(page, identity)
    record = result_record(race, finishers, payouts, final_url, raw, captured_at, normalization_version=2)
    if snapshot is not None:
        record['source_snapshot'] = snapshot
        verify_source_snapshot(record)
    return record


def verify_source_snapshot(result, *, raw_path=None, metadata_path=None, name_correction_card=None):
    """Re-read bytes and parse again; hashes alone do not validate result fields.

    Legacy results without a source snapshot remain readable by old callers.
    A caller using new snapshot evidence must invoke this verifier before use.
    """
    snapshot = result.get('source_snapshot')
    if not snapshot:
        return False
    raw = Path(raw_path or snapshot['raw_path']).read_bytes()
    if (sha256(raw).hexdigest() != snapshot['sha256'] or
            snapshot['sha256'] != result.get('source_sha256')):
        raise ValueError('official result raw source hash mismatch')
    metadata = json.loads(Path(metadata_path or snapshot['metadata_path']).read_text(encoding='utf-8'))
    if metadata != {key: value for key, value in snapshot.items() if key != 'metadata_path'}:
        raise ValueError('official result snapshot metadata mismatch')
    if (snapshot['official_url'] != result.get('official_source') or
            snapshot['race_id'] != result.get('race_id') or
            snapshot['captured_at'] != result.get('observed_at')):
        raise ValueError('official result snapshot identity or observation mismatch')
    version = result.get('normalization_version', 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError('unsupported official result normalization version')
    page = html.fromstring(raw.decode(snapshot['encoding'], errors='strict'))
    if urlsplit(snapshot['official_url']).hostname in {'jra.go.jp', 'www.jra.go.jp'}:
        identity = jra_identity(snapshot['official_url'], result=True)
        race, finishers, payouts = parse_jra(page, identity, include_frames=version >= 2)
    else:
        identity = nar_identity(snapshot['official_url'], result=True)
        race, finishers, payouts = parse_nar(page, identity, include_frames=version >= 2)
    parsed = result_record(race, finishers, payouts, snapshot['official_url'], raw, snapshot['captured_at'], normalization_version=version)
    if result.get('name_corrections'):
        if not name_correction_card or result['name_corrections'] != name_correction_card.get('name_corrections'):
            raise ValueError('result full-name corrections need their retained pre-race source')
        from resolve_official_horse_names import resolve_result_names
        parsed = resolve_result_names(parsed, name_correction_card)
    for key, value in parsed.items():
        if result.get(key) != value:
            raise ValueError(f'official result differs from captured raw source: {key}')
    return True


def verify_saved_source(result, directory, *, card=None):
    """Resolve a restored ZIP's sidecars without editing its original JSON."""
    snapshot = result.get('source_snapshot')
    if not snapshot:
        return False
    directory = Path(directory)
    digest = result.get('source_sha256')
    if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('official source hash required')
    original_raw = Path(snapshot.get('raw_path', ''))
    original_metadata = Path(snapshot.get('metadata_path', ''))
    raw_path = original_raw if original_raw.is_file() else directory / f'official-result-source-{digest}.html'
    version = result.get('normalization_version', 1)
    suffix = f'-n{version}' if version >= 2 else ''
    metadata_path = original_metadata if original_metadata.is_file() else directory / f'official-result-source-{digest}{suffix}.json'
    if not raw_path.is_file():
        raw_path = directory / 'official-sources' / f'{digest}.html'
    if not metadata_path.is_file():
        metadata_path = directory / 'official-sources' / original_metadata.name
    return verify_source_snapshot(result, raw_path=raw_path, metadata_path=metadata_path,
                                  name_correction_card=card)


def result_record(race, finishers, payouts, url, raw, timestamp, *, normalization_version=None):
    if not finishers or len({row['horse_no'] for row in finishers}) != len(finishers):
        raise ValueError('complete unique official finisher list required')
    winners = {row['horse_no'] for row in finishers if row['finish'] == 1}
    win_payouts = [row['horse_nos'][0] for row in payouts if row['type'] == 'WIN']
    if not winners or len(winners) != len(win_payouts) or winners != set(win_payouts):
        raise ValueError('official win payouts do not match all first-place finishers')
    returned = {row['horse_no'] for row in finishers if row['status'] in REFUNDED}
    starting = {row['horse_no'] for row in finishers} - returned
    if any(row['type'] != 'FRAME' and not set(row['horse_nos']) <= starting for row in payouts):
        raise ValueError('official payout refers to a missing or refunded entrant')
    frames = {}
    active = [row for row in finishers if row['horse_no'] in starting]
    for row in active:
        frame = row.get('frame_no')
        if frame is not None:
            if type(frame) is not int or not 1 <= frame <= 8:
                raise ValueError('invalid official frame identity')
            frames[frame] = frames.get(frame, 0) + 1
    seen = set()
    for row in payouts:
        frame_ticket = row['type'] == 'FRAME'
        numbers = row['frame_nos' if frame_ticket else 'horse_nos']
        if frame_ticket and (any('frame_no' not in runner for runner in active) or
                any(n not in frames for n in numbers) or numbers[0] == numbers[1] and frames.get(numbers[0], 0) < 2):
            raise ValueError('official frame payout refers to unavailable starting frame')
        unordered = row['type'] in {'FRAME', 'QUINELLA', 'WIDE', 'TRIO'}
        key = (row['type'], tuple(sorted(numbers) if unordered else numbers))
        if key in seen:
            raise ValueError('duplicate equivalent official payout')
        seen.add(key)
    version = normalization_version if normalization_version is not None else (2 if any('frame_no' in row for row in finishers) or any(row['type'] == 'FRAME' for row in payouts) else 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError('unsupported official result normalization version')
    record = {
        'schema': 'prism.official_result/v1', 'race_id': race, 'official_source': url,
        'source_sha256': sha256(raw).hexdigest(), 'published_at': timestamp,
        # published_at is retained for legacy settlement callers. It has never
        # established the authority's actual publication time.
        'published_at_basis': 'observed_at_collection', 'observed_at': timestamp,
        'actual_publication_time': None, 'finishers': finishers, 'payouts': payouts,
        'refunded_horse_nos': sorted(returned), 'complete_payout_types': sorted({row['type'] for row in payouts}),
        'complete_payouts': False,
    }
    if version >= 2:
        record['normalization_version'] = version
    return record


def main():
    parser = argparse.ArgumentParser()
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--url')
    operation.add_argument('--verify-result', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--config', type=Path, help='Shared operations storage policy; defaults to the common configuration')
    parser.add_argument('--source-directory', type=Path)
    parser.add_argument('--card', type=Path)
    parser.add_argument('--raw-dir', type=Path,
                        help='Preserve immutable official HTML and capture metadata beside the result')
    args = parser.parse_args()
    if args.verify_result:
        result = json.loads(args.verify_result.read_text(encoding='utf-8'))
        card = json.loads(args.card.read_text(encoding='utf-8')) if args.card else None
        verified = verify_saved_source(result, args.source_directory or args.verify_result.parent, card=card)
        print(json.dumps({'raw_source_verified': verified, 'race_id': result['race_id'],
                          'actual_publication_time': result.get('actual_publication_time')}))
        return
    if args.out is None:
        parser.error('--out is required when fetching')
    # Reject an already occupied output before a new raw capture or request.
    if args.out.exists() or args.out.is_symlink():
        raise FileExistsError(args.out)
    policy = load_storage_policy(args.config)
    destinations = [args.out.parent.absolute()]
    if args.raw_dir is not None:
        destinations.append(args.raw_dir.absolute())
    for destination in destinations:
        admission = assess_settlement_storage(destination, reserve_bytes=policy['reserve_bytes'],
                                              max_source_bytes=MAX_SOURCE_BYTES)
        if not admission['admitted']:
            admission.update(stage='official_result_prepare',
                config_path=policy.get('config_path'), policy_source=policy.get('policy_source', 'UNVERIFIED'),
                pipeline_status='OFFICIAL_RESULT_NOT_STARTED_DEFERRED_STORAGE',
                official_fetch_started=False, result_processing_started=False,
                result_created=False, raw_capture_started=False)
            print(json.dumps(admission, ensure_ascii=False))
            return 1
    result = fetch(args.url, raw_dir=args.raw_dir)
    with args.out.open('x', encoding='utf-8') as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write('\n')


if __name__ == '__main__':
    raise SystemExit(main())
