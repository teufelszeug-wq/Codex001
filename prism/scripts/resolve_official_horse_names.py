"""Resolve shortened JRA display names against a race-specific official table."""
import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from lxml import html


def aware(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('offset-aware source capture time required')
    return result


def resolve_names(card, source_bytes, source_url, source_captured_at):
    url = urlsplit(source_url)
    if url.scheme != 'https' or url.hostname not in {'jra.go.jp', 'www.jra.go.jp'} or not url.path.startswith('/news/') or url.username or url.password or url.port:
        raise ValueError('official JRA news source required')
    captured = aware(source_captured_at)
    if captured >= aware(card['off_at']):
        raise ValueError('name source was not captured before off')
    root = html.fromstring(source_bytes.decode('cp932', errors='strict'))
    text = ' '.join(root.text_content().split())
    race_name = re.sub(r'^第\d+回\s*', '', card['race_name']).strip()
    if race_name not in text or card['race_date'][:4] not in text:
        raise ValueError('name source does not identify the race and year')
    candidates = {}
    for table in root.xpath('//table'):
        current_frame = None
        for row in table.xpath('.//tr'):
            cells = row.xpath('./th|./td')
            values = [' '.join(cell.text_content().split()) for cell in cells]
            if len(values) >= 3 and re.fullmatch(r'[1-8]', values[0]) and values[1].isdigit():
                current_frame = int(values[0]); number = int(values[1]); name = values[2]
            elif current_frame and len(values) >= 2 and values[0].isdigit():
                number = int(values[0]); name = values[1]
            else:
                continue
            if 1 <= number <= 24 and name and not name.isdigit():
                candidates.setdefault((current_frame, number), set()).add(name)
    output = deepcopy(card)
    changes = []
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    for horse in output['runners']:
        names = candidates.get((horse['frame_no'], horse['horse_no']), set())
        old = horse['horse_name']
        matching = {name for name in names if name == old or (name.startswith(old) and len(name) > len(old))}
        if len(matching) > 1:
            raise ValueError('ambiguous official full name')
        if not matching:
            continue
        full = next(iter(matching))
        if full != old:
            horse['horse_name'] = full
            changes.append({'horse_no': horse['horse_no'], 'frame_no': horse['frame_no'],
                'horse_id': horse.get('horse_id'), 'original_display_name': old, 'official_full_name': full,
                'source_url': source_url, 'source_sha256': source_hash,
                'source_captured_at': source_captured_at, 'availability_basis': 'OBSERVED_AT_FETCH'})
    if changes:
        output['name_corrections'] = output.get('name_corrections', []) + changes
        output['original_card_sha256'] = hashlib.sha256(json.dumps(card, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        output['captured_at'] = max(aware(card['captured_at']), captured).isoformat()
    return output


def carry_forward_names(card, previous):
    """Keep a source-verified full name during odds/weight refreshes.

    Resolve only the exact shortened/full pair already recorded for this race,
    numbered slot and official horse ID. A different horse or another name is
    an identity error, not a spelling correction.
    """
    corrections = previous.get('name_corrections', [])
    if not corrections:
        return card
    if card['race_id'] != previous['race_id']:
        raise ValueError('name correction race identity mismatch')
    output = deepcopy(card)
    for correction in corrections:
        source = urlsplit(correction['source_url'])
        if (source.scheme != 'https' or source.hostname not in {'jra.go.jp', 'www.jra.go.jp'}
                or source.username or source.password or source.port or not source.path.startswith('/news/')
                or not re.fullmatch(r'[a-f0-9]{64}', correction['source_sha256'])
                or aware(correction['source_captured_at']) > aware(card['captured_at'])
                or aware(correction['source_captured_at']) >= aware(previous['off_at'])):
            raise ValueError('unverified or unavailable full-name correction')
        number = correction['horse_no']
        old = next((row for row in previous['runners'] if row['horse_no'] == number), None)
        fresh = next((row for row in output['runners'] if row['horse_no'] == number), None)
        if not fresh:
            continue
        if (not old or not correction.get('horse_id') or
                fresh.get('horse_id') != old.get('horse_id') or fresh.get('horse_id') != correction['horse_id']
                or fresh.get('frame_no') != correction['frame_no']
                or old['horse_name'] != correction['official_full_name']
                or fresh['horse_name'] not in {correction['original_display_name'], correction['official_full_name']}):
            raise ValueError('full-name correction horse identity mismatch')
        fresh['horse_name'] = correction['official_full_name']
    output['name_corrections'] = deepcopy(corrections)
    return output


def resolve_result_names(result, previous):
    """Resolve the identical JRA display abbreviation at settlement time.

    The result collector has already verified the race. This joins only its
    horse number and exact published display name to a pre-off correction;
    it does not infer a new horse identity from a similar name.
    """
    if not previous.get('name_corrections'):
        return result
    if result['race_id'] != previous['race_id']:
        raise ValueError('result full-name correction race identity mismatch')
    synthetic_card = deepcopy(previous)
    synthetic_card['captured_at'] = result['published_at']
    names = {row['horse_no']: row['horse_name'] for row in result['finishers']}
    synthetic_card['runners'] = [{**row, 'horse_name': names[row['horse_no']]}
        for row in previous['runners'] if row['horse_no'] in names]
    resolved = carry_forward_names(synthetic_card, previous)
    full = {row['horse_no']: row['horse_name'] for row in resolved['runners']}
    output = deepcopy(result)
    for row in output['finishers']:
        row['horse_name'] = full.get(row['horse_no'], row['horse_name'])
    output['name_corrections'] = deepcopy(previous['name_corrections'])
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--card', type=Path, required=True)
    parser.add_argument('--supplement-html', type=Path, required=True)
    parser.add_argument('--source-url', required=True)
    parser.add_argument('--source-captured-at', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    original = json.loads(args.card.read_text())
    corrected = resolve_names(original, args.supplement_html.read_bytes(), args.source_url, args.source_captured_at)
    with args.out.open('x', encoding='utf-8') as out:
        json.dump(corrected, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'race_id': corrected['race_id'], 'name_corrections': corrected.get('name_corrections', [])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
