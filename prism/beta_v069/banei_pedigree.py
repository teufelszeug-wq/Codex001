"""Supplement Banei source cards from original PDF text coordinates; compare layouts
when visible words match; never infer unobserved maternal grandfather or DOB."""
import json,unicodedata,re,hashlib,sys,pdfplumber
from pathlib import Path
def n(s):return unicodedata.normalize('NFKC',s)
def extract(path,layout,expected):
 out={}
 with pdfplumber.open(path) as pdf:
  for ix,p in enumerate(pdf.pages):
   ws=p.extract_words()
   if layout==1:cols=[(101,315,387),(501,715,787),(915,1129,1201),(1314,1528,1600)]
   elif ix==0:cols=[(92,307,379),(494,709,781)]
   else:cols=[(80,295,367),(482,697,769)]
   for w in ws:
    name=n(w['text'])
    if name not in expected:continue
    c=next((c for c in cols if abs(w['x0']-c[0])<3),None)
    if c is None:continue
    y=w['top'];pts=[q for q in ws if c[1]-1<=q['x0']<c[2]-.5 and q['x1']<=c[2]+.1 and abs(q['top']-y)<13]
    a=n(''.join(q['text'] for q in sorted((q for q in pts if -11<q['top']-y<1),key=lambda q:q['x0'])))
    b=n(''.join(q['text'] for q in sorted((q for q in pts if 1<=q['top']-y<12),key=lambda q:q['x0'])))
    m=[re.fullmatch(r'(日輓|半血|ペル系|ペル|ブル系|輓交種|サラ)(.+)',s) for s in [a,b]]
    if all(m):
      assert name not in out
      out[name]={'sire':m[0][2],'dam':m[1][2],'sire_breed':m[0][1],'dam_breed':m[1][1],'pdf_page':ix+1,'horse_text_origin':[w['x0'],w['top']]}
 return out
def run(src_dir,card_dir,out_dir):
 src_dir=Path(src_dir);card_dir=Path(card_dir);out_dir=Path(out_dir)
 paths=sorted(card_dir.glob('*/card.json'));cards=[json.loads(p.read_text()) for p in paths]
 names={h['name'] for c in cards for h in c['horses']}
 a=extract(src_dir/'run1.pdf',1,names);b=extract(src_dir/'run2.pdf',2,names)
 print('layout1',len(a),'layout2',len(b))
 conflicts={k:(a[k],v) for k,v in b.items() if k in a and (a[k]['sire'],a[k]['dam'])!=(v['sire'],v['dam'])}
 print('conflicts',conflicts)
 assert not conflicts
 assert set(b)==names,(names-set(b))
 out_dir.mkdir(exist_ok=False)
 for c,p in zip(cards,paths):
  for h in c['horses']:
   q=b[h['name']];h['pedigree']={'sire':q['sire'],'dam':q['dam'],'damsire':None,'source':c['sources'][1]['url'],'source_sha256':c['sources'][1]['sha256'],'verification':'TWO_PDF_LAYOUTS' if h['name'] in a else 'OFFICIAL_PDF_COORDINATES_SINGLE_LAYOUT','source_position':q}
  c['data_limitations']=['生年月日・過去走・母父未収録、実戦数値の推測補完なし','ばんえい専用予測モデル未実装']
  dr=out_dir/p.parent.name;dr.mkdir();(dr/'card.json').write_text(json.dumps(c,ensure_ascii=False,indent=2))
 return len(a),len(b)
if __name__=='__main__':run(*sys.argv[1:])
