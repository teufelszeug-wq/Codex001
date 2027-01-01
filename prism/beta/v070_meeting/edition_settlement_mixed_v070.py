"""Release archive-selected virtual settlement runner, offline, no purchase.
Pins each archive to separately preserved SHA; never scans arbitrary draft dirs.
Specs select original card/forecast/ledger/snapshot and paper proof members.
A proof's hash binding does not certify issue delivery; spec must refer to
an independently preserved publication record.
"""
from pathlib import Path,PurePosixPath
from datetime import datetime, timezone
from zipfile import ZipFile
from contextlib import ExitStack
from collections import Counter
import json,argparse
from settle_virtual_v070 import settle,aggregate,sha,require
from settle_triple_v070 import settle_virtual_triple
from nar_result_adapter_v070 import adapt
from jra_result_adapter_v070 import adapt as adapt_jra

NAMES=('ledger','card','forecast','snapshot','receipt')
def safe(name):
    p=PurePosixPath(name)
    require(isinstance(name,str) and p.as_posix()==name and not p.is_absolute() and '..' not in p.parts and '\\' not in name,'unsafe archive member')
def immutable(p,obj):
    with p.open('x',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
def run(spec_path,archive_root,out,*,as_of=None,nar_zip=None,nar_capture=None,triple_record=None,triple_evidence_root=None,jra_manifest=None,jra_root=None):
    spec=json.loads(Path(spec_path).read_bytes());root=Path(archive_root);out=Path(out);now=as_of or datetime.now(timezone.utc)
    require(now.utcoffset() is not None,'naive as-of')
    require(bool(nar_zip)==bool(nar_capture),'paired NAR zip/capture required')
    require(bool(jra_manifest)==bool(jra_root),'paired JRA manifest/root required')
    jra_evidence={}
    if jra_manifest:
        m=json.loads(Path(jra_manifest).read_bytes())
        require(m.get('schema')=='PRISM_JRA_RESULT_MANIFEST_v1' and m.get('date')==spec['date'],'JRA manifest scope mismatch')
        for e in m['entries']:
            rid=e['race_id']; require(rid not in jra_evidence and '-JRA-' in rid and rid[:8]==spec['date'].replace('-',''),'duplicate/wrong source race')
            for key in ('html','capture'):safe(e[key])
            jra_evidence[rid]=e
    require(spec.get('schema')=='PRISM_ARCHIVE_EDITION_SELECTION_v1' and spec.get('publication_reference'),'publication reference missing')
    require(not out.exists(),'output exists; choose fresh snapshot')
    results=[];by_race={};bindings=[];ticket_ids=set();all_rows=[];people=set()
    with ExitStack() as stack:
        archives={}
        for aid,item in spec['archives'].items():
            safe(item['filename']);p=root/item['filename'];b=p.read_bytes()
            require(sha(b)==item['sha256'],'archive SHA mismatch '+aid)
            z=stack.enter_context(ZipFile(p))
            require(len(set(z.namelist()))==len(z.namelist()) and z.testzip() is None,'archive CRC/duplicates '+aid)
            archives[aid]=z
        require(len(spec['entries'])==spec['expected_races'],'release spec race count mismatch')
        out.mkdir(parents=True,exist_ok=False);sources=out/'bound_originals';sources.mkdir();statuses=out/'race_results';statuses.mkdir()
        def member(entry,k):
            v=entry['files'][k];safe(v['member']);return archives[v['archive']].read(v['member'])
        for i,e in enumerate(spec['entries']):
            rid=e['race_id'];require(rid not in by_race and rid[:8]==spec['date'].replace('-',''),'duplicate/wrong day')
            d=sources/f'{i+1:02d}';d.mkdir()
            hashes={}
            for name in NAMES:
                b=member(e,name);hashes[name]=sha(b);p=d/(name+'.json')
                with p.open('xb') as f:f.write(b)
            ld=json.loads((d/'ledger.json').read_bytes());c=json.loads((d/'card.json').read_bytes());rc=json.loads((d/'receipt.json').read_bytes())
            require(ld['race_id']==c['race_id']==rid and rc['race_id']==rid,'selected race mismatch')
            # The expected ledger SHA is a value from pinned archived paper receipt,
            # not from arbitrary input ledger. The receipt itself is pinned by its ZIP.
            if 'expected_ledger_sha256' in e:require(e['expected_ledger_sha256']==rc['virtual_ledger_sha256'],'pinned entry ledger mismatch')
            try:
                if '-JRA-' in rid:
                    je=jra_evidence.get(rid)
                    if je is None:result=None
                    else:
                        hp=Path(jra_root)/je['html'];cp=Path(jra_root)/je['capture']
                        require(sha(hp.read_bytes())==je['html_sha256'] and sha(cp.read_bytes())==je['capture_sha256'],'JRA manifest source mismatch')
                        result=adapt_jra(hp,cp,rid,card=c,as_of=now)
                else:result=adapt(nar_zip,nar_capture,rid,card=c,as_of=now) if nar_zip else None
            except (ValueError,KeyError,OSError) as err:
                # A broken/mismatched official source is a hold, never a loss.
                result=dict(race_id=rid,status='PENDING',classification='LOCAL_ADAPTER_REJECTED_NO_OFFICIAL_RESULT',reason=str(err))
            if result is not None:immutable(statuses/f'{i+1:02d}_official_adapter.json',result)
            final_result=result if result is not None and result['status'] in ('FINAL','CANCELED') else None
            v=settle(*(d/(name+'.json') for name in NAMES),rc['virtual_ledger_sha256'],hashes['receipt'],final_result,now=now)
            if result is not None and result['status']=='PENDING':v['adapter_hold']=result.get('reason')
            immutable(statuses/f'{i+1:02d}_virtual.json',v)
            require(not(ticket_ids&{x['ticket_id'] for x in v['tickets']}),'cross-edition ticket duplicate')
            ticket_ids.update(x['ticket_id'] for x in v['tickets']);all_rows.extend(v['tickets']);people.update(v['people'])
            results.append(v);by_race[rid]=d
            bindings.append(dict(race_id=rid,archive_members=e['files'],sha256=hashes,points=ld['points'],virtual_yen=ld['virtual_yen'],status=v['status']))
        pts=sum(x['points'] for x in bindings);yen=sum(x['virtual_yen'] for x in bindings)
        require(pts==spec['expected_points'] and yen==spec['expected_virtual_yen'],'issued points/yens mismatch; wrong revision')
        r=dict(schema='PRISM_EDITION_VIRTUAL_SETTLEMENT_v070',classification='VIRTUAL_ONLY_NOT_REAL_WAGERS',edition_date=spec['date'],
               as_of=now.isoformat(),publication_reference=spec['publication_reference'],selection_spec_sha256=sha(Path(spec_path).read_bytes()),
               source_archives=spec['archives'],normal_races=len(results),normal_points=pts,normal=aggregate(all_rows,yen),
               ordinary_status_counts=dict(Counter(x['status'] for x in results)),source_bindings=bindings,
               people={p:aggregate([x for x in all_rows if x['person']==p],sum(x['virtual_yen'] for x in all_rows if x['person']==p)) for p in sorted(people)},
               status='PENDING_OR_PARTIAL' if any(v['status'] in ('PENDING','PARTIAL_HOLD') for v in results) else 'SETTLED',
               note='Archived proof hashes validated; proof alone does not certify publication. The published issue reference and selection are separate. Triple ledger never included in ordinary totals.',actual_purchase=False,new_tickets=0)
        if jra_manifest:r['jra_result_manifest_sha256']=sha(Path(jra_manifest).read_bytes())
        if 'triple' in spec:
            a=spec['triple'];safe(a['member']);b=archives[a['archive']].read(a['member']);p=out/'triple_original.json'
            require(sha(b)==a['expected_ledger_sha256'],'triple archive SHA mismatch')
            with p.open('xb') as f:f.write(b)
            l=json.loads(b);require(l['points']==a['expected_points'] and l['virtual_yen']==a['expected_virtual_yen'],'triple amount mismatch')
            r['triple_separate']=settle_virtual_triple(p,a['expected_ledger_sha256'],[by_race[x] for x in l['race_ids']],triple_record,as_of=now.isoformat(),evidence_root=triple_evidence_root)
            immutable(out/'triple_virtual_settlement.json',r['triple_separate'])
        immutable(out/'edition_summary.json',r)
        return r

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('spec','archive-root','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--nar-zip',type=Path);p.add_argument('--nar-capture',type=Path)
    p.add_argument('--jra-manifest',type=Path);p.add_argument('--jra-root',type=Path)
    p.add_argument('--triple-record',type=Path);p.add_argument('--triple-evidence-root',type=Path)
    a=p.parse_args()
    r=run(a.spec,a.archive_root,a.out,nar_zip=a.nar_zip,nar_capture=a.nar_capture,
          triple_record=json.loads(a.triple_record.read_bytes()) if a.triple_record else None,triple_evidence_root=a.triple_evidence_root,jra_manifest=a.jra_manifest,jra_root=a.jra_root)
    print(json.dumps({k:v for k,v in r.items() if k not in ('source_bindings','people','source_archives','triple_separate')},ensure_ascii=False))
