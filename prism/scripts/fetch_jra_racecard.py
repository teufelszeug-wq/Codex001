"""Fetch a user-supplied JRA official racecard URL; never invent missing runners.

HTTP retrieval is real. HTML extraction is intentionally fail-closed: if the
official markup changes or horse numbers cannot be identified, no racecard is saved.
"""
from html.parser import HTMLParser
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import parse_qs, urlencode, urlsplit
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import hashlib
import argparse
import os
from tempfile import NamedTemporaryFile

MAX_SOURCE_BYTES = 3_000_000


def validate_source_byte_limit(value):
    """Allow callers to tighten the existing raw-response limit only."""
    if type(value) is not int or not 1 <= value <= MAX_SOURCE_BYTES:
        raise ValueError(f'max_source_bytes must be a positive integer <= {MAX_SOURCE_BYTES}')
    return value


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows=[];self.row=None;self.cell=None;self.in_table=0
    def handle_starttag(self,tag,attrs):
        if tag=='table':self.in_table+=1
        elif tag=='tr' and self.in_table and self.row is None:self.row=[]
        elif tag in ('td','th') and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None:
            self.row.append(re.sub(r'\s+',' ',''.join(self.cell)).strip());self.cell=None
        elif tag=='tr' and self.row is not None:
            if self.row:self.rows.append(self.row)
            self.row=None
        elif tag=='table':self.in_table=max(0,self.in_table-1)

def extract_jra_rows(html):
    parser=TableRows();parser.feed(html)
    horses=[]
    for cells in parser.rows:
        # Racecard's initial columns are frame, horse number, horse name/trainer.
        # Require explicit horse number; never infer from row order.
        if len(cells)<4:continue
        number=cells[1].strip()
        if not re.fullmatch(r'\d{1,2}',number):continue
        horse_name=cells[2].split(' ')[0].strip()
        if not horse_name or len(horse_name)>40 or horse_name in ('馬名','取消','除外'):continue
        horses.append({'horse_no':int(number),'horse_name':horse_name,'status':'DECLARED'})
    if len(horses)<2 or len({h['horse_no'] for h in horses})!=len(horses):
        raise ValueError('cannot reliably extract official horse numbers and names; source markup needs review')
    return sorted(horses,key=lambda h:h['horse_no'])

def official_jra_url(url):
    parts=urlsplit(url)
    if (parts.scheme!='https' or parts.hostname not in ('www.jra.go.jp','jra.go.jp')
            or parts.username or parts.password or parts.port not in (None, 443)
            or not parts.path.startswith('/JRADB/')):
        raise ValueError('only JRA official HTTPS JRADB URLs allowed')
    return parts


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        official_jra_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def racecard_identity(url, *, result=False):
    parts = official_jra_url(url)
    cnames = parse_qs(parts.query).get('CNAME', [])
    prefix, path = (r'pw01sde(?:01|10)', '/JRADB/accessS.html') if result else (r'pw01dde(?:01|10)', '/JRADB/accessD.html')
    match = re.fullmatch(prefix + r'(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})/[A-F0-9]{2}',
                         cnames[0]) if len(cnames) == 1 else None
    if parts.path != path or not match:
        raise ValueError('JRA official race result URL required' if result else 'JRA official numbered racecard URL required')
    venue_code, year, meeting, day, race_no, race_date = match.groups()
    venues = dict(zip((f'{i:02d}' for i in range(1, 11)), (
        ('札幌', 'SAPPORO'), ('函館', 'HAKODATE'), ('福島', 'FUKUSHIMA'), ('新潟', 'NIIGATA'),
        ('東京', 'TOKYO'), ('中山', 'NAKAYAMA'), ('中京', 'CHUKYO'), ('京都', 'KYOTO'),
        ('阪神', 'HANSHIN'), ('小倉', 'KOKURA'),
    )))
    if venue_code not in venues or year != race_date[:4] or not 1 <= int(race_no) <= 12:
        raise ValueError('invalid JRA race identity')
    venue, venue_id = venues[venue_code]
    return race_date, venue, venue_id, int(meeting), int(day), int(race_no)


def read_jra(url, timeout=15, *, form_code=None, max_source_bytes=MAX_SOURCE_BYTES):
    max_source_bytes = validate_source_byte_limit(max_source_bytes)
    official_jra_url(url)
    data = urlencode({'cname': form_code}).encode('ascii') if form_code is not None else None
    req=Request(url,data=data,headers={'User-Agent':'PRISM-Racecard-Research/0.1 (official-source reader)'})
    with build_opener(OfficialRedirect).open(req,timeout=timeout) as response:
        final_url = response.geturl()
        official_jra_url(final_url)
        body=response.read(max_source_bytes + 1)
        if len(body)>max_source_bytes:raise ValueError('source too large')
        encoding=response.headers.get_content_charset() or 'cp932'
    return final_url, body, body.decode(encoding,errors='strict')


def fetch_jra(url, timeout=15):
    final_url, body, html = read_jra(url, timeout)
    runners=extract_jra_rows(html)
    return {'schema':'prism.official_racecard_fetch/v1','authority':'JRA',
            'official_url':final_url,'captured_at':datetime.now(timezone.utc).isoformat(),
            'source_sha256':hashlib.sha256(body).hexdigest(),'runners':runners,
            'source_verified':False,
            'note':'Retrieved from JRA domain; official HTML layout and race identity require independent validation before PRE_AVAILABLE prediction.'}


