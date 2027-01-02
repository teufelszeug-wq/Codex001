"""Join official racecard to timestamped horse evidence without inventing features.

Requires source-backed historical observations per horse; a racecard alone is not
a calibrated prediction input. This adapter deliberately refuses empty evidence.
"""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from prism_engine.contracts import digest,validate,timestamp

def assemble_engine_input(card, evidence, *, venue, surface, distance_m,
                          direction, class_rating, barrier_count, locked_at):
    if card.get('schema') not in {'prism.official_racecard/v1', 'prism.official_racecard/v2'}:
        raise ValueError('normalized official racecard required')
    synthetic = card.get('mode') == 'SYNTHETIC'
    if card.get('source_verified') is not True and not synthetic:
        raise ValueError('official racecard identity has not been verified')
    # Use the same verified URL field as official_input_gate; never accept
    # a conflicting legacy alias or silently publish an unverified URL.
    official_url = card.get('source_url') or (card.get('official_url') if synthetic else None)
    if not isinstance(official_url, str) or not official_url.startswith('https://'):
        raise ValueError('verified official source_url required')
    if card.get('official_url') is not None and card['official_url'] != official_url:
        raise ValueError('conflicting official source URLs')
    if not isinstance(evidence,dict):
        raise ValueError('horse evidence mapping required')
    locked=timestamp(locked_at)
    if locked>=timestamp(card['off_at']):
        raise ValueError('prediction not before off')
    if timestamp(card['captured_at'])>locked:
        raise ValueError('racecard not available at prediction time')
    active=card['active_runners']
    v2 = card['schema'] == 'prism.official_racecard/v2'
    stage = card.get('declaration_stage', 'DRAW_CONFIRMED')
    if stage not in {'ENTRIES_CONFIRMED', 'DRAW_CONFIRMED'} or not v2 and stage != 'DRAW_CONFIRMED':
        raise ValueError('declaration stage rejected')
    # Never manufacture a gate position from list order: source-backed position required.
    for horse in active:
        if stage == 'DRAW_CONFIRMED' and not v2 and type(horse.get('barrier_no')) is not int:
            raise ValueError('official barrier position required; list order is not evidence')
    ids={str(r['horse_id']) if v2 else str(r['horse_no']) for r in active}
    # A set comparison alone silently collapses duplicate official horse numbers.
    if len(ids)!=len(active):
        raise ValueError('duplicate horse number in official racecard')
    # Reject ambiguous official identities before joining evidence by horse number.
    official_ids = [str(r.get('horse_id', '')).strip() for r in active]
    if any(not horse_id for horse_id in official_ids):
        raise ValueError('official horse identity required for verified prediction')
    if len(set(official_ids)) != len(official_ids):
        raise ValueError('duplicate official horse identity')
    if set(evidence)!=ids:
        raise ValueError('complete evidence required for all active horses')
    runners=[];names={}
    for idx,horse in enumerate(active,1):
        number=str(horse['horse_id']) if v2 else str(horse['horse_no'])
        entry=deepcopy(evidence[number])
        original_evidence_hash = digest(entry)
        if not isinstance(entry,dict) or not entry.get('horse_id') or not entry.get('history'):
            raise ValueError('real horse identity and prior history required')
        if not isinstance(entry['history'],list):
            raise ValueError('history must be list')
        if not entry.get('source_url') or not entry.get('available_at'):
            raise ValueError('horse evidence provenance required')
        if timestamp(entry['available_at'])>locked:
            raise ValueError('horse evidence from future')
        # A timely evidence envelope can still contain post-cutoff observations.
        # Refuse known observation timestamps after the prediction lock.
        for observation in entry['history']:
            if not isinstance(observation, dict):
                raise ValueError('history observation must be mapping')
            # A dated race alone does not prove when its result became public.
            # Require an explicit per-observation availability timestamp.
            if not observation.get('available_at'):
                raise ValueError('history observation availability timestamp required')
            # A published observation cannot predate the event it describes.
            # Otherwise a future race result could be backdated into training.
            if observation.get('occurred_at') and timestamp(observation['available_at']) < timestamp(observation['occurred_at']):
                raise ValueError('history availability precedes occurrence')
            for field in ('available_at', 'captured_at', 'observed_at', 'race_date', 'off_at', 'occurred_at'):
                value = observation.get(field)
                if value is not None and timestamp(value)>locked:
                    raise ValueError('history observation from future: ' + field)
        # Contract validation uses race off-time as cutoff; publication is locked earlier.
        # Check every optional runner feature against the actual prediction lock.
        for feature in ('state', 'style', 'workout', 'condition', 'jockey',
                        'sectional', 'ban_ei', 'jump'):
            feature_data = entry.get(feature)
            if feature_data is None:
                continue
            if not isinstance(feature_data, dict) or not feature_data.get('available_at'):
                raise ValueError('feature availability timestamp required: ' + feature)
            if timestamp(feature_data['available_at']) > locked:
                raise ValueError('feature from future relative to prediction lock: ' + feature)
            # A backdated availability stamp must not conceal a later observation.
            for field in ('occurred_at', 'captured_at', 'observed_at'):
                value = feature_data.get(field)
                if value is None:
                    continue
                if timestamp(value) > locked:
                    raise ValueError('feature observation from future: ' + feature + '.' + field)
                if timestamp(feature_data['available_at']) < timestamp(value):
                    raise ValueError('feature availability precedes occurrence: ' + feature)
        # The canonical engine contract permits available_at but not audit-only
        # observation timestamps. Validate above, then strip those audit fields
        # from the engine payload; the source evidence remains unchanged.
        for feature in ('state', 'style', 'workout', 'condition', 'jockey',
                        'sectional', 'ban_ei', 'jump'):
            feature_data = entry.get(feature)
            if isinstance(feature_data, dict):
                for audit_field in ('occurred_at', 'captured_at', 'observed_at'):
                    feature_data.pop(audit_field, None)
        # Audit-only history timestamps are checked above, but the engine's
        # strict history contract accepts only occurred_at/available_at and
        # numerical race features. Keep original evidence intact (deepcopy).
        for observation in entry['history']:
            for audit_field in ('captured_at', 'observed_at', 'race_date', 'off_at'):
                observation.pop(audit_field, None)
        provenance = {'source_url': entry['source_url'], 'available_at': entry['available_at'], 'content_hash': original_evidence_hash}
        # Evidence must not overwrite racecard identities or the assigned barrier.
        reserved = {'horse_no', 'frame_no', 'barrier_no', 'race_id', 'mode', 'schema', 'provenance'}
        overlap = reserved.intersection(entry)
        if overlap:
            raise ValueError('horse evidence overrides racecard fields: ' + ','.join(sorted(overlap)))
        horse_id=str(entry.pop('horse_id'))
        # Engine contract requires string IDs. Normalize after the source
        # identity check, preserving the original evidence via deepcopy.
        # Prevent a correctly numbered evidence row from silently naming a
        # different horse. Historical features must belong to the official runner.
        official_id = horse.get('horse_id')
        # Horse-number-only joins cannot prove identity when official IDs are absent.
        # Fail closed instead of publishing a possibly misattributed prediction.
        if official_id is None or str(official_id).strip() == '':
            raise ValueError('official horse identity required for verified prediction')
        if str(official_id) != str(horse_id):
            raise ValueError('horse evidence identity mismatch; conflicts with official racecard')
        entry.pop('source_url');entry.pop('available_at')
        # Normalize identities for uniqueness: 123 and '123' denote one horse.
        # Keep the original ID type in the engine payload for compatibility.
        if str(horse_id) in {str(existing_id) for existing_id in names}:
            raise ValueError('duplicate horse identity')
        names[horse_id]=horse['horse_name']
        runners.append({'horse_id':horse_id,'horse_no':horse.get('horse_no'),
                        'frame_no':horse.get('frame_no'),
                        'barrier_no':horse.get('barrier_no', horse.get('horse_no')) if stage == 'DRAW_CONFIRMED' else None,
                        'carried_weight':entry.pop('carried_weight'),
                        'history':entry.pop('history'),'provenance': provenance,**entry})
    raw={'schema':'prism.engine.raw/v2','mode':'SYNTHETIC' if synthetic else 'PRE_AVAILABLE',
         'race':{'race_id':card['race_id'],'venue':venue,'surface':surface,
                 'distance_m':distance_m,'direction':direction,
                 'class_rating':class_rating,'cutoff':locked_at,
                 'barrier_count':barrier_count,'declaration_stage':stage},
         'runners':runners,
         'source':{'source_id':official_url,'available_at':card['captured_at'],
                   'content_hash':'','racecard_sha256':digest(card)}}
    raw['source']['content_hash']=digest({k:v for k,v in raw.items() if k!='source'})
    validate(raw)
    return raw,names
