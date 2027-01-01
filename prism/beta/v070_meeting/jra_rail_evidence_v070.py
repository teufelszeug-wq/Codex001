"""Daily official JRA turf rail evidence, independent of frozen v1 clocks.

No train/forecast/wager/publication. A daily PDF and verified race-result
archive must independently agree on the exact date, venue and meeting/day.
Unknown/conflicting conditions never become a strict reference by inference.
"""
from pathlib import Path
from datetime import date
from hashlib import sha256
from urllib.parse import urlparse,parse_qs
import re,unicodedata,copy
import fitz
from jra_result_adapter_v070 import VENUES
from jra_clock_reference_v070 import reference,build_index,VERSION,key
from jra_numeric_v070 import req,dt,digest

SCHEMA='JRA_OFFICIAL_DAILY_RAIL_EVIDENCE_v1'
def normalize(s):return unicodedata.normalize('NFKC',s)
def parse_daily_header(text):
    # Summary header as printed, not meeting schedule or inferred rail.
    s=normalize(text)
    pattern=r'\((\d{4})年\s*(\d+)\s*(札幌|函館|福島|新潟|東京|中山|中京|京都|阪神|小倉)\)\s*第\s*(\d+)日\s*(\d+)月\s*(\d+)日\([^)]*\)\s*[^\n]{1,20}\s*馬場\s*\(芝\s*([ABCD])コース\)'
    found=list(re.finditer(pattern,s))
    req(len(found)==1,'missing or ambiguous printed day and rail header')
    m=found[0];y,meet,jp,md,mo,dd,rail=m.groups()
    req(1<=int(meet)<=12 and 1<=int(md)<=18,'invalid meeting')
    day=date(int(y),int(mo),int(dd)).isoformat()
    req(len(re.findall(r'\(芝\s*[ABCD]コース\)',s))==1,'multiple printed rail labels')
    return dict(day=day,venue=jp,meeting=int(meet),meeting_day=int(md),rail=rail,printed_header=m.group(0))

def read_daily_pdf(path,archive_at):
    p=Path(path);b=p.read_bytes();cap=p.with_suffix('.capture.txt').read_text().splitlines()
    req(len(cap)==3 and sha256(b).hexdigest()==cap[2],'daily PDF SHA mismatch')
    at,url,h=cap
    u=urlparse(url)
    req(u.scheme=='https' and u.netloc=='www.jra.go.jp' and not u.query and not u.fragment,'not official daily PDF')
    m=re.fullmatch(r'/datafile/seiseki/report/(\d{4})/(\d{4})-(\d+)([a-z]+)(\d+)\.pdf',u.path)
    req(m and m[1]==m[2] and p.name==Path(u.path).name,'daily PDF path mismatch')
    req(b.startswith(b'%PDF-'),'not PDF')
    found=[]
    with fitz.open(stream=b,filetype='pdf') as d:
        for i,page in enumerate(d,1):
            text=page.get_text()
            if re.search(r'\(芝\s*[ABCD]コース\)',normalize(text)):
                found.append((i,parse_daily_header(text)))
    req(len(found)==1,'one unambiguous PDF summary page required')
    i,v=found[0]
    req(v['day'][:4]==m[1] and v['meeting']==int(m[3]) and v['meeting_day']==int(m[5]) and VENUES[m[4].upper()][1]==v['venue'],'PDF header differs from official file identity')
    req(date.fromisoformat(v['day'])<dt(at).date() and dt(at)<=archive_at,'capture date must be after event and within archive cutoff')
    return dict(schema=SCHEMA,**v,source_url=url,source_sha256=h,observed_at=at,page=i,source_file=p.name,classification='OFFICIAL_DAILY_PDF_PRINTED_RAIL_RETROSPECTIVE')

def index_daily(records):
    groups={}
    for v in records:
        req(v['schema']==SCHEMA and v['rail'] in ('A','B','C','D'),'invalid rail evidence record')
        groups.setdefault((v['day'],v['venue']),[]).append(v)
    good={};conflict={}
    for k,vs in groups.items():
        unique={digest(v):v for v in vs}
        if len({(v['meeting'],v['meeting_day'],v['rail']) for v in unique.values()})!=1:
            conflict[k]=sorted(unique);continue
        # Store every distinct source proof, not a fabricated combined record.
        good[k]=[unique[h] for h in sorted(unique)]
    return good,conflict

