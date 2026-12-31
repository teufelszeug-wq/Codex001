"""Read-only official NAR CSV result adapter. No network or wagering.
Verify saved ZIP bytes + capture receipt, race result identity and coverage.
Incomplete types remain incomplete; never estimate a payout from finish order.
"""
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO, StringIO
from collections import defaultdict
from itertools import permutations, combinations
from datetime import datetime,timezone
from urllib.parse import urlparse
import hashlib,csv,re,json,argparse

def require(v,msg):
    if not v: raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def stamp(t):
    d=datetime.fromisoformat(t.replace('Z','+00:00'));require(d.utcoffset() is not None,'naive timestamp');return d
def positive(x):return isinstance(x,str) and x.isascii() and x.isdigit() and int(x)>0
def rows(z,suffix):
    n=[x for x in z.namelist() if x.endswith(suffix)]
    require(len(n)==1,'missing/duplicate CSV '+suffix)
    obj=list(csv.DictReader(StringIO(z.read(n[0]).decode('utf-8-sig'))))
    require(all(None not in x for x in obj),'malformed CSV')
    return obj
def data(zip_path,capture):
    b=Path(zip_path).read_bytes();lines=Path(capture).read_text().splitlines()
    require(len(lines)==3 and sha(b)==lines[2],'official ZIP/capture SHA mismatch')
    t,u,_=lines;stamp(t)
    v=urlparse(u)
    require(v.scheme=='https' and v.hostname in ('www.keiba.go.jp','keiba.go.jp') and v.path=='/KeibaWeb/DataDownload/RaceDataDownload','not official NAR download evidence')
    with ZipFile(BytesIO(b)) as z:
        require(len(set(z.namelist()))==len(z.namelist()) and z.testzip() is None,'ZIP integrity')
        return (rows(z,'_racelist.csv'),rows(z,'_horselist.csv'),rows(z,'_payback.csv'),t,u,lines[2])
def key(r):return (r['競馬場'],r['競走年月日'],r['レース番号'])
def slots():
    s=[('単勝',['単勝組番'],'単勝払戻金（円）'),('枠連',['枠複組番1','枠複組番2'],'枠複払戻金（円）'),
       ('馬連',['馬複組番1','馬複組番2'],'馬複払戻金（円）'),('馬単',['馬単組番1','馬単組番2'],'馬単払戻金（円）'),
       ('三連複',['３連複組番馬番1','３連複組番馬番2','３連複組番馬番3'],'３連複払戻金（円）'),
       ('三連単',['３連単組番馬番1','３連単組番馬番2','３連単組番馬番3'],'３連単払戻金（円）')]
    for i in range(1,4):
        s.append(('複勝',[f'複勝組番{i}'],f'複勝払戻金{i}（円）'))
        s.append(('ワイド',[f'ワイド組番{i}馬番1',f'ワイド組番{i}馬番2'],f'ワイド払戻金{i}（円）'))
    return s
def canon(k,a):return tuple(a if k in ('馬単','三連単') else sorted(a))
def expected(ranks,frames,registered):
    # rank groups occupy consecutive places (standard competition ranking).
    order=[()]
    occupied=0
    for rank,group in sorted(ranks.items()):
        if occupied>=3:break
        require(rank==occupied+1,'rank sequence gap in top3')
        take=min(3-occupied,len(group))
        order=[x+y for x in order for y in permutations(group,take)]
        occupied+=len(group)
    combos=defaultdict(set)
    for x in order:
        if len(x)>=1:combos['単勝'].add((x[0],))
        if len(x)>=2:
            for k in ('馬連','馬単'):combos[k].add(canon(k,x[:2]))
            if all(n in frames for n in x[:2]):combos['枠連'].add(canon('枠連',[frames[n] for n in x[:2]]))
        if len(x)>=3:
            for k in ('三連複','三連単'):combos[k].add(canon(k,x[:3]))
            combos['ワイド'].update(canon('ワイド',y) for y in combinations(x[:3],2))
    # Original registered count used conservatively; if official table differs,
    # no complete place table claim (sales-start field count may differ).
    depth=3 if registered>=8 else 2
    combos['複勝']={(n,) for rank,group in ranks.items() if rank<=depth for n in group}
    return combos
