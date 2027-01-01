"""Retrospective official result/horse-profile verification, separate date groups.
No network. Benchmarks use strictly earlier dates than each historical run.
All target reports freeze before the target outcomes are opened for diagnostics.
"""
from pathlib import Path
from datetime import datetime,date
from hashlib import sha256
from collections import Counter
import json,re,argparse
from jra_clock_reference_v070 import collect_race,reference,build_index,profile_key,write_once,digest,tx,norm,tenths,key
from verify_jra_numeric_archives_v070 import capture,field_projection,prior_projection
from jra_numeric_v070 import ARCHIVE,official_horse
AT=datetime.fromisoformat('2027-01-02T04:35:00+09:00')
GROUPS=(('earlier',('2026-09-19','2026-09-20')),('later',('2026-09-26','2026-09-27')))
def h(b):return sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def full_prior(doc,day,name):
    assert name in tx(doc)
    tables=doc.xpath('//table[.//th[@class="date"]]')
    if not tables:
        assert doc.xpath('//*[@id="race_unit"]//div[contains(concat(" ",normalize-space(@class)," ")," no_data ")]/p/strong')
        return []
    assert len(tables)==1
    rows=[]
    for tr in tables[0].xpath('.//tr[td]'):
        v=[tx(c) for c in tr.xpath('./td')]
        m=re.fullmatch(r'(\d+)年(\d+)月(\d+)日',v[0]);s=re.fullmatch(r'([芝ダ障])([0-9]+)',v[3].replace(',',''))
        if not m or not s or not v[5].isdigit() or not v[7].isdigit():continue
        d=date(*map(int,m.groups())).isoformat()
        if d>=day:continue
        jump=s[1]=='障' or any(x in v[2] for x in ('障害','ジャンプ')) or bool(re.search(r'JS$',v[2],re.I))
        r=(d,v[1],v[2],int(s[2]),'jump' if jump else 'turf' if s[1]=='芝' else 'dirt','jump' if jump else 'flat',int(v[5]),int(v[7]))
        rows.append(r+(v[4] or None,v[11] or None))
    return sorted(rows)
