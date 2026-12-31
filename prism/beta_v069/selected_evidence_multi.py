"""Validate editor-selected external PDF without duplicating intermediate raster files.

Frozen events remain the source of truth. A selected proof is not publication.
"""
import json,hashlib
from pathlib import Path
from pypdf import PdfReader
from edition_inventory import collect
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def j(p):return json.loads(Path(p).read_text())
def bind_selected(inv, pdf, receipt, article_receipts):
    pdf=Path(pdf); rec=j(receipt)
    assert sha(pdf)==rec['pdf_sha256'] and rec['date']==inv['date'] and not rec['full_edition_issued']
    assert len(PdfReader(pdf).pages)==len(rec['pages'])
    assert sorted(x['page'] for x in rec['pages'])==list(range(1,len(rec['pages'])+1))
    seen=set()
    for a in rec['pages']:
        rid=a['race_id']; assert rid not in seen;seen.add(rid)
        row=next(x for x in inv['rows'] if x['race_id']==rid)
        assert row['card_status']=='ACQUIRED'
        assert (row['card_sha256'],row['forecast_sha256'],row['ledger_sha256'])==(a['card_sha256'],a['forecast_sha256'],a['ledger_sha256'])
        assert (row['virtual_points'],row['active'])==(a['virtual_points'],a['field'])
        r=Path(article_receipts)/rid/'paper.receipt.json'; rr=j(r)
        assert sha(r)==a['paper_receipt_sha'] and rr['race_id']==rid and rr['field']==a['field']
        assert rr['card_sha256']==row['card_sha256'] and rr['forecast_sha256']==row['forecast_sha256'] and rr['virtual_ledger_sha256']==row['ledger_sha256']
        row['paper_status']='SELECTED_LAYOUT_PROOF_NOT_ISSUED'
        row['selected_pdf_sha256']=rec['pdf_sha256'];row['selected_pdf_page']=a['page']
    inv['proof_races']=sum('PROOF' in x['paper_status'] for x in inv['rows'])
    refs=inv.setdefault('selected_proof_refs',{})
    for x in rec['pages']:
        new={'pdf_sha256':rec['pdf_sha256'],'page':x['page'],'receipt_sha256':sha(receipt)}
        if x['race_id'] in refs:assert refs[x['race_id']]==new, 'conflicting selected proof'
        refs[x['race_id']]=new
    return inv
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--schedule',required=True);p.add_argument('--cards',nargs='*',required=True);p.add_argument('--events',nargs='*',required=True);p.add_argument('--fact-receipts',nargs='*',required=True);p.add_argument('--asof',required=True);p.add_argument('--pdf',required=True);p.add_argument('--receipt',required=True);p.add_argument('--article-receipts',required=True);p.add_argument('--out',required=True);a=p.parse_args()
 inv=collect(a.schedule,a.cards,a.events,a.fact_receipts,a.asof);inv=bind_selected(inv,a.pdf,a.receipt,a.article_receipts)
 with Path(a.out).open('x') as f:json.dump(inv,f,ensure_ascii=False,indent=2)
 print('verified selected',len(inv['selected_proof_refs']),'all proof coverage',inv['proof_races'])
