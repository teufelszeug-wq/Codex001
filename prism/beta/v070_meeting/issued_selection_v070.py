"""Bind already-issued originals to pinned publication archives, never regenerate picks.
Two explicit historical archive formats. All results remain absent until official data."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from datetime import datetime
from pypdf import PdfReader
import json,re
from edition_settlement_v070 import NAMES,safe
from settle_virtual_v070 import require,sha

def load(b): return json.loads(b)
def pin(path,digest):
    path=Path(path);require(sha(path.read_bytes())==digest,'publication archive SHA mismatch')
    z=ZipFile(path);require(len(set(z.namelist()))==len(z.namelist()) and z.testzip() is None,'archive CRC/duplicate')
    return z

def put(path,obj):
    with Path(path).open('x',encoding='utf8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)

def image_stream_hashes(page):
    return [sha(a.get_object()._data) for a in page['/Resources'].get('/XObject',{}).values() if a.get_object().get('/Subtype')=='/Image']

def archive_meta(path,h,**kw):return dict(filename=Path(path).name,sha256=h,**kw)
def fields_for(base,source,receipt_source):
    return {k:dict(archive=receipt_source if k=='receipt' else source,member=f'{base}/'+('paper.receipt.json' if k=='receipt' else k+'.json')) for k in NAMES}
def check_members(blobs,raw_rid):
    obj={k:load(v) for k,v in blobs.items()}; rc=obj['receipt']; ld=obj['ledger']
    require(all(obj[k]['race_id']==raw_rid for k in ('card','forecast','ledger','receipt')),'race identity mismatch')
    require(all(sha(blobs[k])==rc[('virtual_ledger' if k=='ledger' else k)+'_sha256'] for k in ('card','forecast','ledger','snapshot')),'receipt binding mismatch')
    require(ld['points']*100==ld['virtual_yen'],'invalid virtual amount')
    return ld,rc

def jan2(preoff,preoff_sha,issue,issue_sha,out,*,publication_reference,expected_races,expected_points,expected_ticket_races):
    """Select only page_order outputs_final. Both archives must contain identical frozen bytes."""
    with pin(preoff,preoff_sha) as a,pin(issue,issue_sha) as b:
        mf=load(b.read('jan2_source/issue_manifest.json'))
        require(set(mf['files'])==set(b.namelist())-{'jan2_source/issue_manifest.json'},'issue inventory members mismatch')
        require(all(sha(b.read(k))==v for k,v in mf['files'].items()),'issue inventory SHA mismatch')
        qa=load(b.read('jan2_source/issue_qa.json')); pages=load(b.read('jan2_source/page_order.json'))
        require(len(pages)==qa['all_pages'] and [x['page'] for x in pages]==list(range(1,len(pages)+1)),'page sequence mismatch')
        require(qa['virtual_points']==expected_points and 'outputs_final' in qa['final_ledger_only'],'wrong issue QA')
        require(publication_reference['all_pages']==qa['all_pages'] and publication_reference['race_coverage']==qa['races'],'publication coverage')
        selected=[];seen=set()
        for page in pages:
            m=re.fullmatch(r'outputs_final/([a-z]+_\d\d)/paper\.pdf',page['pdf'])
            if not m:continue
            base='jan2_source/outputs_final/'+m[1]
            fs=fields_for(base,'preoff','issue')
            blobs={k:(b if k=='receipt' else a).read(v['member']) for k,v in fs.items()}
            require(all(blobs[k]==b.read(v['member']) for k,v in fs.items()),'frozen original differs across archives')
            rid=load(blobs['card'])['race_id']; require(rid not in seen,'duplicate release race');seen.add(rid)
            ld,rc=check_members(blobs,rid)
            selected.append(dict(race_id=rid,expected_ledger_sha256=sha(blobs['ledger']),files=fs,
                 issued_page=page['page'],selected_pdf_sha256=page['pdf_sha256'],points=ld['points']))
        require(len(selected)==expected_races and sum(x['points'] for x in selected)==expected_points and
                sum(x['points']>0 for x in selected)==expected_ticket_races,'issued ledger counts mismatch')
        all_final={x for x in b.namelist() if x.startswith('jan2_source/outputs_final/') and x.endswith('/ledger.json')}
        require({x['files']['ledger']['member'] for x in selected}==all_final,'unselected final ledger')
        spec=dict(schema='PRISM_ARCHIVE_EDITION_SELECTION_v1',date='2027-01-02',publication_reference=publication_reference,
             archives={'preoff':archive_meta(preoff,preoff_sha),'issue':archive_meta(issue,issue_sha)},
             expected_races=expected_races,expected_points=expected_points,expected_virtual_yen=expected_points*100,
             expected_ticket_races=expected_ticket_races,entries=selected)
        put(out,spec);return spec

def jan3(release,release_sha,inventory,workspace,copy_zip,out,*,publication_reference,expected_races,expected_points,expected_ticket_races):
    """Release ZIP pins original source inventory. Source inventory pins event proof and snapshot;
    copy only verified original bytes and the binding manifest, not arbitrary local drafts."""
    workspace=Path(workspace);copy_zip=Path(copy_zip)
    with pin(release,release_sha) as z:
        prefix='jan3_source/final_issue_rev7/'
        r=load(z.read(prefix+'release_receipt.json')); require(r['publication_status'].startswith('ISSUED_') and r['virtual_only'] is True,'not issued')
        ib=Path(inventory).read_bytes();require(sha(ib)==r['source_inventory_sha'],'issued source inventory hash mismatch');i=load(ib)
        mb=z.read(prefix+'final_issue_manifest.json');require(sha(mb)==r['print_master_manifest_sha'],'print manifest SHA mismatch');m=load(mb)
        pages=[p for part in m['parts'] for p in part['pages']]
        require(len(pages)==r['pages'] and [p['page'] for p in pages]==list(range(1,len(pages)+1)),'issued page sequence mismatch')
        require(r['virtual_points']==expected_points and r['virtual_yen']==100*expected_points and len(r['ledgers'])==expected_races,'release count mismatch')
        require(r['race_coverage']==i['expected_races']==publication_reference['race_coverage'] and r['pages']==publication_reference['all_pages'],'release coverage mismatch')
        require(r['fact_only']+expected_races==r['race_coverage'],'fact-only coverage mismatch')
        require(i['source_inventory_sha']==r['source_inventory_sha'] if 'source_inventory_sha' in i else True,'nested inventory mismatch')
        rows={x['race_id']:x for x in i['rows']};require(len(rows)==r['race_coverage'],'inventory row coverage')
        # Index only explicit release-day editorial receipts, not drafts from
        # arbitrary dates. Hash selection comes from the pinned source inventory.
        receipt_index={}
        for p in workspace.glob('PRISM_20270103_advance*.receipt.json'):
            b=p.read_bytes();receipt_index[sha(b)]=(p,b,load(b))
        editorial={}
        for p in workspace.glob('jan3_source/editorial*/**/paper.receipt.json'):
            b=p.read_bytes();editorial[sha(b)]=(p,b)
        initial_path=workspace/'PRISM_20270103_advance_new6p_v2.receipt.json'
        initial_bytes=initial_path.read_bytes();initial=load(initial_bytes)
        initial_pdf=initial_path.with_name('PRISM_20270103_advance_new6p_v2.pdf')
        require(sha(initial_pdf.read_bytes())==initial['pdf_sha256'],'initial six-page PDF mismatch')
        initial_pdf_reader=PdfReader(initial_pdf)
        selected=[];seen=set();files={}
        for e in r['ledgers']:
            rid=e['race_id'];require(rid not in seen,'duplicate release race');seen.add(rid)
            row=rows[rid]; ev=i['event_refs'][rid];sel=i['selected_proof_refs'].get(rid)
            require(all(row[k]==e[k] for k in ('event_id','card_sha256','forecast_sha256','ledger_sha256','virtual_points','virtual_yen')),'release row mismatch')
            base=ev['event_dir'];safe(base);require(Path(base).name==e['event_id'],'event directory mismatch')
            pub=[p for p in pages if p['race_ids']==[rid]]
            require(len(pub)==1,'selected published page mismatch')
            event=load((workspace/base/'event.json').read_bytes())
            require(event['event_id']==e['event_id'] and event['race_id']==rid and event['mode']=='LIVE' and event['input_sha256']==e['card_sha256'],'event identity mismatch')
            fs={k:dict(archive='verified_copy',member=base+('/paper_proof/paper.receipt.json' if k=='receipt' else '/frozen/'+k+'.json')) for k in NAMES}
            blobs={k:(workspace/v['member']).read_bytes() for k,v in fs.items()}
            ld,rc=check_members(blobs,rid)
            proof_bytes=(workspace/base/'paper_proof/proof_manifest.json').read_bytes();proof=load(proof_bytes)
            require(proof['event_id']==event['event_id'] and proof['handoff_sha256']==ev['handoff_sha256'],'proof event binding mismatch')
            require(all(sha(blobs[k])==e[k+'_sha256'] for k in ('card','forecast','ledger')) and
                    sha(blobs['snapshot'])==ev['snapshot_sha256'] and sha(proof_bytes)==ev['proof_sha256'] and sha(blobs['receipt'])==proof['files']['paper.receipt.json'],'released frozen original hash mismatch')
            require(ld['points']==e['virtual_points'] and ld['virtual_yen']==e['virtual_yen'],'published virtual amount mismatch')
            # Use selected editorial receipt instead of the earlier staging
            # proof whenever the issue selected an editorial page.
            page=pub[0];proof_receipt=blobs['receipt']
            if sel:
                require(page['source_pdf_sha']==sel['pdf_sha256'] and page['source_pdf_page']==sel['page'],'selected page mismatch')
                rp,rb,receipt=receipt_index[sel['receipt_sha256']]
                require(receipt['pdf_sha256']==sel['pdf_sha256'],'selected part receipt mismatch')
                pr=[x for x in receipt['pages'] if x.get('race_id')==rid and x['page']==sel['page']]
                require(len(pr)==1,'selected receipt row mismatch');pr=pr[0]
                require(all(pr[k]==e[k] for k in ('card_sha256','forecast_sha256','ledger_sha256','virtual_points')),'selected editorial ledger mismatch')
                chosen,proof_receipt=editorial[pr['paper_receipt_sha']]
                files['publication_part_receipts/'+rp.name]=rb
                fs['receipt']['member']=chosen.relative_to(workspace).as_posix()
            elif page['source_pdf_sha']==initial['pdf_sha256']:
                pr=[x for x in initial['pages'] if x['races']==[rid] and x['page']==page['source_pdf_page']]
                require(len(pr)==1,'initial part race mismatch');pr=pr[0]
                require(pr['candidate_points']==ld['points'] and sha((workspace/pr['path']).read_bytes())==pr['pdf_sha256'],'initial editorial proof mismatch')
                require(image_stream_hashes(initial_pdf_reader.pages[pr['page']-1])==page['source_image_sha']==image_stream_hashes(PdfReader(workspace/pr['path']).pages[0]),'initial editorial image source mismatch')
                chosen,proof_receipt=editorial[pr['receipt_sha256']]
                files['publication_part_receipts/'+initial_path.name]=initial_bytes
                fs['receipt']['member']=chosen.relative_to(workspace).as_posix()
            else:
                require(page['source_pdf_sha']==proof['files']['paper.pdf'] and page['source_pdf_page']==1,'direct published proof mismatch')
            blobs['receipt']=proof_receipt;ld,rc=check_members(blobs,rid)
            require(datetime.fromisoformat(rc['paper_generated_at'])<=datetime.fromisoformat(r['published_at'])<datetime.fromisoformat(rc['post_time']),'release time not preoff')
            for k,v in fs.items():files[v['member']]=blobs[k]
            files[base+'/event.json']=(workspace/base/'event.json').read_bytes()
            files[base+'/paper_proof/proof_manifest.json']=proof_bytes
            selected.append(dict(race_id=rid,expected_ledger_sha256=e['ledger_sha256'],files=fs,issued_page=pub[0]['page'],
                 selected_pdf_sha256=page['source_pdf_sha'],points=ld['points']))
        require(set(i['event_refs'])==seen and len(selected)==expected_races and sum(x['points'] for x in selected)==expected_points and
                sum(x['points']>0 for x in selected)==expected_ticket_races,'issued ledger coverage mismatch')
        files['publication_source_inventory.json']=ib
        with ZipFile(copy_zip,'x',ZIP_DEFLATED,compresslevel=6) as outz:
            for k,b in sorted(files.items()):outz.writestr(k,b)
        with ZipFile(copy_zip) as outz:
            require(outz.testzip() is None and all(outz.read(k)==b for k,b in files.items()),'verified copy ZIP mismatch')
        spec=dict(schema='PRISM_ARCHIVE_EDITION_SELECTION_v1',date=r['date'],publication_reference=publication_reference,
             archives={'verified_copy':archive_meta(copy_zip,sha(copy_zip.read_bytes())),'release':archive_meta(release,release_sha)},
             expected_races=expected_races,expected_points=expected_points,expected_virtual_yen=100*expected_points,
             expected_ticket_races=expected_ticket_races,entries=selected)
        put(out,spec);return spec