def run(root,out):
    out.mkdir(parents=True,exist_ok=True);rawdir=root/'sources'
    # Only archive files strictly prior to the earliest/later target. A target
    # day's actual result is not even loaded into the clock library for that
    # group's first day; second day uses only sources from previous days.
    files=sorted(p for p in rawdir.glob('2026*_jra_*_result.html') if p.name[:8]<'20260927')
    parsed=[];rejected=[]
    for p in files:
        try:r=collect_race(p,AT)
        except (ValueError,AssertionError,KeyError,TypeError,UnicodeError,OSError) as e:
            rejected.append(dict(file=p.name,reason=str(e)));continue
        parsed.append(r)
    print('CLOCK_ARCHIVE',len(files),len(parsed),len(rejected),flush=True)
    catalogue=[{k:v for k,v in r.items() if k!='runners'}|{'finishers':len(r.get('runners',[]))} for r in parsed]
    write_once(out/'source_catalogue.json',dict(asof=AT.isoformat(),races=catalogue,rejected=rejected))
    group_summary={};all_cards={};proof=[]
    for group,days in GROUPS:
        records=[];skipped=[]
        for day in days:
            # Strict input day filter even if a mistakenly future row were
            # present in the library; benchmark adds its own stronger filter.
            library=[r for r in parsed if r['day']<day]
            idx=build_index(library)
            dirs=sorted(p for p in (root/'jra_reconstruction'/day).iterdir() if p.is_dir() and (p/'input.json').exists() or p.is_dir() and (p/'separate_discipline.json').exists())
            assert len(dirs)==24,(day,len(dirs))
            for race in dirs:
                if (race/'separate_discipline.json').exists():
                    skipped.append(race.name);continue
                p=race/'input.json';original=p.read_bytes();card=json.loads(original);rid=card['race_id']
                assert card['source_classification']==ARCHIVE
                # Identity-only target card proof, no target clock distribution.
                doc,src=capture(rawdir/(race.name+'.html'))
                assert src==card['sources'][0]
                assert field_projection(doc)==sorted((a['number'],a['frame'],a['name'],a['official_horse_id']) for a in card['horses'])
                urls={x['url']:x for x in card['sources']};prof=[]
                for a in card['horses']:
                    oid=a['official_horse_id'];u=a['source_profile'];assert official_horse(u,oid)
                    q=rawdir/f'jra_horse_{oid[4:]}.html';d,cap=capture(q);assert cap==urls[u]
                    independently=full_prior(d,day,a['name'])
                    actual=sorted(profile_key(r) for r in a['past_runs'])
                    assert independently==actual,(rid,a['name'],[x for x in independently if x not in actual],[x for x in actual if x not in independently])
                    prof.append(dict(number=a['number'],horse_id=oid,profile_sha=cap['sha256'],prior_clock_projection_sha=digest(independently),count=len(actual)))
                report=reference(card,library,archive_at=AT,index=idx)
                # Verify each reported benchmark against actual sources, no prior or same-day leakage.
                for b in report['benchmarks'].values():
                    assert all(s['day']<b['prior_date']<day for s in b['source_races'])
                    assert b['races']==len(b['source_races'])
                f=out/'reports'/f'{rid}.json';write_once(f,report);assert p.read_bytes()==original
                all_cards[rid]=card
                records.append(report)
                proof.append(dict(group=group,race_id=rid,target_source_sha=src['sha256'],card_sha=h(original),report_sha=h(f.read_bytes()),profile_proofs=prof))
        counts=Counter();conditions=Counter();races=Counter()
        for r in records:
            a=[x for hr in r['rows'] for x in hr['prior_clock_rows']]
            counts.update(x['status'] for x in a)
            conditions.update(x['status'] for x in r['condition_views'])
            for status in ('MATCHED_CONDITION_REFERENCE','LIMITED_UNKNOWN_RAIL'):
                races[status]+=any(x['status']==status for x in a)
        group_summary[group]=dict(days=days,races=len(records),horses=sum(len(r['rows']) for r in records),jump_fact_only=len(skipped),prior_rows=sum(counts.values()),prior_status=dict(counts),race_any_reference=dict(races),condition_view_status=dict(conditions),horses_with_strict_reference=sum(any(p['status']=='MATCHED_CONDITION_REFERENCE' for p in hr['prior_clock_rows']) for r in records for hr in r['rows']),horses_with_limited_unknown_rail=sum(any(p['status']=='LIMITED_UNKNOWN_RAIL' for p in hr['prior_clock_rows']) for r in records for hr in r['rows']))
    # Do not claim a prospective test, and no target result ranking diagnostic
    # unless a complete SAME condition view exists. It is not a prediction.
    diag=[]
    for x in proof:
        rid=x['race_id'];r=read(out/'reports'/f'{rid}.json')
        views=[v for v in r['condition_views'] if v['ranking']]
        if not views:continue
        day=r['target_date'];d,_,v,no=rid.split('-')
        o=read(root/'jra_reconstruction'/day/f'{d}_jra_{v.lower()}{no}_result'/'result.json')
        assert o['race_id']==rid and o['source']['sha256']==x['target_source_sha']
        if any(h['status']!='FINISHED' for h in o['results']):continue
        winners={h['number'] for h in o['results'] if h['finish']==1};assert winners
        for v in views:diag.append(dict(race_id=rid,condition=v['condition'],top_group=v['ranking'][0]['numbers'],top_group_contains_official_winner=bool(winners&set(v['ranking'][0]['numbers'])),interpretation='historical condition reference; not forecast'))
    pack=dict(schema='JRA_CLOCK_OFFICIAL_ARCHIVE_PROOF_v1',classification='RETROSPECTIVE_NOT_PREOFF',source_files=len(files),parsed=len(parsed),flat=sum(r['classification']=='FLAT_OFFICIAL_ARCHIVE' for r in parsed),unsupported=sum(r['classification']!='FLAT_OFFICIAL_ARCHIVE' for r in parsed),rejected=len(rejected),groups=group_summary,proof=proof,diagnostic_only=diag,source_catalogue_sha=h((out/'source_catalogue.json').read_bytes()),no_rail_inference=True,tickets=0,actual_purchase=False,publication_authorized=False)
    write_once(out/'archive_proof.json',pack);write_once(out/'archive_cards.json',all_cards)
    print(json.dumps({k:v for k,v in pack.items() if k!='proof'},ensure_ascii=False,indent=2));return pack
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('out',type=Path);a=p.parse_args();run(a.root,a.out)
