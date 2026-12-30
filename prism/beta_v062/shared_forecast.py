"""Offline common-data ingest and specialist reproduction; past races remain retrospective."""
import argparse,json
from pathlib import Path
from datetime import date,datetime,timezone
from shared_store import SharedStore,time,sha
from specialist_rules import F,digest

def validate_bundle(b):
    c=json.loads(b);card=c['card'];heads=card['horses']
    if c['race_id']!=card['race_id'] or not heads or len({x['number'] for x in heads})!=len(heads):raise ValueError('race/field mismatch')
    if time(c['recorded_at'])>=time(card['post_time']):raise ValueError('not frozen before off')
    cutoff=date.fromisoformat(card['post_time'][:10])
    if any(date.fromisoformat(r['date'])>=cutoff for x in heads for r in x['past_runs']):raise ValueError('target/future history')
    if not c.get('classification','').startswith('PRE_OFF_COMMON_FACTS'):raise ValueError('not a pre-off archived common bundle')
    expected=[(h['number'],h['name']) for h in heads]
    for field,key in [('expanded_history','rows'),('sectional_evidence','rows'),('condition_evidence','entries'),('preratings','rows')]:
        if [(h['number'],h['name']) for h in c[field][key]]!=expected:raise ValueError('incomplete shared '+field)
    return c

def ingest(s,file,revision):
    b=Path(file).read_bytes();c=validate_bundle(b);key=c['race_id']+'/common'
    record=s.put(key,revision,b,source='archived common bundle: '+Path(file).name,observed_at=c['recorded_at'],data_as_of=c['recorded_at'],validator=validate_bundle)
    return record

def replay(s,race,revision,annual_revision=None):
    record=s.get(race+'/common',revision)
    if record is None:raise FileNotFoundError('shared common data absent; central collector must import the correct revision')
    c=validate_bundle(record.payload)
    if c['race_id']!=race:raise ValueError('wrong race')
    expected=[(h['number'],h['name']) for h in c['card']['horses']]
    context=None
    if annual_revision:
        cached=s.get(race+'/annual_context',annual_revision)
        if cached is None:raise FileNotFoundError('annual context absent; run annual_read once')
        context=json.loads(cached.payload)
        if context['common_sha256']!=record.digest or context['race_id']!=race or context['strict_prior_date']!=c['card']['post_time'][:10]:raise ValueError('annual context revision mismatch')
    readers={}
    for role,fn in F.items():
        data=json.loads(record.payload) # each reader independently receives identical immutable input
        # Every specialist has the same prior-history reference. v058 scoring formula remains frozen.
        if context is not None:data['annual_context_reference']=context
        input_digest=digest(data)
        result=fn(data)
        if digest(data)!=input_digest:raise RuntimeError('specialist modified common data')
        if [(x['number'],x['name']) for x in result['rows']]!=expected:raise ValueError('incomplete output: '+role)
        readers[role]=result
    return dict(classification='ARCHIVE_REPLAY_NOT_NEW_PREOFF_FORECAST',race_id=race,revision=revision,common_sha256=record.digest,reader_count=len(readers),field_size=len(expected),readers=readers,source_observed_at=record.observed_at,source_data_as_of=record.data_as_of,run_at=datetime.now(timezone.utc).isoformat(),network_requests=0,annual_reference_revision=annual_revision,annual_reference_used_for_scoring=False,annual_context=context)

def main():
    p=argparse.ArgumentParser();p.add_argument('--store',required=True,help='external durable shared dataset path');sp=p.add_subparsers(dest='cmd',required=True)
    a=sp.add_parser('ingest');a.add_argument('file');a.add_argument('--revision',required=True)
    a=sp.add_parser('replay');a.add_argument('race');a.add_argument('--revision',required=True);a.add_argument('--out',required=True);a.add_argument('--annual-revision')
    a=sp.add_parser('stats')
    a=p.parse_args();s=SharedStore(a.store)
    if a.cmd=='ingest':
        r=ingest(s,a.file,a.revision);print(r.key,r.revision,r.digest)
    elif a.cmd=='replay':
        r=replay(s,a.race,a.revision,a.annual_revision)
        with Path(a.out).open('x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2)
        print(r['reader_count'],r['field_size'],r['network_requests'],r['common_sha256'])
    else:print(json.dumps(s.stats()))
if __name__=='__main__':main()
