"""Independent source check and retrospective reference test. No live cards.
Raw race result is used to confirm identities only before scoring; historical
profile rows are independently projected to allowed fields with dates before
target. Outcome is read after reference report is frozen; never ROI/calibration.
"""
from pathlib import Path
from collections import Counter
from datetime import datetime,date
from hashlib import sha256
from lxml import html
from urllib.parse import urlparse,parse_qs
import json,re,argparse
from jra_numeric_v070 import model,ARCHIVE,raw,write_once,digest,official_horse
AT=datetime.fromisoformat('2027-01-02T03:35:00+09:00')
def h(b):return sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def tx(e):return ' '.join(e.text_content().split())
def capture(p):
    b=p.read_bytes();at,url,s=p.with_suffix('.capture.txt').read_text().splitlines()
    assert h(b)==s and datetime.fromisoformat(at)<=AT
    return html.fromstring(b.decode('cp932')),dict(url=url,observed_at=at,sha256=s)
def field_projection(doc):
    out=[]
    for tr in doc.xpath('//tr[td[@class="place"] and td[@class="horse"]]'):
        a=tr.xpath('./td[@class="horse"]//a[contains(@href,"accessU.html")]')
        assert len(a)==1
        code=parse_qs(urlparse(a[0].get('href')).query)['CNAME'][0]
        oid='JRA:'+re.search(r'dud(?:10|00)(\d{10})/',code)[1]
        n=int(tx(tr.xpath('./td[@class="num"]')[0]))
        frame=int(re.search(r'枠([1-8])',tr.xpath('./td[@class="waku"]//img/@alt')[0])[1])
        out.append((n,frame,tx(a[0]),oid))
    return sorted(out)
def prior_projection(doc,day,name):
    assert name in tx(doc)
    tables=doc.xpath('//table[.//th[@class="date"]]')
    if not tables:
        empty=doc.xpath('//*[@id="race_unit"]//div[contains(concat(" ",normalize-space(@class)," ")," no_data ")]/p/strong')
        assert len(empty)==1 and tx(empty[0])=='該当するデータがありません。'
        return []
    assert len(tables)==1
    out=[]
    for tr in tables[0].xpath('.//tr[td]'):
        cells=tr.xpath('./td');v=[tx(c) for c in cells];assert len(v)==14
        m=re.fullmatch(r'(\d+)年(\d+)月(\d+)日',v[0])
        if not m:continue
        day0=date(*map(int,m.groups())).isoformat()
        if day0>=day:continue
        dm=re.fullmatch(r'([芝ダ障])([0-9]+)',v[3].replace(',',''))
        if not dm or not v[7].isdigit() or not v[5].isdigit():continue
        # Official archives sometimes list a jump with an additional turf
        # designation; preserve explicit jump classification as in source.
        jump=dm[1]=='障' or '障害' in v[2] or bool(re.search(r'JS$',v[2],re.I))
        surf='jump' if jump else 'turf' if dm[1]=='芝' else 'dirt'
        out.append((day0,v[1],v[2],int(dm[2]),surf,'jump' if jump else 'flat',int(v[5]),int(v[7])))
    return out
