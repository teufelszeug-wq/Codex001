"""Recalculate frozen retrospective card samples with explicit daily PDF rail."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from datetime import datetime
import argparse,json
from jra_rail_evidence_v070 import read_daily_pdf,enrich_library,reference_with_rail,digest
from jra_clock_reference_v070 import collect_race,build_index,profile_key,write_once
from verify_jra_clock_archives_v070 import full_prior,GROUPS,AT as V1_AT
from verify_jra_numeric_archives_v070 import capture,field_projection
from jra_numeric_v070 import ARCHIVE,official_horse
def sha(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def flatten(r):
    return {(h['number'],i):p for h in r['rows'] for i,p in enumerate(h['prior_clock_rows'])}
def run(root,baseline,source,out,at):
    out.mkdir(parents=True,exist_ok=True)
    manifest=read(baseline/'manifest.json')
    for n,h in manifest.items():assert sha(baseline/n)==h,(n,h)
    proof16=read(baseline/'archive_proof.json');cards=read(baseline/'archive_cards.json')
    assert proof16['classification']=='RETROSPECTIVE_NOT_PREOFF'
    old_catalogue=read(baseline/'source_catalogue.json')
    raw=root/'sources';files=sorted(p for p in raw.glob('2026*_jra_*_result.html') if p.name[:8]<'20260927')
    parsed=[];rejected=[]
    for p in files:
        try:r=collect_race(p,V1_AT)
        except (ValueError,AssertionError,KeyError,TypeError,UnicodeError,OSError) as e:
            rejected.append(dict(file=p.name,reason=str(e)));continue
        parsed.append(r)
    original=[{k:v for k,v in r.items() if k!='runners'}|{'finishers':len(r.get('runners',[]))} for r in parsed]
    assert old_catalogue['races']==original and old_catalogue['rejected']==rejected
    records=[];pdf_errors=[]
    for p in sorted(source.glob('*.pdf')):
        try:records.append(read_daily_pdf(p,at))
        except (ValueError,AssertionError,KeyError,TypeError,UnicodeError,OSError) as e:pdf_errors.append(dict(file=p.name,reason=str(e)))
    assert records,'no usable official PDF'
    lib,bindings=enrich_library(parsed,records)
    ids={digest(v):v for v in records}
    actual_days=Counter((r['day'],r.get('condition',{}).get('venue'),r.get('condition',{}).get('surface')) for r in lib)
    for r in lib:
        if r['race_id'] in bindings:assert all(v in ids for v in bindings[r['race_id']]['evidence_ids'])
    write_once(out/'rail_records.json',dict(records=ids,rejected=pdf_errors,archive_observed_at=at.isoformat(),source_catalogue_v16_sha=sha(baseline/'source_catalogue.json'),race_bindings=bindings))
    # Report each fixed sample in strict date order and compare previous frozen
    # report, not a target outcome or a performance claim.
    group_summary={};changes=[];docproof=[]
    for g,days in GROUPS:
        counts=Counter();oldcounts=Counter();reasons=Counter();unchanged=0;changed=0;sample=0;horses=0;strict_turf=0;bound_horses=0
        for day in days:
            daylib=[r for r in lib if r['day']<day];idx=build_index(daylib)
            for rid,card in sorted(cards.items()):
                if card['post_time'][:10]!=day:continue
                assert rid==card['race_id'] and card['source_classification']==ARCHIVE
                yr,_,ven,no=rid.split('-');stem=f'{yr}_jra_{ven.lower()}{no}_result'
                p=root/'jra_reconstruction'/day/stem/'input.json'
                assert read(p)==card
                doc,src=capture(raw/(stem+'.html'));assert src==card['sources'][0]
                assert field_projection(doc)==sorted((a['number'],a['frame'],a['name'],a['official_horse_id']) for a in card['horses'])
                urls={x['url']:x for x in card['sources']};profiles=[]
                for a in card['horses']:
                    oid=a['official_horse_id'];u=a['source_profile'];assert official_horse(u,oid)
                    d,cap=capture(raw/f'jra_horse_{oid[4:]}.html');assert cap==urls[u]
                    independently=full_prior(d,day,a['name']);assert independently==sorted(profile_key(r) for r in a['past_runs'])
                    profiles.append(dict(number=a['number'],horse_id=oid,profile_sha=cap['sha256'],prior_projection_sha=digest(independently)))
                old=read(baseline/'reports'/f'{rid}.json');assert old['card_sha']==digest(card)
                new=reference_with_rail(card,daylib,bindings,archive_at=at,index=idx)
                assert new['card_sha']==old['card_sha'] and not new['formal_forecast'] and new['tickets']==[]
                assert all(b['prior_date']<day and all(s['day']<b['prior_date'] for s in b['source_races']) for b in new['benchmarks'].values())
                ar,br=flatten(old),flatten(new);assert ar.keys()==br.keys()
                affected=set()
                for k,b in br.items():
                    a=ar[k];counts[b['status']]+=1;oldcounts[a['status']]+=1
                    if b['status']=='MATCHED_CONDITION_REFERENCE' and b['condition']['surface']=='turf':strict_turf+=1
                    if a==b:unchanged+=1;continue
                    changed+=1;affected.add(k[0]);reasons[(a['status'],b['status'])]+=1
                    if a.get('surface')=='dirt':raise AssertionError('dirt changed')
                    b1=old['benchmarks'].get(a.get('benchmark_id'),{});b2=new['benchmarks'].get(b.get('benchmark_id'),{})
                    changes.append(dict(race_id=rid,horse_number=k[0],prior_date=b['date'],prior_race_id=b.get('prior_race_id'),v1_status=a['status'],v2_status=b['status'],v1_rail=a.get('condition',{}).get('rail'),v2_rail=b.get('condition',{}).get('rail'),v1_races=b1.get('races'),v2_races=b2.get('races'),v1_clock_reference=a.get('clock_reference'),v2_clock_reference=b.get('clock_reference')))
                bound_horses+=len(affected);sample+=1;horses+=len(card['horses'])
                f=out/'reports'/f'{rid}.json';write_once(f,new)
                docproof.append(dict(race_id=rid,card_sha=sha(p),source_sha=src['sha256'],v1_report_sha=sha(baseline/'reports'/f'{rid}.json'),v2_report_sha=sha(f),profile_proofs=profiles,condition_views_with_ranks=sum(bool(v['ranking']) for v in new['condition_views'])))
        group_summary[g]=dict(days=days,races=sample,horses=horses,prior_status_before=dict(oldcounts),prior_status_after=dict(counts),changed_rows=changed,unchanged_rows=unchanged,horses_with_changed_rows=bound_horses,new_strict_turf_refs=strict_turf,transitions={f'{a} → {b}':n for (a,b),n in sorted(reasons.items())})
    assert len(docproof)==len(cards)
    for n,h in manifest.items():assert sha(baseline/n)==h
    result=dict(schema='JRA_RAIL_REFERENCE_ARCHIVE_PROOF_v1',classification='RETROSPECTIVE_NOT_PREOFF',archive_at=at.isoformat(),baseline_proof_sha=sha(baseline/'archive_proof.json'),baseline_manifest_sha=sha(baseline/'manifest.json'),original_archive_unchanged=True,records=records,rail_records_sha=sha(out/'rail_records.json'),pdf_errors=pdf_errors,source_files=len(files),bound_races_by_rail=dict(Counter(v['rail'] for v in bindings.values() if v['status']=='VERIFIED_DAILY_PDF_RAIL')),groups=group_summary,changes=changes,proof=docproof,actual_purchase=False,tickets=0,formal_forecast=False,publication_authorized=False,calibration='NOT_CALIBRATED')
    write_once(out/'rail_archive_proof.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('proof','changes','records')},ensure_ascii=False,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('baseline',type=Path);p.add_argument('sources',type=Path);p.add_argument('out',type=Path);p.add_argument('--at',required=True);a=p.parse_args();run(a.root,a.baseline,a.sources,a.out,datetime.fromisoformat(a.at))
