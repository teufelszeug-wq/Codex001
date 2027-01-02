"""Offline batch adapter for a whole JRA meeting. Every expected race is
accounted for; duplicate captures require explicit selection, not best-effort
mixing. Originals are read-only. Output path isolated by raw content SHA."""
import argparse,json
from pathlib import Path
from numbered_card_v074 import load,sha,raw,dt,req,parse,run,plan_check
def batch(rawdir,planp,oldroot,oldrawdir,supproot,out,asof,mode='LIVE_FACT'):
 rawdir,planp,oldroot,oldrawdir,supproot,out=map(Path,(rawdir,planp,oldroot,oldrawdir,supproot,out))
 plan=load(planp);entries,_=plan_check(plan,asof)
 req(out.resolve()!=rawdir.resolve() and rawdir.resolve() not in out.resolve().parents,'separate output root required')
 found={};errors=[]
 for p in sorted(rawdir.glob('*.html')):
  try:
   mp=p.with_suffix('.capture.json');cap,_=parse(p,load(mp),plan,asof,mode)
   found.setdefault(cap['race_id'],[]).append((p,mp))
  except Exception as e:errors.append(dict(file=p.name,error=type(e).__name__+': '+str(e)))
 results=[]
 for rid in entries:
  ff=found.get(rid,[])
  if not ff:results.append(dict(race_id=rid,status='MISSING_OR_REJECTED'));continue
  if len(ff)!=1:results.append(dict(race_id=rid,status='CONFLICT_SELECT_EXPLICITLY',sources=[p.name for p,m in ff]));continue
  p,mp=ff[0];oc=oldroot/'normalized'/rid/'card.json'
  oldnames=[oldrawdir/(rid+'.html'),oldrawdir/(rid.split('-')[2]+rid.split('-')[3]+'.html')]
  try:
   a=[n for n in oldnames if n.exists()];req(len(a)==1,'old official raw missing or ambiguous')
   target=out/rid/sha(p)
   z=run(p,mp,planp,oc,target,asof,mode,old_html=a[0],old_meta=a[0].with_suffix('.capture.json'),supplement=supproot/(rid+'.json'))
   results.append(dict(race_id=rid,status=z['classification'],raw_sha=sha(p),active_count=z['active_count'],cancelled_count=z['cancelled_count'],receipt_sha=sha(target/'receipt.json'),historical_reference_counts=z['historical_reference_counts']))
  except Exception as e:results.append(dict(race_id=rid,status='HOLD_SOURCE_OR_IDENTITY',error=type(e).__name__+': '+str(e)))
 return dict(classification='NUMBERED_BATCH_FACT_ONLY',plan_sha=sha(planp),expected=len(entries),results=results,errors=errors,forecasts=0,tickets=0,publication_authorized=False)
def main():
 p=argparse.ArgumentParser()
 for k in ('rawdir','plan','oldroot','oldrawdir','supproot','out','receipt'):p.add_argument(k)
 p.add_argument('--as-of',required=True);q=p.parse_args();z=batch(q.rawdir,q.plan,q.oldroot,q.oldrawdir,q.supproot,q.out,dt(q.as_of));f=Path(q.receipt);b=raw(z)
 if f.exists():req(f.read_bytes()==b,'batch receipt immutable: save a new version')
 else:
  with f.open('xb') as a:a.write(b)
 print(json.dumps({'expected':z['expected'],'statuses':{k:sum(x['status']==k for x in z['results']) for k in set(x['status'] for x in z['results'])},'errors':len(z['errors'])},ensure_ascii=False))
if __name__=='__main__':main()
