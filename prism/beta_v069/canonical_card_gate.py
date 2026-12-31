"""Reject noncanonical race IDs before freeze; select only explicitly normalized cards.
No rewriting snapshots. Correct in a new source version before running the model.
"""
from pathlib import Path
import json,hashlib,sys
from datetime import datetime
from prism_beta.core import validate

def check(card,schedule):
 validate(card);d=schedule['date'];v=card['venue'];assert v in schedule['venues'];t=card['race_id'].rsplit('-',1)[-1];assert t.isdecimal();n=int(t);r=next(x for x in schedule['venues'][v]['races'] if x['race_no']==n)
 expected=f'{d.replace("-","")}-NAR-{v}-{n:02d}'
 if card['race_id']!=expected:raise ValueError('noncanonical race_id: '+card['race_id']+' expected '+expected)
 assert datetime.fromisoformat(card['post_time'])==datetime.fromisoformat(f'{d}T{r["post_time"]}:00+09:00')
 assert len(card['horses'])+len(card.get('official_cancelled_numbers',[]))==r['registered']
 assert card['distance']==int(''.join(q for q in r['course'] if q.isdigit()))
 return expected
if __name__=='__main__':
 s=json.loads(Path(sys.argv[1]).read_text());p=Path(sys.argv[2]);ids=set()
 for q in sorted(p.glob('*/card.json')):
  c=json.loads(q.read_text());rid=check(c,s);assert rid not in ids;ids.add(rid);print(rid,hashlib.sha256(q.read_bytes()).hexdigest())
