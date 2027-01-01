"""Independent retrospective, condition-specific JRA clock reference.

No result-derived target forecast, payout, betting or publication. All
benchmark races strictly precede the PRIOR performance itself, not merely the
target. A rail setting not proved by the source remains unknown and any turf
reference using it is limited, not like-for-like rail-adjusted speed.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import date,datetime
from fractions import Fraction
from statistics import median
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import re,unicodedata,json
from jra_result_adapter_v070 import result_identity
from jra_numeric_v070 import official_horse,raw,digest,req,dt,write_once

VERSION='JRA_MATCHED_PRIOR_CLOCK_REFERENCE_v1'
MIN_RACES=3
MIN_DAYS=3
MIN_FINISHERS=24
MIN_RACE_FINISHERS=5
KEYS=('venue','surface','distance','route','rail','going','category','race_class','grade','rule','weight_rule')
def tx(e):return ' '.join(e.text_content().split())
def norm(s):return unicodedata.normalize('NFKC',s or '').strip()
def only(xs,msg):
    req(len(xs)==1,msg);return xs[0]
def tenths(s):
    m=re.fullmatch(r'(\d+):(\d{2})\.(\d)',s or '')
    if not m or int(m[2])>=60:return None
    a=(int(m[1])*60+int(m[2]))*10+int(m[3])
    return a if 300<=a<=10000 else None
def key(x):
    return tuple(x[k] for k in KEYS)
def collect_race(p,as_of):
    p=Path(p);b=p.read_bytes();cap=p.with_suffix('.capture.txt').read_text().splitlines()
    req(len(cap)==3 and sha256(b).hexdigest()==cap[2],'official result SHA mismatch')
    at,url,h=cap
    d,rid,post,venue=result_identity(b,url)
    req(post<=dt(at)<=as_of,'capture is missing or beyond archive observation cutoff')
    # Source path is not itself an identity; compare the verified official URL/header.
    m=re.fullmatch(r'(\d{8})_jra_([a-z]+)(\d\d)_result.html',p.name)
    req(m and rid==f'{m[1]}-JRA-{m[2].upper()}-{m[3]}','official result archive name mismatch')
    day=post.date().isoformat()
    hdr=only(d.xpath('//div[@class="race_header"]'),'header')
    def field(c):
        return norm(tx(only(hdr.xpath('.//div[@class="cell '+c+'"]'),'header field '+c)))
    course=field('course')
    mt=re.fullmatch(r'コース:\s*([\d,]+)メートル\((芝|ダート)・([^)]*)\)',course)
    if not mt:return dict(race_id=rid,day=day,classification='UNSUPPORTED_OR_JUMP',source_sha=h,source_url=url,capture_at=at)
    surface='turf' if mt[2]=='芝' else 'dirt';distance=int(mt[1].replace(',',''));route=' '.join(mt[3].split())
    req(600<=distance<=5000 and route,'invalid course')
    # Only an explicitly printed rail setting is accepted. No inference from meeting/day.
    rs=re.findall(r'(?<![A-Z])([ABCD])コース',norm(tx(hdr)))
    rail='NOT_APPLICABLE' if surface=='dirt' else rs[0] if len(set(rs))==1 else 'UNKNOWN'
    if surface=='dirt' and rs:rail='NOT_APPLICABLE' # rail letter refers to turf if shown
    baba=only(hdr.xpath('.//li[@class="'+('turf' if surface=='turf' else 'durt')+'"]//span[@class="txt"]'),'surface going')
    going=norm(tx(baba));req(going in ('良','稍重','重','不良'),'unsupported going')
    category=field('category');race_class=field('class');rule=field('rule');weight_rule=field('weight')
    names=hdr.xpath('.//span[@class="race_name"]');race_name=norm(tx(names[0])) if len(names)==1 else None
    grade_alt=hdr.xpath('.//span[contains(concat(" ",normalize-space(@class)," ")," grade_icon ")]//img/@alt')
    req(len(grade_alt)<=1,'ambiguous grade')
    grade=norm(grade_alt[0]) if grade_alt else 'NO_GRADE_ICON'
    req(category and race_class and weight_rule,'missing class or age')
    condition=dict(venue=venue,surface=surface,distance=distance,route=route,rail=rail,going=going,category=category,race_class=race_class,grade=grade,rule=rule,weight_rule=weight_rule)
    runners=[];seen=set();starts=0
    for row in d.xpath('//tr[td[@class="place"] and td[@class="horse"]]'):
        cells={t.get('class'):t for t in row.xpath('./td')}
        n=int(tx(cells['num']));status=norm(tx(cells['place']));a=only(cells['horse'].xpath('.//a[contains(@href,"accessU.html")]'),'official horse')
        c=parse_qs(urlparse(a.get('href')).query)['CNAME'][0]
        hm=re.search(r'dud(?:10|00)(\d{10})/',c);req(hm,'official horse ID')
        oid='JRA:'+hm[1];req(oid not in seen,'duplicate horse ID');seen.add(oid)
        if status not in ('取消','除外'):starts+=1
        tm=tenths(norm(tx(cells['time'])))
        if not status.isdigit() or tm is None:continue
        fin=int(status);req(1<=fin<=18 and 1<=n<=18,'rank or number')
        runners.append(dict(official_horse_id=oid,name=tx(a),number=n,finish=fin,time_tenths=tm))
    req(1<=starts<=18 and len(runners)<=starts,'start count')
    # Equal weighting per race median; don't over-weight a large field.
    med=str(Fraction(median([x['time_tenths'] for x in runners]))) if len(runners)>=MIN_RACE_FINISHERS else None
    return dict(race_id=rid,day=day,classification='FLAT_OFFICIAL_ARCHIVE',source_sha=h,source_url=url,capture_at=at,condition=condition,race_name=race_name,starters=starts,runners=runners,median_clock_tenths=med)

def benchmark(prior,races,*,min_races=MIN_RACES,min_days=MIN_DAYS,min_finishers=MIN_FINISHERS):
    """Only earlier dates and exact condition; no candidate or future day."""
    req(prior['classification']=='FLAT_OFFICIAL_ARCHIVE','prior flat result required')
    date.fromisoformat(prior['day'])
    ids=set();good=[]
    for r in races:
        if r['classification']!='FLAT_OFFICIAL_ARCHIVE' or r['day']>=prior['day'] or key(r['condition'])!=key(prior['condition']) or r['median_clock_tenths'] is None:continue
        req(r['race_id'] not in ids,'duplicate benchmark race');ids.add(r['race_id']);good.append(r)
    good.sort(key=lambda x:(x['day'],x['race_id']))
    days=len(set(r['day'] for r in good));count=sum(len(r['runners']) for r in good)
    base=dict(prior_date=prior['day'],condition=prior['condition'],races=len(good),distinct_days=days,finishers=count,source_races=[dict(race_id=r['race_id'],day=r['day'],sha256=r['source_sha'],finishers=len(r['runners']),median_clock_tenths=r['median_clock_tenths']) for r in good],median_clock_tenths=None,status='HOLD_LOW_SAMPLE')
    if len(good)>=min_races and days>=min_days and count>=min_finishers:
        med=median([Fraction(r['median_clock_tenths']) for r in good])
        base.update(median_clock_tenths=str(med),status='LIMITED_UNKNOWN_RAIL' if prior['condition']['surface']=='turf' and prior['condition']['rail']=='UNKNOWN' else 'MATCHED_CONDITION_REFERENCE')
    return base

def build_index(races):
    by=defaultdict(list);horse=defaultdict(list);seen=set()
    for r in races:
        req(r['race_id'] not in seen,'duplicate official race');seen.add(r['race_id'])
        if r['classification']!='FLAT_OFFICIAL_ARCHIVE':continue
        by[key(r['condition'])].append(r)
        for h in r['runners']:horse[(r['day'],h['official_horse_id'])].append((r,h))
    return by,horse

def match(prior,oid,idx):
    # Exact horse ID + date; require profile's independently observed venue,
    # surface, distance, going, rank and clock; no name-only or inferred join.
    c=tenths(prior.get('time'));rr=[]
    if c is None or not oid:return None,'NO_PRIOR_CLOCK_OR_ID'
    for r,h in idx.get((prior['date'],oid),[]):
        k=r['condition']
        if all(prior.get(i)==k[i] for i in ('venue','surface','distance','going')) and prior.get('finish')==h['finish'] and c==h['time_tenths'] and prior.get('field_size')==r['starters']:rr.append((r,h))
    if len(rr)!=1:return None,'NO_UNIQUE_OFFICIAL_PRIOR_MATCH'
    return rr[0],None

def profile_key(p):
    return tuple(p.get(k) for k in ('date','venue','race','distance','surface','race_type','field_size','finish','going','time'))
def reference(card,races,*,archive_at,index=None):
    # Card only contains historical fields; result-derived card archive only.
    from jra_numeric_v070 import _validate
    target=_validate(card,'ARCHIVE',archive_at).isoformat()
    by,horse=index or build_index(races)
    report=[];memo={}
    for h in sorted(card['horses'],key=lambda x:x['number']):
        rows=[];oid=h['official_horse_id']
        for p in sorted(h.get('past_runs',[]),key=lambda x:(x['date'],x.get('venue'),x.get('race')),reverse=True)[:5]:
            req(p['date']<target,'target-or-future prior')
            if p.get('surface')!=card['surface'] or p.get('race_type')!='flat':continue
            found,reason=match(p,oid,horse)
            row=dict(date=p['date'],venue=p.get('venue'),race=p.get('race'),distance=p.get('distance'),surface=p.get('surface'),going=p.get('going'),clock_tenths=tenths(p.get('time')),source_profile=p['source'],status=reason,clock_reference=None)
            if found:
                r,rr=found;req(r['day']<target,'future archived performance')
                if r['race_id'] not in memo:memo[r['race_id']]=benchmark(r,by[key(r['condition'])])
                b=memo[r['race_id']];row.update(prior_race_id=r['race_id'],prior_race_sha=r['source_sha'],condition=r['condition'],status=b['status'],benchmark_id=digest(b))
                if b['median_clock_tenths'] is not None:
                    v=(Fraction(b['median_clock_tenths'])-rr['time_tenths'])*Fraction(100,r['condition']['distance'])
                    # seconds faster (+) or slower (-) than matched median per 1000m.
                    row['clock_reference']=str(v)
                    row['clock_reference_rounded']=round(float(v),4)
            rows.append(row)
        report.append(dict(number=h['number'],name=h['name'],official_horse_id=oid,prior_clock_rows=rows))
    # Compare only within an identical verified historical condition (separate
    # going, grade, course, rail); no cross-condition combined rank or score.
    groups=defaultdict(dict)
    for h in report:
        for p in h['prior_clock_rows']:
            if p['clock_reference'] is None:continue
            d=groups[key(p['condition'])];d.setdefault(h['number'],[]).append(Fraction(p['clock_reference']))
    views=[]
    for k,g in sorted(groups.items()):
        c=dict(zip(KEYS,k));values={n:median(a) for n,a in g.items()}
        status='PARTIAL_COMPARISON_ONLY'
        ranking=[]
        if c['surface']=='turf' and c['rail']=='UNKNOWN':status='LIMITED_UNKNOWN_RAIL_NO_RANK'
        elif len(values)==len(report) and len(set(values.values()))>1:
            status='COMPLETE_HISTORICAL_CONDITION_REFERENCE'
            for s in sorted(set(values.values()),reverse=True):
                numbers=sorted(n for n,v in values.items() if v==s)
                ranking.append(dict(rank_from=1+sum(len(x['numbers']) for x in ranking),numbers=numbers,seconds_per_1000m=str(s)))
        elif len(values)==len(report):status='HOLD_ALL_TIED'
        views.append(dict(condition=c,covered=len(values),field=len(report),status=status,ranking=ranking,values={str(n):str(v) for n,v in sorted(values.items())}))
    return dict(schema=VERSION,classification='RETROSPECTIVE_CONDITION_CLOCK_REFERENCE_ONLY',race_id=card['race_id'],target_date=target,card_sha=digest(card),rows=report,benchmarks={digest(b):b for b in memo.values()},condition_views=views,formal_forecast=False,calibration='NOT_CALIBRATED',win_probability=None,expected_value=None,tickets=[],actual_purchase=False,publication_authorized=False)