def event_key(r):
    u=urlparse(r['source_url'])
    req(u.scheme=='https' and u.hostname in ('www.jra.go.jp','jra.go.jp') and u.path=='/JRADB/accessS.html','nonofficial archived result')
    q=parse_qs(u.query).get('CNAME',[]);req(len(q)==1,'result CNAME absent')
    m=re.fullmatch(r'pw01sde(?:01|10)(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})/[0-9A-Fa-f]{2}',q[0]);req(m,'invalid event key')
    track,year,meet,md,no,day=m.groups()
    vn=[(n,jp) for n,(c,jp) in VENUES.items() if c==track];req(len(vn)==1,'venue')
    n,jp=vn[0]
    req(r['race_id']==f'{day}-JRA-{n}-{no}' and year==day[:4] and r['day'].replace('-','')==day and r['condition']['venue']==jp,'result identity mismatch')
    return (r['day'],jp),int(meet),int(md)

def bind_race(r,idx,conflicts):
    if r['classification']!='FLAT_OFFICIAL_ARCHIVE':return r,None
    if r['condition']['surface']!='turf':return r,None
    k,meet,md=event_key(r)
    orig=r['condition']['rail']
    vv=idx.get(k,[])
    reason=None
    if k in conflicts:reason='CONFLICTING_DAILY_PDFS'
    elif not vv:return r,None
    elif any(v['meeting']!=meet or v['meeting_day']!=md for v in vv):reason='MEETING_MISMATCH'
    elif orig!='UNKNOWN' and orig!=vv[0]['rail']:reason='RESULT_PDF_RAIL_CONFLICT'
    c=copy.deepcopy(r)
    if reason:
        c['condition']['rail']='UNKNOWN'
        c['classification']='RAIL_EVIDENCE_CONFLICT_HOLD'
        return c,dict(race_id=r['race_id'],status=reason,result_source_sha256=r['source_sha'],prior_rail=orig,rail='UNKNOWN',evidence_ids=[digest(v) for v in vv],conflicts=conflicts.get(k,[]))
    c['condition']['rail']=vv[0]['rail']
    return c,dict(race_id=r['race_id'],status='VERIFIED_DAILY_PDF_RAIL',result_source_sha256=r['source_sha'],prior_rail=orig,rail=vv[0]['rail'],evidence_ids=[digest(v) for v in vv])

def enrich_library(races,records):
    idx,conflicts=index_daily(records);out=[];proof={}
    for r in races:
        q,p=bind_race(r,idx,conflicts);out.append(q)
        if p:proof[r['race_id']]=p
    return out,proof

def reference_with_rail(card,library,proof,*,archive_at,index=None):
    # V1 calculation is unchanged; only source-proved condition key is replaced.
    report=reference(card,library,archive_at=archive_at,index=index)
    report['schema']='JRA_MATCHED_PRIOR_CLOCK_REFERENCE_v2_RAIL_PDF'
    used={}
    races={r['race_id']:r for r in library}
    def attach(rid,sha,condition):
        r=races[rid];req(r['source_sha']==sha and key(r['condition'])==key(condition),'reference source mismatch')
        p=proof.get(rid)
        if p:used[rid]=p
        if condition['surface']=='turf' and condition['rail']!='UNKNOWN':
            if p:
                req(p['status']=='VERIFIED_DAILY_PDF_RAIL' and p['rail']==condition['rail'],'strict rail not proved')
            else:
                # Original archive v1 only accepts explicitly visible race header rail.
                used[rid]=dict(race_id=rid,status='EXPLICIT_ORIGINAL_RESULT_HEADER_RAIL',rail=condition['rail'],result_source_sha256=r['source_sha'],evidence_ids=[])
    for b in report['benchmarks'].values():
        for s in b['source_races']:
            attach(s['race_id'],s['sha256'],b['condition'])
    for h in report['rows']:
        for a in h['prior_clock_rows']:
            if a.get('prior_race_id'):
                attach(a['prior_race_id'],a['prior_race_sha'],a['condition'])
    report['rail_source_binding']=used
    report['rail_source_binding_sha']=digest(used)
    return report
