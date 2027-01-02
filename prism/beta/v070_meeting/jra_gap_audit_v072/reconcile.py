from inspect_links import *
from datetime import datetime
from jra_result_adapter_v070 import result_identity
from jra_clock_reference_v070 import tenths
from collections import Counter
from pathlib import Path
from urllib.parse import unquote
import sys
ROOT=Path('/tmp/b28');OUT=ROOT/'out';AT=None;CANDIDATE=ROOT/'c27'
REPLAY=Path('beta_coordinator_2035/PRISM_NValue_2026_replay/sources')
RIDER=Path('rider_research/sources')
sources={}
def capture(p):
 c=p.with_suffix('.capture.txt');fields=c.read_text().splitlines()
 assert len(fields)==3 and h(p.read_bytes())==fields[2]
 return fields
def race_key(url):
 m=re.fullmatch(r'https://www\.jra\.go\.jp/JRADB/accessS\.html\?CNAME=pw01sde(?:01|10)(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})/[0-9A-Fa-f]{2}',unquote(url or ''))
 assert m,url
 return m.groups()
def get_source(url):
 k=race_key(url)
 if k in sources:return sources[k]
 tr,year,me,md,no,day=k
 from jra_result_adapter_v070 import VENUES
 venue=next(v.lower() for v,(c,j) in VENUES.items() if c==tr)
 candidates=[]
 if year=='2026':candidates=[REPLAY/f'{day}_jra_{venue}{no}_result.html']
 else:
  stem=url.split('CNAME=')[1].split('/')[0]
  candidates=[RIDER/(stem+'.html'),ROOT/'historical'/(stem+'.html')]
 p=next((p for p in candidates if p.exists()),None)
 if p is None:sources[k]=None;return None
 stamp,src,sha=capture(p);assert race_key(src)==k
 d,rid,post,jp=result_identity(p.read_bytes(),src)
 assert post<=datetime.fromisoformat(stamp)<=AT
 head=d.xpath('//div[@class="race_header"]')[0]
 cat=txt(head,'.//div[@class="cell category"]')
 course=txt(head,'.//div[@class="cell course"]')
 co=re.fullmatch(r'コース：\s*([\d,]+)メートル（(.*?)）',course)
 if not co:
  # NFKC only for labels; actual text kept.
  import unicodedata
  co=re.fullmatch(r'コース:\s*([\d,]+)メートル\((.*?)\)',unicodedata.normalize('NFKC',course))
 assert co,course
 distance=int(co[1].replace(',',''));detail=co[2]
 jump='障害' in cat
 assert jump or '芝' in detail or 'ダート' in detail
 surface='dirt' if 'ダート' in detail else 'turf'
 # Jump course and footing are retained distinctly, not eligible for flat model.
 going=txt(head,'.//li[@class="'+('turf' if surface=='turf' else 'durt')+'"]//span[@class="txt"]')
 rows={}
 for tr in d.xpath('//tr[td[@class="place"] and td[@class="horse"]]'):
  cells={a.get('class'):a for a in tr.xpath('./td')}
  horse=oid(cells['horse'].xpath('.//a[contains(@href,"accessU.html")]/@href')[0])
  assert horse not in rows
  rank=txt(cells['place'],'.');clock=txt(cells['time'],'.')
  rows[horse]=dict(name=txt(cells['horse'],'.'),finish=int(rank) if rank.isdigit() else None,status=rank,time=clock,agari=txt(cells.get('f_time',cells['time']),'.'))
 starts=sum(x['status'] not in ('取消','除外') for x in rows.values())
 fact=dict(race_id=rid,day=post.date().isoformat(),venue=jp,category=cat,course=course,race_type='jump' if jump else 'flat',surface=surface,distance=distance,going=going,starters=starts,registered=len(rows),source_url=src,source_sha256=sha,observed_at=stamp,archive_locator=('annual_2026/sources/' if p.parent==REPLAY else 'rider_research/sources/' if p.parent==RIDER else 'historical/')+p.name)
 sources[k]=(fact,rows)
 return sources[k]
def raw_tenths(s):
 if re.fullmatch(r'[0-5]?\d\.\d',s or ''):
  n=int(s.replace('.',''));return n if 300<=n<600 else None
 return tenths(s)