def adapt(zip_path,capture,race_id,*,card=None,as_of=None):
    races,horses,pay,t,u,h=data(zip_path,capture)
    as_of=as_of or datetime.now(timezone.utc)
    require(stamp(t)<=as_of,'future capture')
    m=re.fullmatch(r'(\d{8})-NAR-(.+)-(\d{2})',race_id);require(m,'wrong race ID')
    day,venue,no=m.groups();venue='帯広ば' if venue=='帯広' else venue;k=(venue,day,str(int(no)))
    rr=[r for r in races if key(r)==k];hh=[r for r in horses if key(r)==k];pp=[r for r in pay if key(r)==k]
    base=dict(race_id=race_id,observed_at=t,source_url=u,source_sha256=h,classification='OFFICIAL_CSV_RESULT_ADAPTER' if card else 'ARCHIVE_RESULT_PROOF_ONLY_NOT_LEDGER_BOUND')
    if not rr or not hh:
        return dict(base,status='PENDING',reason='MISSING_OFFICIAL_RACE_OR_HORSE_ROWS')
    require(len(rr)==1,'duplicate race metadata')
    require(all(positive(r['馬番']) for r in hh),'invalid horse number')
    by={int(r['馬番']):r for r in hh};require(len(by)==len(hh),'duplicate horse rows')
    if card:
        require(card['race_id']==race_id,'card race mismatch')
        if stamp(t)<stamp(card['post_time']):return dict(base,status='PENDING',reason='CAPTURE_BEFORE_SCHEDULED_POST')
        frozen={x['number']:x['name'] for x in card['horses']}
        pre_cancel=set(card.get('official_cancelled_numbers',[]))
        require(set(by)==set(frozen)|pre_cancel,'official registration differs from frozen field')
        require(all(by[n]['馬名']==name for n,name in frozen.items()),'horse name mismatch')
        require(all(type(x.get('frame'))!=int or str(x['frame'])==by[x['number']]['枠番'] for x in card['horses']),'official frame mismatch')
    else:frozen={n:r['馬名'] for n,r in by.items()};pre_cancel=set()
    refund={n for n,r in by.items() if not r['着順'] and r['着差'] in ('出走取消','競走除外')}
    require(pre_cancel<=refund,'preoff scratch not confirmed in result')
    if all(not r['着順'] and r['着差']=='競走取止め' for r in hh) and not pp:
        return dict(base,status='CANCELED',reason='OFFICIAL_ALL_ROWS_CANCELED',refund_numbers=[],payouts=[],special_payouts=[])
    if not pp or any(not positive(r['着順']) and r['着差'] not in ('出走取消','競走除外','競走中止','失格') for r in hh):
        return dict(base,status='PENDING',reason='NO_PAYBACK_OR_UNFINISHED_HORSE_ROWS')
    require(all(r['レース名']==rr[0]['レース名'] for r in pp),'race name mismatch in official sources')
    ranks=defaultdict(list);frames={}
    for n,r in by.items():
        if positive(r['着順']):ranks[int(r['着順'])].append(n)
        if positive(r['枠番']):frames[n]=int(r['枠番'])
    expect=expected(ranks,frames,len(by))
    seen={};partial=set()
    for r in pp:
        for kind,fields,amount in slots():
            vals=[r.get(f,'') for f in fields];a=r.get(amount,'')
            if not any(vals+[a]):continue
            if not all(positive(v) for v in vals+[a]) or int(a)<100 or int(a)%10:
                partial.add(kind);continue
            nums=canon(kind,[int(x) for x in vals]);y=int(a)
            if nums not in expect[kind]:
                partial.add(kind);continue
            index=kind,nums
            require(index not in seen or seen[index]==y,'conflicting official payouts')
            seen[index]=y
    good=[]
    for kind,want in expect.items():
        observed={nums for typ,nums in seen if typ==kind}
        if want and observed==want and kind not in partial:good.append(kind)
    # Avoid returning invalid payout rows from unverified types to downstream gate.
    safe=[dict(bet_type=kind,combination=list(nums),yen_per_100=y) for (kind,nums),y in sorted(seen.items()) if kind in good]
    return dict(base,status='FINAL',complete_bet_types=sorted(good),payouts=safe,
        refund_numbers=sorted(refund&set(frozen)),refund_combinations=[],special_payouts=[],
        frame_refund_complete=not bool(refund),unresolved_bet_types=sorted(set(k for k,_,_ in slots())-set(good)),
        official_horse_rows=len(hh),official_payout_rows=len(pp),
        rank_facts=[dict(number=n,name=r['馬名'],finish=int(r['着順']) if positive(r['着順']) else None,
            status='FINISHED' if positive(r['着順']) else r['着差']) for n,r in sorted(by.items())],
        note='Amounts copied from verified official CSV only; ranks check completeness, not prices. Frame refunds need distinct official evidence if any nonstarter. Special payouts not represented are held.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--zip',required=True,type=Path);p.add_argument('--capture',required=True,type=Path);p.add_argument('--race-id',required=True);p.add_argument('--card',type=Path);p.add_argument('--out',required=True,type=Path)
    a=p.parse_args();v=adapt(a.zip,a.capture,a.race_id,card=json.loads(a.card.read_bytes()) if a.card else None)
    with a.out.open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
    print(v['status'],v.get('complete_bet_types'))
