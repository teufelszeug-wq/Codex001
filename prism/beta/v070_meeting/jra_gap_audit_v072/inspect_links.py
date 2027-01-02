from pathlib import Path
from lxml import html
from urllib.parse import urljoin,parse_qs,urlparse
import json,re,collections,hashlib
B=Path('/tmp/b28')
def txt(n,x):
 return ' '.join(' '.join(a.text_content().split()) if hasattr(a,'text_content') else a for a in n.xpath(x)).strip()
def h(x):return hashlib.sha256(x).hexdigest()
def oid(link):return 'JRA:'+re.search(r'dud(?:00|10)(\d{10})/',link)[1]
def load(p):return json.loads(p.read_bytes())
def entries(B=B):
 for f in sorted((B/'c27/reports').glob('*.json')):
  a=load(f);rid=a['race_id'];norm=B/('c24' if a['date']=='2027-01-04' else 'c25')/'normalized'/rid/'card.json';assert h(norm.read_bytes())==a['card_sha'];raw=B/('raw4' if a['date']=='2027-01-04' else 'raw5')/'raw'/((rid.split('-')[2]+rid.split('-')[3] if a['date']=='2027-01-04' else rid)+'.html');meta=load(raw.with_suffix('.capture.json'));b=raw.read_bytes();assert h(b)==meta['sha256']
  d=html.fromstring(b.decode('cp932')); table=d.xpath('//table[caption[contains(.,"出馬表")]]')[0]; horses={}
  for tr in table.xpath('./tbody/tr'):
   c=tr.xpath('./td');u=c[2].xpath('.//div[@class="name"]/a/@href')[0]
   horses[oid(u)]=c[4:]
  for horse in a['horses']:
   for i,row in enumerate(horse['past_runs']):
    if row['status'] not in ('NO_UNIQUE_OFFICIAL_PRIOR_MATCH','NO_PRIOR_CLOCK_OR_ID'):continue
    pp=row['card_observation'];matches=[]
    for c in horses[horse['official_horse_id']]:
     m=re.fullmatch(r'(\d{4})年(\d+)月(\d+)日',txt(c,'.//div[@class="date"]'))
     if not m:continue
     day=f'{int(m[1]):04}-{int(m[2]):02}-{int(m[3]):02}'
     if day==pp['date'] and txt(c,'.//div[@class="rc"]')==pp['venue'] and txt(c,'.//div[@class="race_line"]/div[@class="name"]')==pp['race']:
      matches.append(c)
    assert len(matches)==1,(rid,horse['name'],pp,len(matches))
    c=matches[0];u=c.xpath('.//div[@class="race_line"]/div[@class="name"]/a/@href');url=urljoin(meta['url'],u[0]) if len(u)==1 else None
    yield dict(race_id=rid,horse_id=horse['official_horse_id'],name=horse['name'],index=i,previous_status=row['status'],prior=pp,card_source=meta,raw_clock=txt(c,'.//p[@class="time"]'),raw_class=txt(c,'.//div[@class="r_class"]'),raw_card_cell=txt(c,'.'),result_url=url)
if __name__=='__main__':
 e=list(entries());assert len(e)==142
 (B/'entries.json').write_text(json.dumps(e,ensure_ascii=False,indent=2))
 for a in e:
  if a['race_id'].endswith('-11') and a['prior']['date'].startswith('2025'):print(a['name'],a['prior']['date'],a['result_url'])
 print('class',collections.Counter((x['prior']['date'][:4], bool(x['result_url'])) for x in e))