def run(root,out):
    out.mkdir(parents=True,exist_ok=True)
    proof=[];models={};cards={};skipped=[];sources=set()
    for day in ('2026-09-26','2026-09-27'):
        daily=root/'jra_reconstruction'/day
        dirs=sorted(p for p in daily.iterdir() if p.is_dir())
        assert len(dirs)==24
        for race in dirs:
            if (race/'separate_discipline.json').exists():
                z=read(race/'separate_discipline.json');assert z['status']=='WAITING_JUMP_MODEL';skipped.append(dict(day=day,legacy_key=race.name,classification='JUMP_FACT_ONLY'));continue
            p=race/'input.json';before=p.read_bytes();card=json.loads(before)
            assert card['source_classification']==ARCHIVE
            src_doc,src=capture(root/'sources'/(race.name+'.html'))
            assert src==card['sources'][0]
            # Target date, venue and distance in the official heading.
            head=tx(src_doc.xpath('//div[@class="race_header"]')[0]);y,m,d=map(int,day.split('-'))
            assert f'{y}年{m}月{d}日' in head and card['venue'] in head
            assert str(card['distance']) in head.replace(',','') and ('芝' if card['surface']=='turf' else 'ダート') in head
            entries=field_projection(src_doc)
            assert entries==sorted((a['number'],a['frame'],a['name'],a['official_horse_id']) for a in card['horses'])
            proofs=[];by_url={x['url']:x for x in card['sources']}
            for runner in card['horses']:
                oid=runner['official_horse_id'];url=runner['source_profile'];assert official_horse(url,oid)
                q=root/'sources'/('jra_horse_'+oid[4:]+'.html')
                doc,cap=capture(q);assert cap==by_url[url]
                h1=prior_projection(doc,day,runner['name'])
                h2=[tuple(a[k] for k in ('date','venue','race','distance','surface','race_type','field_size','finish')) for a in runner['past_runs']]
                assert sorted(h1)==sorted(h2),(runner['name'],[r for r in h1 if r not in h2],[r for r in h2 if r not in h1])
                assert all(a['source']==url for a in runner['past_runs'])
                sources.add(cap['sha256']);proofs.append(dict(number=runner['number'],horse_id=oid,profile_sha256=cap['sha256'],prior_rows=len(h1),prior_projection_sha=digest(sorted(h1))))
            r=model(card,'ARCHIVE',AT)
            # Freeze before opening any outcome record. No odds or finish for
            # the target in the input. Prior source projection verified above.
            rid=card['race_id'];mfile=out/'models'/f'{rid}.json';write_once(mfile,r)
            cards[rid]=card;models[rid]=r
            proof.append(dict(race_id=rid,source_result_sha=src['sha256'],input_file_sha=h(before),model_sha=h(mfile.read_bytes()),profile_proofs=proofs))
            assert p.read_bytes()==before
    assert len(proof)==46 and len(skipped)==2
    # Descriptive archive diagnostics, not genuine prospective predictions.
    details={}
    for rid,r in models.items():
        day=r['race_date'];d,_,v,num=rid.split('-');race=root/'jra_reconstruction'/day/f'{d}_jra_{v.lower()}{num}_result'
        o=read(race/'result.json');assert o['race_id']==rid
        ps=next(x for x in proof if x['race_id']==rid);assert o['source']['sha256']==ps['source_result_sha']
        rs=o['results'];assert sorted((a['number'],a['name']) for a in rs)==sorted((a['number'],a['name']) for a in cards[rid]['horses'])
        winners=[a['number'] for a in rs if a['finish']==1]
        assert winners
        excluded=[a['number'] for a in rs if a['status'] not in ('FINISHED','中止','競走中止')]
        dd=dict(winners=winners,nonordinary_status_numbers=excluded,result_file_sha=h((race/'result.json').read_bytes()),views={})
        for k,z in r['views'].items():
            gr=z['ranking_tie_groups'];diag=None
            if gr and not excluded:
                match=[g for g in gr if set(g['numbers'])&set(winners)]
                assert match
                diag=dict(winner_best_rank=min(g['rank_from'] for g in match),winner_group_upper=min(g['rank_to'] for g in match),top_group_contains_winner=bool(set(gr[0]['numbers'])&set(winners)),top_group_size=len(gr[0]['numbers']))
            dd['views'][k]=dict(status=z['status'],covered=z['covered'],field=z['field'],low_support=z['low_support'],diagnostic=diag)
        details[rid]=dd
    stats={}
    for k in next(iter(models.values()))['views']:
        group={}
        for surf in ['all','turf','dirt']:
            ids=[rid for rid,r in models.items() if surf=='all' or r['surface']==surf]
            a=[details[rid]['views'][k] for rid in ids];b=[r['diagnostic'] for r in a if r['diagnostic']]
            group[surf]=dict(races=len(a),covered_horses=sum(r['covered'] for r in a),field_horses=sum(r['field'] for r in a),statuses=dict(Counter(r['status'] for r in a)),low_support=sum(r['low_support'] for r in a),result_comparison_count=len(b),winner_in_top_tied_group_count=sum(r['top_group_contains_winner'] for r in b),top_group_non_singleton=sum(r['top_group_size']>1 for r in b),not_actual_forecast=True)
        stats[k]=group
    package=dict(schema='PRISM_JRA_NUMERIC_ARCHIVE_PROOF_v1',classification='RESULT_DERIVED_RETROSPECTIVE_ONLY_NO_LIVE_FORECAST',proof=proof,skipped=skipped,unique_profile_source_sha_count=len(sources),races=len(models),horses=sum(len(c['horses']) for c in cards.values()),stats=stats,details=details,any_complete_reference=sum(r['preferred_view'] is not None for r in models.values()),tickets=0,actual_purchase=False,publication_authorized=False)
    write_once(out/'archive_proof.json',package);write_once(out/'archive_cards.json',cards)
    return package
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('out',type=Path);a=p.parse_args();r=run(a.root,a.out)
    print(json.dumps({k:v for k,v in r.items() if k not in ('proof','details')},ensure_ascii=False,indent=2))