def examine(a):
 q=a['prior'];assert datetime.fromisoformat(q['date']).date()<datetime.strptime(a['race_id'][:8],'%Y%m%d').date()
 out=dict(a,classification=None,verified_result=None,differences=[])
 if not a['result_url']:
  out['classification']='NAR_OR_NON_JRA_LINK_MISSING';return out
 s=get_source(a['result_url'])
 if s is None:
  out['classification']='HISTORICAL_OFFICIAL_RESULT_NOT_IN_AVAILABLE_ARCHIVE';return out
 r,rows=s
 dif=[]
 if a['horse_id'] not in rows:
  out['classification']='OFFICIAL_ID_NOT_IN_LINKED_RESULT';out['verified_result']=r;return out
 k=rows[a['horse_id']]
 for field in ('day','venue','distance','surface','going','starters'):
  vv={'day':'date','starters':'field_size'}.get(field,field)
  if r[field]!=q.get(vv):dif.append(dict(field=field,card=q.get(vv),official=r[field]))
 if k['name']!=a['name']:dif.append(dict(field='name',card=a['name'],official=k['name']))
 if k['finish']!=q.get('finish'):dif.append(dict(field='finish',card=q.get('finish'),official=k['finish']))
 if raw_tenths(a['raw_clock'])!=raw_tenths(k['time']):dif.append(dict(field='clock',card=a['raw_clock'],official=k['time']))
 out['verified_result']=dict(r,horse=k)
 out['differences']=dif
 out['verified_clock_tenths']=raw_tenths(k['time']) if not dif and k['finish'] is not None else None
 if dif:out['classification']='OFFICIAL_LINK_PRESENT_BUT_FIELD_MISMATCH'
 elif r['race_type']=='jump':out['classification']='OFFICIAL_JUMP_CONFIRMED_EXCLUDE_FLAT'
 elif k['status'] in ('中止','失格') and q.get('status')==k['status'] and not a['raw_clock']:out['classification']='OFFICIAL_NONFINISH_CONFIRMED_NO_CLOCK'
 elif k['finish'] and raw_tenths(a['raw_clock']) is not None and not q.get('time') and re.fullmatch(r'[0-5]?\d\.\d',a['raw_clock']):out['classification']='OFFICIAL_SUBMINUTE_CLOCK_CONFIRMED'
 elif k['finish'] and raw_tenths(a['raw_clock']) is not None:out['classification']='OFFICIAL_PRIOR_RESULT_CONFIRMED'
 else:out['classification']='OFFICIAL_LINK_UNSUPPORTED_STATUS'
 return out
def main():
 global ROOT,OUT,AT,CANDIDATE
 ROOT=Path(sys.argv[1]);OUT=Path(sys.argv[2]);AT=datetime.fromisoformat(sys.argv[3]);CANDIDATE=ROOT/'c27'
 assert AT.utcoffset() is not None
 # inspect_links consumes fixed input structure; ZIP manifests and roots preserved.
 for d in [ROOT/'c27',ROOT/'raw4',ROOT/'raw5',ROOT/'c24',ROOT/'c25']:
  m=load(d/'manifest.json')
  assert all(h(((d/n) if (d/n).exists() else d/'raw'/n).read_bytes())==v for n,v in m.items()),d
 es=list(entries(ROOT));assert len(es)==142
 reports=[examine(a) for a in es]
 stats=Counter(a['classification'] for a in reports);main=Counter(a['classification'] for a in reports if a['race_id'].endswith('-11'))
 result=dict(schema='PRISM_HISTORICAL_GAP_AUDIT_V1',classification='FACT_ONLY',as_of=AT.isoformat(),previous_C27_coverage_sha=h((CANDIDATE/'coverage.json').read_bytes()),covered_current_races=48,covered_current_heads=722,original_exact_count=1789,unmatched_count=142,counts=dict(stats),main_counts=dict(main),source_cache_size=len(sources),checked_official_result_count=sum(v is not None for v in sources.values()),condition_benchmark_recomputed=False,forecast=False,tickets=[],actual_purchase=False,rows=reports)
 OUT.mkdir(parents=True,exist_ok=True)
 (OUT/'gap_audit.json').write_text(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
 print(stats,main)
 for a in reports:
  if a['classification']=='OFFICIAL_LINK_PRESENT_BUT_FIELD_MISMATCH':print(a['name'],a['prior']['date'],a['differences'])
if __name__=='__main__':main()
