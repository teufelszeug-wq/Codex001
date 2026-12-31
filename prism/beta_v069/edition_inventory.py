"""Date-scoped editorial handoff. Counts expected races, verified cards, frozen
events, fact-only pages, and unavailable races separately. No automatic issuance.
Existing frozen versions are read-only; one selected event per race only.
"""
import argparse,json,hashlib,re
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter
from prism_beta.core import digest
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def obj(p):return json.loads(Path(p).read_text())
def stamp(s):
    t=datetime.fromisoformat(s)
    if not t.utcoffset() and t.utcoffset() is None:raise ValueError('timestamp lacks offset')
    return t
def failure(x):raise ValueError(x)
def collect(schedule,card_dirs,event_dirs,fact_receipts,asof):
    s=obj(schedule);cut=stamp(asof);d=s['date'];expected={}
    if stamp(s['checked_at'])>cut:failure('future schedule')
    for venue,vs in s['venues'].items():
        for x in vs['races']:
            rid=f"{d.replace('-','')}-NAR-{venue}-{int(x['race_no']):02d}"
            if rid in expected:failure('duplicate schedule race')
            expected[rid]=dict(x,venue=venue,race_id=rid,card_status='NOT_ACQUIRED',forecast_status='NOT_RUN',paper_status='NOT_READY',virtual_points=0,virtual_yen=0)
    cards={};refs={};event_refs={};page_refs={}
    def add(path):
        c=obj(path);rid=c['race_id'];r=expected.get(rid)
        if not r:failure('race outside schedule: '+rid)
        if c['venue']!=r['venue'] or stamp(c['post_time'])!=stamp(f"{d}T{r['post_time']}:00+09:00"):failure('race venue/post mismatch')
        if len(c['horses'])+len(c.get('official_cancelled_numbers',[]))!=r['registered']:failure('registered count mismatch')
        if len(c['horses'])!=c['expected_count'] or len({h['number'] for h in c['horses']})!=len(c['horses']):failure('runner count mismatch')
        if not c.get('result_fields_excluded') or not c.get('sources'):failure('missing preoff source')
        for z in c['sources']:
            if stamp(z['observed_at'])>min(stamp(c['post_time']),cut):failure('future source')
            if not any(re.fullmatch(r'[0-9a-f]{64}',z.get(k,'')) for k in ['sha256','capture_sha256']):failure('source without SHA')
        ss=sha(path)
        if rid in refs and refs[rid]['sha256']!=ss:failure('multiple selected revisions: '+rid)
        refs[rid]={'file':str(path),'sha256':ss};cards[rid]=c
        r.update(card_status='ACQUIRED',active=len(c['horses']),card_sha256=ss)
        if c['race_type']=='banei':r['forecast_status']='FACT_ONLY_UNSUPPORTED_MODEL'
        else:r['forecast_status']='AWAITING_FROZEN_EVENT'
        return rid,c,r
    for folder in card_dirs:
        for p in sorted(Path(folder).glob('*/card.json')):add(p)
    for folder in event_dirs:
        for hpath in sorted(Path(folder).glob('*/editorial_handoff.json')):
            ep=hpath.parent;hand=obj(hpath);meta=obj(ep/'event.json');base=ep/'frozen'
            if meta['mode']!='LIVE' or hand['mode']!='LIVE':continue
            rid,c,r=add(base/'card.json')
            if rid in event_refs:failure('more than one event chosen for '+rid)
            snap=obj(base/'snapshot.json');f=obj(base/'forecast.json');l=obj(base/'ledger.json')
            for name,k in [('card.json','card_sha256'),('forecast.json','forecast_sha256'),('ledger.json','ledger_sha256')]:
                hash_=sha(base/name)
                if snap[k]!=hash_ or hand['frozen_files'].get(name)!=hash_:failure('tampered frozen '+name)
            if not (meta['race_id']==hand['race_id']==f['race_id']==l['race_id']==rid and meta['event_id']==hand['event_id']==snap['event_id'] and meta['input_sha256']==snap['card_sha256']==r['card_sha256']):failure('frozen identity mismatch')
            if not (snap['execution']==f['run_id']==hand['forecast_execution_id']==l['forecast_run_id'] and f['common_card_hash']==l['card_hash']==digest(c) and l['forecast_hash']==digest(f)):failure('frozen run mismatch')
            post=stamp(c['post_time']);saved=stamp(snap['saved_at'])
            if not (saved<post and saved<=cut and stamp(l['created_at'])<=saved and stamp(hand['editorial_ready_at'])<=cut):failure('non-preoff receipt')
            if l['unit_yen']!=100 or not l['no_purchase'] or l['points']*100!=l['virtual_yen'] or l['points']!=sum(x['point_count'] for x in l['submissions']):failure('ledger mismatch')
            if l['points'] and any(x in f['classification'] for x in ('HOLD','NO_BETS')):failure('restricted ledger with points')
            proof=ep/'paper_proof'/'proof_manifest.json'
            proof_ready=False
            if proof.is_file():
                pm=obj(proof)
                if pm['handoff_sha256']!=sha(hpath):failure('paper not linked to handoff')
                for name,h in pm['files'].items():
                    if sha(proof.parent/name)!=h:failure('tampered paper artifact')
                proof_ready=True
            r.update(forecast_status=f['classification'],paper_status='LAYOUT_PROOF_NOT_ISSUED' if proof_ready else 'EDITORIAL_HANDOFF_READY',virtual_points=l['points'],virtual_yen=l['virtual_yen'],forecast_sha256=snap['forecast_sha256'],ledger_sha256=snap['ledger_sha256'],event_id=meta['event_id'])
            event_refs[rid]={'event_dir':str(ep),'handoff_sha256':sha(hpath),'snapshot_sha256':sha(base/'snapshot.json'),'proof_sha256':sha(proof) if proof_ready else None}
    for receipt in map(Path,fact_receipts):
        j=obj(receipt)
        if j['forecast_created'] or j['virtual_bet_created']:failure('fact-only receipt has forecast')
        for name,p in j['pages'].items():
            pp=receipt.parent/name
            if sha(pp)!=p['pdf_sha256']:failure('fact page hash mismatch')
            for rid in p['races']:
                if rid not in cards or cards[rid]['race_type']!='banei' or j['source_card_sha256'][rid]!=refs[rid]['sha256'] or rid in page_refs:failure('fact page wrong revision or duplicate')
                expected[rid]['paper_status']='FACT_ONLY_LAYOUT_PROOF_NOT_ISSUED';page_refs[rid]={'file':str(pp),'sha256':p['pdf_sha256']}
    rows=sorted(expected.values(),key=lambda r:(r['venue'],r['race_no']))
    total=len(rows); acquired=len(cards);paper=sum('PROOF' in r['paper_status'] for r in rows)
    return dict(version='0.6.9-daily.1',date=d,asof=asof,schedule_sha256=sha(schedule),expected_races=total,expected_registered=sum(r['registered'] for r in rows),acquired_races=acquired,acquired_active=sum(len(c['horses']) for c in cards.values()),frozen_events=len(event_refs),fact_only_cards=sum(c['race_type']=='banei' for c in cards.values()),proof_races=paper,missing_card_races=total-acquired,virtual_points=sum(r['virtual_points'] for r in rows),virtual_yen=sum(r['virtual_yen'] for r in rows),status='PARTIAL_EDITION_INPUT_READY_NOT_ISSUED' if acquired<total else 'ALL_CARDS_PRESENT_REVIEW_REQUIRED_NOT_ISSUED',full_edition_issued=False,rows=rows,card_refs=refs,event_refs=event_refs,fact_page_refs=page_refs)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--schedule',required=True);p.add_argument('--cards',nargs='*',default=[]);p.add_argument('--events',nargs='*',default=[]);p.add_argument('--fact-receipts',nargs='*',default=[]);p.add_argument('--asof',default=None);p.add_argument('--out',required=True);a=p.parse_args()
 now=a.asof or datetime.now(timezone.utc).isoformat()
 data=collect(a.schedule,a.cards,a.events,a.fact_receipts,now)
 with Path(a.out).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
 print({k:v for k,v in data.items() if k not in ('rows','card_refs','event_refs','fact_page_refs')})
