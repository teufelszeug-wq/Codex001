"""Prior-only JRA card evidence, independent of whether current draw is issued.

Visible short clocks are lexical facts, not estimates. The result-linked
classification can be upgraded only after verified ID/date/condition/rank/time
comparison. A turf-labelled jump is never a flat benchmark.
"""
from urllib.parse import urljoin,urlparse,parse_qs
from datetime import date
import re
from jra_clock_reference_v070 import tenths
from jra_result_adapter_v070 import VENUES
def req(ok,message):
 if not ok:raise ValueError(message)
def txt(n,x):
 return ' '.join(' '.join(a.text_content().split()) if hasattr(a,'text_content') else str(a) for a in n.xpath(x)).strip()
def clock(raw):
 """Do not silently turn no-clock/DNF into zero; retain raw representation."""
 if not isinstance(raw,str):return None
 if re.fullmatch(r'[0-5]?\d\.\d',raw):
  n=int(raw.replace('.',''));return n if 300<=n<600 else None
 return tenths(raw)
def canonical(n):
 req(type(n) is int and 300<=n<=10000,'invalid clock tenths')
 return f'{n//600}:{(n//10)%60:02}.{n%10}'
def official_result_key(url):
 if not url:return None
 u=urlparse(url)
 if u.scheme!='https' or u.hostname not in ('www.jra.go.jp','jra.go.jp') or u.path!='/JRADB/accessS.html':return None
 q=parse_qs(u.query).get('CNAME',[])
 if len(q)!=1:return None
 m=re.fullmatch(r'pw01sde(?:01|10)(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})/[0-9A-Fa-f]{2}',q[0])
 if not m:return None
 tr,yr,meet,md,no,day=m.groups()
 v=[n for n,(code,jp) in VENUES.items() if code==tr]
 if len(v)!=1 or yr!=day[:4] or not 1<=int(no)<=12:return None
 return f'{day}-JRA-{v[0]}-{no}'
def visible_prior(cell,source,target_day):
 """Accept a single already observed past-performance cell (not current result)."""
 d=txt(cell,'.//div[@class="date"]');m=re.fullmatch(r'(\d{4})年(\d+)月(\d+)日',d)
 req(m,'prior date absent')
 dt=date(*map(int,m.groups()));req(dt<date.fromisoformat(target_day),'target-or-future prior')
 venue=txt(cell,'.//div[@class="rc"]');race=txt(cell,'.//div[@class="race_line"]/div[@class="name"]')
 raw=txt(cell,'.//p[@class="time"]');cl=txt(cell,'.//div[@class="r_class"]')
 links=cell.xpath('.//div[@class="race_line"]/div[@class="name"]/a/@href')
 req(len(links)<=1,'ambiguous historical race link')
 url=urljoin(source,links[0]) if links else None
 rk=official_result_key(url)
 if rk:req(rk[:8]==dt.strftime('%Y%m%d'),'prior link date mismatch')
 n=clock(raw)
 return dict(date=dt.isoformat(),venue=venue,race=race,raw_clock=raw,normalized_clock=canonical(n) if n is not None else None,clock_tenths=n,clock_representation='SECONDS_ONLY' if n is not None and ':' not in raw else 'MINUTES_SECONDS' if n is not None else 'NO_VALID_CLOCK',raw_class=cl,raw_card_cell=txt(cell,'.'),result_url=url,official_result_key=rk)
def classify_verified(opened,prior,horse_id,proof):
 """proof: verified official linked source result, with independently verified runner ID."""
 if proof is None:return 'UNRESOLVED_NO_OFFICIAL_RESULT'
 req(proof.get('official_horse_id')==horse_id,'official horse ID mismatch')
 req(opened['official_result_key'] and opened['official_result_key']==proof['race_id']==official_result_key(proof['source_url']),'linked race mismatch')
 req(opened['date']==prior['date']==proof['day'] and opened['venue']==prior['venue']==proof['venue'],'prior date or venue mismatch')
 req(all(prior.get(k)==proof[k] for k in ('surface','distance','going')) and prior['field_size']==proof['starters'],'condition mismatch')
 h=proof['horse'];req(prior['finish']==h['finish'],'official rank mismatch')
 req(opened['clock_tenths']==clock(h['time']),'official clock mismatch')
 if prior.get('time') is not None:req(clock(prior['time'])==opened['clock_tenths'],'normalized card clock mismatch')
 if '障害' in proof['category']:
  req(proof['race_type']=='jump','official category inconsistent')
  return 'OFFICIAL_JUMP_EXCLUDED'
 req(proof['race_type']=='flat','unknown official type')
 if h['status'] in ('中止','失格'):
  req(prior.get('status')==h['status'] and opened['clock_tenths'] is None,'nonfinish mismatch')
  return 'OFFICIAL_NONFINISH_EXCLUDED'
 req(type(h['finish']) is int and opened['clock_tenths'] is not None,'missing clock or rank')
 if proof['day'][:4]!='2026':return 'OLDER_OFFICIAL_FACT_ONLY'
 return 'FLAT_2026_CLOCK_REFERENCE_ELIGIBLE'
