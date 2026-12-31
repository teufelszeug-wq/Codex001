import json,hashlib,io,sys
from pathlib import Path
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def j(p):return json.loads(Path(p).read_text())
def assemble(invfile,revdir,out):
 inv=j(invfile);rev=Path(revdir);out=Path(out);w=PdfWriter();rows=[]
 for i,d in enumerate(sorted(rev.iterdir()),1):
  if not d.is_dir():raise ValueError(d)
  p=d/'paper.pdf';r=d/'paper.receipt.json';rr=j(r);rid=rr['race_id'];row=next(x for x in inv['rows'] if x['race_id']==rid)
  assert rr['field']==row['active'] and rr['card_sha256']==row['card_sha256'] and rr['forecast_sha256']==row['forecast_sha256'] and rr['virtual_ledger_sha256']==row['ledger_sha256']
  assert len([q for q in rr['font_audit'] if q['label'].startswith('horse_')])==rr['field']
  reader=PdfReader(p);assert len(reader.pages)==1;pg=reader.pages[0];W,H=map(float,(pg.mediabox.width,pg.mediabox.height));b=io.BytesIO();c=canvas.Canvas(b,pagesize=(W,H));c.setFillColorCMYK(0,0,0,0);c.rect(W/2-15,4,30,23,fill=1,stroke=0);c.setFillColorCMYK(0,0,0,1);c.setFont('Helvetica-Bold',8);c.drawCentredString(W/2,10,str(i));c.save();b.seek(0);pg.merge_page(PdfReader(b).pages[0]);w.add_page(pg)
  rows.append(dict(race_id=rid,page=i,source_proof_sha=sha(p),paper_receipt_sha=sha(r),card_sha256=row['card_sha256'],forecast_sha256=row['forecast_sha256'],ledger_sha256=row['ledger_sha256'],field=row['active'],virtual_points=row['virtual_points']))
 with out.open('xb') as f:w.write(f)
 assert len(PdfReader(out).pages)==len(rows)
 rec=dict(classification='ADVANCE_PROOF_NOT_FINAL_ISSUE',full_edition_issued=False,inventory_sha256=sha(invfile),date=inv['date'],pages=rows,coverage_races=len(rows),expected_races=inv['expected_races'],candidate_points=sum(x['virtual_points'] for x in rows),pdf_sha256=sha(out));out.with_suffix('.receipt.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2));return rec
if __name__=='__main__':print(assemble(*sys.argv[1:]))
