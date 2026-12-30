"""Separate official post-race incident records; no backfill into past forecasts."""
from __future__ import annotations
import json,datetime
from shared_store import SharedStore,time
from prism_beta.core import digest
from urllib.parse import urlparse
def ingest_incidents(store:SharedStore,record):
    if urlparse(record['source']).hostname not in ('www.jra.go.jp','jra.go.jp','www.keiba.go.jp','sp.keiba.go.jp'):raise ValueError('official source required')
    if time(record['observed_at'])<=time(record['race_post_time']):raise ValueError('postrace source observed before off')
    if not record.get('events'):raise ValueError('no events')
    key=record['race_id']+'/official_incidents'; seen=set()
    for e in record['events']:
        if e['event_id'] in seen or not e['description'] or not e['subject'].get('horse_number'):raise ValueError('event identity')
        seen.add(e['event_id'])
        victims=e.get('affected_horses',[])
        if any(not x.get('horse_number') or x['horse_number']==e['subject']['horse_number'] for x in victims):raise ValueError('affected and subject must not overlap')
    raw=json.dumps(record,sort_keys=True,ensure_ascii=False).encode()
    return store.put(key,digest(record),raw,source=record['source'],observed_at=record['observed_at'],data_as_of=record['observed_at'])
def for_forecast(record,forecast_post_time,as_of,horse_id):
    # Use only incidents in an earlier race, observed before forecast creation.
    if time(record['race_post_time'])>=time(forecast_post_time) or time(record['observed_at'])>time(as_of):return []
    return [dict(event_id=e['event_id'],role='SUBJECT' if e['subject'].get('horse_id')==horse_id else 'AFFECTED',description=e['description'],source=record['source'],prior_race_id=record['race_id']) for e in record['events'] if e['subject'].get('horse_id')==horse_id or any(x.get('horse_id')==horse_id for x in e.get('affected_horses',[]))]
