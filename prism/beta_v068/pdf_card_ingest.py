"""Offline official daily race-card PDF reader; no acquisition, no target results.
Expect a SHA-pinned venue PDF plus independently viewed official race menu.
All outputs are new, immutable draft cards; no public release or betting.
"""
import argparse,hashlib,json,re,subprocess,unicodedata
from datetime import date,datetime,timezone
from pathlib import Path

colors=['白','黒','赤','青','黄','緑','橙','桃']
def norm(s):return unicodedata.normalize('NFKC',s).strip()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read_json(p):return json.loads(Path(p).read_text())
def parse_venue(pdf, day, venue, schedule, source):
    pdf=Path(pdf); day=date.fromisoformat(day)
    if sha(pdf)!=source['sha256']:raise ValueError('venue PDF sha mismatch')
    captured=datetime.fromisoformat(source['observed_at'])
    if captured.tzinfo is None:raise ValueError('timezone required')
    if 'https://' not in source['url']:raise ValueError('missing official source')
    lines=subprocess.check_output(['pdftotext','-raw',str(pdf),'-']).decode().splitlines()
    text='\n'.join(lines)
    head='\n'.join(lines[:12]); assert re.search(rf'{day.month}月{day.day}日',norm(head)),('PDF date',head)
    assert venue.replace('ば','')+'競馬' in head,('PDF venue',head)
    starts=[i for i,l in enumerate(lines) if re.fullmatch(r'\d+\s*R',norm(l))]
    by={int(x['race_no']):x for x in schedule}
    if len(by)!=len(schedule):raise ValueError('duplicate race numbers in schedule')
    rows=[]
    for ix,st in enumerate(starts):
        race_no=int(re.match(r'\d+',norm(lines[st])).group()); s=by[race_no]
        end=starts[ix+1] if ix+1<len(starts) else len(lines);chunk=lines[st+1:end]
        off=next(m for t in chunk[:15] if (m:=re.search(r'発走時刻\s*(\d+)時(\d+)分',norm(t))))
        dt=f'{int(off[1]):02d}:{off[2]}';assert dt==s['post_time'],(venue,race_no,dt,s['post_time'])
        post=datetime.fromisoformat(f'{day}T{dt}:00+09:00')
        if captured>=post:raise ValueError('post-off capture')
        di=next(m for t in chunk[:8] if (m:=re.fullmatch(r'([0-9,]+)m',norm(t))))
        distance=int(di[1].replace(',',''));assert distance==int(re.search(r'\d+',s['course'])[0]),(venue,race_no)
        horses=[]; anchors=[]
        for j,l in enumerate(chunk):
            mm=re.fullmatch(r'(\d+)\s+(\S+)(?:\s+中同名)?',norm(l))
            if not mm:continue
            near=chunk[j+1:j+9]
            birth=next((m for t in near if (m:=re.search(r'(\d{2})\.(\d{2})\.(\d{2})$',norm(t)))),None)
            sex=next((m for t in near if (m:=re.fullmatch(r'([牡牝\ue577セン騸]+)\s*(\d+)\s+(.+毛)',norm(t)))),None)
            ped=[re.sub(r'^(日輓|半血|ペル系|ペル|輓交種|ブル系|サラ)\s*','',t.strip()) for t in near if re.match(r'^(日輓|半血|ペル系|ペル|輓交種|ブル系|サラ)',t.strip())]
            w=next((m for t in near if (m:=re.fullmatch(r'(\d{2,4}\.\d)\s+(.+)',norm(t)))),None)
            if not (birth and sex and len(ped)>=2 and w):continue
            i=int(mm[1]);age=int(sex[2]);year=day.year-age
            assert year%100==int(birth[1])
            bd=date(year,int(birth[2]),int(birth[3]))
            jockey=re.sub(r'^[▲△◇☆★\ue000-\uf8ff]+','',re.sub(r'\s+','',w[2]))
            horses.append(dict(number=i,frame=None,name=mm[2],birth_date=bd.strftime('%Y%m%d'),sex=sex[1] if sex[1] in ('牡','牝') else 'セン',age=age,coat=sex[3],weight=float(w[1]),jockey=jockey,pedigree=dict(sire=ped[0],dam=ped[1],damsire=None,source=source['url']),jockey_profile_url=None,horse_profile_url=None,trainer=None,past_runs=[],raw_visible_line=l,raw_jockey=w[2]))
            anchors.append(j)
        assert [h['number'] for h in horses]==list(range(1,s['registered']+1)),(venue,race_no,len(horses),s['registered'])
        # Frame markers are visually centered, so raw PDF order may put
        # a group marker after either member. Verify each standard group
        # against the explicitly printed color and number, never use an
        # unverified formula alone.
        N=len(horses);assert N<=16
        seen=[]
        for k,h in enumerate(horses):
            i=h['number']; expected=i if N<=8 or i<=16-N else 16-N+(i-(16-N)+1)//2
            h['frame']=expected
            lines_h=chunk[anchors[k]+1:anchors[k+1] if k+1<len(anchors) else len(chunk)]
            matches=[(colors.index(norm(l))+1,int(norm(lines_h[j+1]))) for j,l in enumerate(lines_h[:-1]) if norm(l) in colors and norm(lines_h[j+1]).isdigit()]
            for col,f in matches:
                assert col==f==expected,(venue,race_no,i,col,f,expected)
                seen.append(f)
        assert seen==list(range(1,min(8,N)+1)),(venue,race_no,seen)
        banei=venue=='帯広ば'; turn=s['course'][0]; assert turn in ('右','左','直')
        cancellation=s.get('cancelled_numbers',[])
        if s.get('change') and '取消' in s['change'] and not cancellation:raise ValueError('cancelled number unconfirmed')
        assert len(cancellation)==len(set(cancellation)) and set(cancellation)<={h['number'] for h in horses}
        horses=[h for h in horses if h['number'] not in cancellation];assert horses
        rows.append(dict(race_id=f'{day:%Y%m%d}-NAR-{venue}-{race_no:02d}',venue=venue,name=s['name'],post_time=post.isoformat(),distance=distance,turn=turn,surface='banei' if banei else 'dirt',race_type='banei' if banei else 'flat',stage='NUMBERED_CONFIRMED',model_family='banei_separate' if banei else 'nar_dirt',horses=horses,expected_count=len(horses),official_cancelled_numbers=cancellation,official_cancelled_source=s.get('cancellation_source'),official_grade=s.get('grade') or None,sources=[dict(source,classification='OFFICIAL_VENUE_PDF',frame_basis='PDF_COLOR_AND_NUMBER')],result_fields_excluded=['target results','target post-race fields']))
    assert {int(x['race_id'].split('-')[-1]) for x in rows}==set(by)
    return sorted(rows,key=lambda x:x['race_id'])

def cli():
    a=argparse.ArgumentParser();a.add_argument('--pdf',type=Path,required=True);a.add_argument('--schedule',type=Path,required=True);a.add_argument('--venue',required=True);a.add_argument('--capture',type=Path,required=True);a.add_argument('--out',type=Path,required=True);args=a.parse_args()
    sched=read_json(args.schedule);source=read_json(args.capture);v=sched['venues'][args.venue]
    rows=parse_venue(args.pdf,sched['date'],args.venue,v['races'],source)
    # A fresh directory is mandatory; never mutate an archive.
    args.out.mkdir(exist_ok=False)
    for row in rows:
        d=args.out/row['race_id'];d.mkdir()
        row['sources'].append(dict(url=v['source'],sha256=sha(args.schedule),observed_at=sched['checked_at'],classification='VISIBLE_OFFICIAL_SCHEDULE_TRANSCRIPTION'))
        (d/'card.json').write_text(json.dumps(row,ensure_ascii=False,indent=2))
    print(len(rows),sum(x['expected_count'] for x in rows))
if __name__=='__main__':cli()
