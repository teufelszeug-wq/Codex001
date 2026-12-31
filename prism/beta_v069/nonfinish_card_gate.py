"""Reject an actual race noncompletion stored as a non-start, before freezing.
Do not alter any legacy/original card; correction is a new explicit card version.
"""
from pathlib import Path
import json,sys,hashlib
from canonical_card_gate import check
DNF={'中止','失格','競走中止','競走失格','DNF','DQ'}
NONSTART={'取止','取消','除外','発走除外','出走取消','CANCELLED','SCRATCHED'}
def check_nonfinish(card):
 for h in card['horses']:
  for field in ('past_nonstarts','historical_non_start_events'):
   for r in h.get(field,[]):
    if str(r.get('status','')).upper() in DNF:
     raise ValueError(f"{h['name']} {r['date']} actual race {r.get('status')} in {field}")
  for r in h.get('past_runs',[]):
   status=str(r.get('status','')).upper()
   if status in NONSTART:raise ValueError(f"{h['name']} {r['date']} non-start in past_runs")
   if status in DNF and r.get('finish') is not None:raise ValueError(f"{h['name']} {r['date']} false ranked noncompletion")
 return True
def main():
 schedule=json.loads(Path(sys.argv[1]).read_text());ids=set()
 for q in sorted(Path(sys.argv[2]).glob('*/card.json')):
  c=json.loads(q.read_text());rid=check(c,schedule);check_nonfinish(c)
  assert rid not in ids;ids.add(rid);print(rid,hashlib.sha256(q.read_bytes()).hexdigest())
if __name__=='__main__':main()
