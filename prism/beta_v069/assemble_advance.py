"""Combine editor-selected existing proof pages; never stamp an issue as published.
Only proof receipts with exact frozen SHA and fact receipt bindings are accepted."""
import json,hashlib,io
from pathlib import Path
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
from PIL import Image
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def j(p):return json.loads(Path(p).read_text())
def assemble(inventory,revdir,fact_receipt,out):
 inv=j(inventory);frec=j(fact_receipt);revdir=Path(revdir);out=Path(out);assert not out.exists()
 entries=[]
 for d in sorted(revdir.iterdir()):
  if not d.is_dir():continue
  r=j(d/'paper.receipt.json');rid=r['race_id'];row=next(x for x in inv['rows'] if x['race_id']==rid)
  assert r['card_sha256']==row['card_sha256'] and r['forecast_sha256']==row['forecast_sha256'] and r['virtual_ledger_sha256']==row['ledger_sha256']
  assert len([a for a in r['font_audit'] if a['label'].startswith('horse_')])==r['field']
  entries.append({'races':[rid],'path':str(d/'paper.pdf'),'pdf_sha256':sha(d/'paper.pdf'),'receipt_sha256':sha(d/'paper.receipt.json'),'candidate_points':row['virtual_points'],'status':'SELECTED_EDITORIAL_PROOF'})
 for name,r in frec['pages'].items():
  p=Path(fact_receipt).parent/name
  assert sha(p)==r['pdf_sha256']
  for rid in r['races']:assert inv['fact_page_refs'][rid]['sha256']==r['pdf_sha256']
  entries.append({'races':r['races'],'path':str(p),'pdf_sha256':sha(p),'receipt_sha256':sha(fact_receipt),'candidate_points':0,'status':'SELECTED_FACT_ONLY_PROOF'})
 ids=[rid for p in entries for rid in p['races']];assert len(ids)==len(set(ids))
 w=PdfWriter()
 for i,e in enumerate(entries,1):
  p=PdfReader(e['path']);assert len(p.pages)==1;pg=p.pages[0];W,H=float(pg.mediabox.width),float(pg.mediabox.height)
  stream=io.BytesIO();c=canvas.Canvas(stream,pagesize=(W,H));c.setFillColorCMYK(0,0,0,0);c.rect(W/2-15,7,30,14,fill=1,stroke=0);c.setFillColorCMYK(0,0,0,1);c.setFont('Helvetica-Bold',8);c.drawCentredString(W/2,10,str(i));c.save();stream.seek(0);pg.merge_page(PdfReader(stream).pages[0]);w.add_page(pg)
  e['page']=i
 with out.open('xb') as f:w.write(f)
 assert len(PdfReader(out).pages)==len(entries)
 receipt={'classification':'ADVANCE_PROOF_NOT_FINAL_ISSUE','full_edition_issued':False,'inventory_sha256':sha(inventory),'date':inv['date'],'pages':entries,'coverage_races':len(ids),'expected_races':inv['expected_races'],'candidate_points':sum(e['candidate_points'] for e in entries),'pdf_sha256':sha(out)}
 with out.with_suffix('.receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
 return receipt
if __name__=='__main__':
 import sys
 print(assemble(*sys.argv[1:]))
