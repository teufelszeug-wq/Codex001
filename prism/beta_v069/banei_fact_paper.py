"""Fact-only Banei newspaper pages. No regular dirt engine or virtual tickets."""
import argparse,json,hashlib
from pathlib import Path
from datetime import datetime,timezone
from generic_paper import Page,C,W,H,L,R,DPI
from prism_beta.core import validate
from pypdf import PdfReader
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write_pages(card_dir,cfgfile,out):
    paths=sorted(Path(card_dir).glob('*/card.json'))
    cards=[json.loads(p.read_text()) for p in paths];assert len(cards)==12 and [c['race_no'] for c in cards]==list(range(1,13))
    for c in cards:
        validate({**c,'horses':[{k:v for k,v in h.items() if k!='pedigree'} for h in c['horses']]});assert c['surface']=='banei' and c['race_type']=='banei'
    out.mkdir(exist_ok=False)
    cfg=json.loads(Path(cfgfile).read_text());audits={};palette=['white','black','red','blue','yellow','green','orange','pink']
    for start in (0,4,8):
        p=Page(cfg)
        p.box(R-410,54,R,179,fill=C(cfg['masthead']['background']));p.horizontal('PRISM',R-205,71,75,380,95,True,p.white);p.vertical('帯広・出走情報',R-460,54,31,143,45,minsize=19);p.vertical('一月三日',L+35,54,31,145,45,minsize=23)
        p.line(L,204,R,204,7,p.black)
        for idx,c in enumerate(cards[start:start+4]):
            y=226+idx*1100;end=y+1055;hs=c['horses'];edge=R-365;cw=(edge-L)/len(hs)
            p.box(edge,y,R,end,fill=C([3,0,8,0]),outline=p.black,width=4)
            p.horizontal(str(c['race_no'])+'R',edge+130,y+25,65,208,90,True);p.horizontal(c['post_time'][11:16],edge+130,y+125,42,208,60,True)
            p.vertical(c['name'],R-74,y+35,48,780,76,True,minsize=25);p.vertical('二百メートル・直線',edge+128,y+240,35,500,54,minsize=25);p.vertical('ばんえい',edge+226,y+240,35,400,54)
            for i,h in enumerate(hs):
                x2=edge-i*cw;x1=x2-cw;cx=(x1+x2)/2;frame=h['frame'];color=palette[frame-1]
                p.box(x1,y,x2,y+70,fill=C(p.pal[color]),outline=p.black,width=2);p.horizontal(str(frame)+'枠',cx,y+12,36,cw-12,48,True,p.white if color in ('black','red','blue','green') else p.black)
                p.box(x1,y+70,x2,end,outline=p.rule,width=2);p.horizontal(str(h['number']),cx,y+83,48,cw-12,64,True)
                p.vertical(h['name'],cx,y+155,56,520,cw*.39,True,minsize=34,label='horse_name')
                ped=h.get('pedigree',{});p.vertical(ped.get('sire') or '未確認',cx+cw*.28,y+177,28,475,cw*.23,minsize=20);p.vertical(ped.get('dam') or '未確認',cx-cw*.28,y+177,28,475,cw*.23,minsize=20)
                p.line(x1,y+680,x2,y+680,2);p.vertical(h['jockey'],cx,y+696,34,190,cw*.45,minsize=25);p.horizontal(f"{h['weight']:g}kg",cx,y+918,42,cw-12,55,True);p.horizontal((h.get('sex') or '不明')+str(h.get('age') or '—'),cx,y+987,25,cw-10,43)
        p.line(L,4630,R,4630,5,p.black)
        p.article('公式出走表二種類の馬番、馬名、騎手、負担重量を照合。ばんえい専用能力モデルは未実装のため事実のみ。父母は公式出走表より。母父・前走・当日馬場水分は未収録、予想印と仮想券はありません。曳く重量は平地の斤量と異なります。',R,L,4650,H-30,32,minsize=24)
        f=out/f'帯広_{start+1:02d}-{start+4:02d}.pdf';p.im.save(f,resolution=DPI,quality=92);p.im.convert('RGB').resize((1000,1414)).save(f.with_suffix('.png'))
        assert len(PdfReader(f).pages)==1
        audits[f.name]={'pdf_sha256':sha(f),'races':[c['race_id'] for c in cards[start:start+4]],'font_audit':p.audit}
    r=dict(classification='FACT_ONLY_BANEI_LAYOUT_PROOF_NOT_ISSUED',model_family='banei_separate',forecast_created=False,virtual_bet_created=False,registered=sum(len(c['horses']) for c in cards),races=12,source_card_sha256={c['race_id']:sha(f) for c,f in zip(cards,paths)},generated_at=datetime.now(timezone.utc).isoformat(),pages=audits)
    (out/'receipt.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));return r
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cards',type=Path,required=True);p.add_argument('--config',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    r=write_pages(a.cards,a.config,a.out);print(r['registered'],r['races'],len(r['pages']))
