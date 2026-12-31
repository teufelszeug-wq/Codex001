"""Parse official Banei double-layout PDFs; verify both independent layouts.
Only registered runners, weight/jockey/frame/sex/age; no historic result inference.
"""
from pathlib import Path
import re,subprocess,json,unicodedata,hashlib,argparse
from datetime import datetime
COLOR='白黒赤青黄緑橙桃'
N=lambda s:unicodedata.normalize('NFKC',s)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def parse(path,layout,day):
    path=Path(path)
    if layout==1:cols=[(1,x,w,1203) for x,w in [(0,425),(425,425),(850,425),(1270,430)]]
    else:cols=[(p,x,439,1241) for p in [1,2] for x in [0,439]]
    text=N(subprocess.check_output(['pdftotext','-layout',str(path),'-'],text=True))
    if datetime.fromisoformat(day).strftime('%-m月%-d日') not in text:raise ValueError('wrong source date')
    out={}
    for page,x,w,h in cols:
        src=N(subprocess.check_output(['pdftotext','-f',str(page),'-l',str(page),'-layout','-x',str(x),'-y','0','-W',str(w),'-H',str(h),str(path),'-'],text=True))
        race=None
        for i,line in enumerate(src.splitlines()):
            m=re.match(r'^\s*第\s*(\d+)\s*競走',line)
            if m:
                race=int(m[1]);assert race not in out
                out[race]={'rows':[],'markers':[],'post_time':None};continue
            if race is None:continue
            r=out[race]
            m=re.search(r'発走時刻\s*(\d+)時(\d+)',line)
            if m:
                assert r['post_time'] is None;r['post_time']=f'{int(m[1]):02d}:{m[2]}'
            m=re.match(r'^\s*(?:(\d+)\s+([白黒赤青黄緑橙桃])\s+)?(\d+)\s+(\S+)\s+(\d{3})\s+([☆△▲]?\s*[^\s☆△▲]+)\s+(\S+)(.*)',line)
            if m:
                f,col,n,name,weight,a,b,end=m.groups();n=int(n)
                if f:r['markers'].append((int(f),col))
                j=re.sub(r'^[☆△▲]\s*','',a)+b
                # Only the exact nearby sex/age text; do not derive birth date.
                age=None;sex=None
                sex_age=re.match(r'^\s*(牡|牝|セン|騸)?\s*(\d{1,2})(?:\s|$)',end)
                if sex_age:
                    sex=sex_age[1];age=int(sex_age[2])
                    if not sex:sex='セン' if 'セン' in src.splitlines()[i-1] else None
                r['rows'].append(dict(number=n,name=name,weight=int(weight),jockey=j,sex=sex,age=age,raw_line=line.strip()))
            else:
                m=re.match(r'^\s*(\d+)\s+([白黒赤青黄緑橙桃])(?:\s|$)',line)
                if m:r['markers'].append((int(m[1]),m[2]))
    assert len(out)==12,set(out)
    for no,r in out.items():
        hs=r['rows'];n=len(hs);assert [h['number'] for h in hs]==list(range(1,n+1)),(layout,no,hs)
        assert r['markers']==[(i+1,c) for i,c in enumerate(COLOR[:min(8,n)])],(layout,no,r['markers'])
        assert 2<=n<=10 and r['post_time']
        for h in hs:
            i=h['number'];h['frame']=i if n<=8 or i<=16-n else 16-n+(i-(16-n)+1)//2
    return out
def cards(path1,path2,schedule,captures):
    day=schedule['date'];venue='帯広ば';v=schedule['venues'][venue];a=parse(path1,1,day);b=parse(path2,2,day)
    source=[dict(captures[k],classification='OFFICIAL_BANEI_CARD_PDF') for k in ('run1','run2')]
    for p,s in zip((path1,path2),source):
        assert sha(p)==s['sha256'] and s['url'].startswith('https://')
    out=[]
    for x in v['races']:
        n=int(x['race_no']);r=a[n];s=b[n];t=x['post_time'];post=datetime.fromisoformat(f'{day}T{t}:00+09:00')
        assert t==r['post_time']==s['post_time'];assert all(datetime.fromisoformat(z['observed_at'])<post for z in source)
        assert len(r['rows'])==len(s['rows'])==x['registered'];assert not x.get('change')
        hs=[]
        for q,h in zip(r['rows'],s['rows']):
            assert all(h[z]==q[z] for z in ('number','name','weight','jockey','frame')),(n,q,h)
            for field in ('sex','age'):
                if h[field] is None:h[field]=q[field]
                elif q[field] is not None:assert h[field]==q[field]
            hs.append({**h,'raw_other_layout_line':q['raw_line'],'past_runs':[],'pedigree':{'sire':None,'dam':None,'damsire':None},'birth_date':None})
        out.append(dict(race_id=f'{day.replace("-","")}-NAR-{venue}-{n:02d}',race_no=n,venue=venue,name=x['name'],post_time=post.isoformat(),distance=200,turn='直',surface='banei',race_type='banei',stage='NUMBERED_CONFIRMED',model_family='banei_separate',horses=hs,expected_count=len(hs),official_cancelled_numbers=[],official_grade=x.get('grade') or None,sources=source,result_fields_excluded=['target results','target post-race fields'],data_limitations=['生年月日・過去走・血統詳細未取り込み、実戦数値の推測補完なし','ばんえい専用予測モデル未実装']))
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--schedule',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    sc=json.loads(a.schedule.read_text());src=json.loads((a.source_dir/'captures.json').read_text());cs=cards(a.source_dir/'run1.pdf',a.source_dir/'run2.pdf',sc,src)
    for c in cs:
        c['sources'].append(dict(url=sc['venues']['帯広ば']['source'],sha256=sha(a.schedule),observed_at=sc['checked_at'],classification='VISIBLE_OFFICIAL_SCHEDULE_TRANSCRIPTION'))
    a.out.mkdir(exist_ok=False)
    for c in cs:
        path=a.out/('obihiro_%02d'%c['race_no']);path.mkdir();(path/'card.json').write_text(json.dumps(c,ensure_ascii=False,indent=2))
    print(len(cs),sum(x['expected_count'] for x in cs),sum(h['age'] is not None and h['sex'] is not None for c in cs for h in c['horses']))