def _save_source_once(path, data):
    """Publish complete evidence atomically and never replace earlier bytes."""
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError('official racecard evidence already exists with different bytes')
    finally:
        if temporary is not None:
            temporary.unlink()


def _capture_forecast_source(directory, race, requested, final, raw, decoded, captured):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    encoding = None
    for candidate in ('cp932', 'utf-8-sig', 'utf-8', 'shift_jis'):
        try:
            if raw.decode(candidate, errors='strict') == decoded:
                encoding = candidate
                break
        except UnicodeError:
            continue
    if encoding is None:
        raise ValueError('cannot preserve the official JRA response decoding')
    raw_path = (directory / f'{digest}.html').resolve()
    _save_source_once(raw_path, raw)
    metadata = {
        'schema': 'prism.official_racecard_source/v1', 'race_id': race,
        'requested_url': requested, 'official_url': final, 'captured_at': captured.isoformat(),
        'raw_path': str(raw_path), 'sha256': digest, 'encoding': encoding,
        'actual_publication_time': None, 'timestamp_basis': 'observed_at_collection',
    }
    suffix = hashlib.sha256(captured.isoformat().encode()).hexdigest()[:16]
    metadata_path = (directory / f'{digest}-{suffix}.json').resolve()
    _save_source_once(metadata_path, (json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode())
    return {'raw_source_path': str(raw_path), 'raw_source_metadata_path': str(metadata_path)}


def verify_racecard_source(card, *, source_resolver=None):
    """Require saved source bytes; relocation needs an explicit pinned resolver."""
    raw_path = Path(card.get('raw_source_path', ''))
    metadata_path = Path(card.get('raw_source_metadata_path', ''))
    if source_resolver is None:
        if not raw_path.is_file() or not metadata_path.is_file():
            raise ValueError('official racecard raw source or capture metadata missing')
        raw = raw_path.read_bytes()
        metadata_text = metadata_path.read_text(encoding='utf-8')
    else:
        from restored_source import MAX_METADATA_BYTES, RestoredSourceResolver
        if not isinstance(source_resolver, RestoredSourceResolver):
            raise ValueError('explicit pinned RestoredSourceResolver required')
        raw = source_resolver.read(card.get('raw_source_path'), max_bytes=3_000_000)
        metadata_text = source_resolver.read(card.get('raw_source_metadata_path'),
                                             max_bytes=MAX_METADATA_BYTES).decode('utf-8')
    if hashlib.sha256(raw).hexdigest() != card.get('source_sha256'):
        raise ValueError('official racecard source bytes do not match saved SHA')
    metadata = json.loads(metadata_text)
    original_path_matches = (metadata.get('raw_path') == card.get('raw_source_path')
                             if source_resolver is not None else
                             Path(metadata.get('raw_path', '')).resolve() == raw_path.resolve())
    day, _, venue, _, _, number = racecard_identity(metadata.get('official_url', ''))
    identity = f'{day}-JRA-{venue}-{number:02d}'
    if (metadata.get('schema') != 'prism.official_racecard_source/v1'
            or identity != card.get('race_id') or metadata.get('race_id') != identity
            or racecard_identity(metadata.get('requested_url', '')) != racecard_identity(card['official_url'])
            or metadata.get('official_url') != card['official_url']
            or metadata.get('sha256') != card.get('source_sha256')
            or metadata.get('captured_at') != card.get('captured_at')
            or not original_path_matches
            or metadata.get('timestamp_basis') != 'observed_at_collection'):
        raise ValueError('official racecard capture metadata mismatch')
    observed = datetime.fromisoformat(metadata['captured_at'])
    if (observed.tzinfo is None or observed > datetime.now(timezone.utc)
            or observed >= datetime.fromisoformat(card['off_at'])):
        raise ValueError('official racecard source was not captured before off')
    raw.decode(metadata['encoding'], errors='strict')
    return True


def fetch_for_forecast(url, timeout=15, allow_unframed=False, previous_runners=(), raw_dir=None):
    from jra_forecast_card import parse_forecast_card

    identity = racecard_identity(url)
    final_url, body, html = read_jra(url, timeout)
    if racecard_identity(final_url) != identity:
        raise ValueError('JRA response changed race identity')
    captured = datetime.now(timezone.utc)
    source = {}
    if raw_dir is not None:
        day, _, venue, _, _, number = identity
        source = _capture_forecast_source(raw_dir, f'{day}-JRA-{venue}-{number:02d}',
                                          url, final_url, body, html, captured)
    card = parse_forecast_card(html, identity, captured, allow_unframed, previous_runners)
    value = {**card, 'official_url': final_url, 'source_sha256': hashlib.sha256(body).hexdigest(), **source}
    if raw_dir is not None:
        verify_racecard_source(value)
    return value

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--url',required=True);p.add_argument('--out',required=True)
    p.add_argument('--for-forecast', action='store_true', help='Verify race identity and extract forecast inputs')
    p.add_argument('--allow-unframed', action='store_true', help='Also save confirmed entries before horse numbers are published')
    args=p.parse_args()
    if args.allow_unframed and not args.for_forecast:
        p.error('--allow-unframed requires --for-forecast')
    result=fetch_for_forecast(args.url, allow_unframed=args.allow_unframed) if args.for_forecast else fetch_jra(args.url)
    with Path(args.out).open('x',encoding='utf-8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps({'runners':len(result['runners']),'captured_at':result['captured_at'],'source_sha256':result['source_sha256']}))

if __name__=='__main__':main()
