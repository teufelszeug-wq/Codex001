"""Read-only feedback from a preserved edition settlement, not model retraining.
Check frozen forecast/ledger and recompute ticket checks against the result
adapter evidence; preserve pending and unknown instead of inventing scores.
"""
from pathlib import Path
from datetime import datetime
from collections import defaultdict,Counter
import json,argparse
from settle_virtual_v070 import settle,sha,digest,require,aggregate
from edition_settlement_v070 import NAMES

def read(p):return json.loads(Path(p).read_bytes())
def stats(rows):
    counts=Counter(r['state'] for r in rows)
    valid=[r for r in rows if r['state']=='EVALUATED_REFERENCE']
    n=len(valid);win=sum(r['actual_finish']==1 for r in valid);top3=sum(r['actual_finish'] is not None and r['actual_finish']<=3 for r in valid)
    return dict(reference_rows=len(rows),evaluated=n,win=win,top3=top3,win_pct=round(100*win/n,2) if n else None,
                top3_pct=round(100*top3/n,2) if n else None,states=dict(counts))

def feedback(root,expected_summary_sha):
    root=Path(root);p=root/'edition_summary.json';b=p.read_bytes()
    require(sha(b)==expected_summary_sha,'edition summary SHA mismatch');s=json.loads(b)
    require(s['schema']=='PRISM_EDITION_VIRTUAL_SETTLEMENT_v070' and s['actual_purchase'] is False,'wrong edition class')
    t=datetime.fromisoformat(s['as_of']);all_tickets=[];refs=[];seen=set()
    for idx,e in enumerate(s['source_bindings'],1):
        d=root/'bound_originals'/f'{idx:02d}'
        paths=[d/(k+'.json') for k in NAMES]
        require(all(sha(p.read_bytes())==e['sha256'][k] for p,k in zip(paths,NAMES)),'frozen bytes mismatch')
        c=read(d/'card.json');f=read(d/'forecast.json');r=read(root/'race_results'/f'{idx:02d}_virtual.json')
        rp=root/'race_results'/f'{idx:02d}_official_adapter.json'
        result=read(rp) if rp.exists() else None
        result=result if result and result['status'] in ('FINAL','CANCELED') else None
        fresh=settle(*paths,e['sha256']['ledger'],e['sha256']['receipt'],result,now=t)
        require(all(fresh[k]==r[k] for k in ('race_id','source_bindings','structured_result_hash','totals','tickets')),'settlement receipt mismatch')
        require(not seen&{x['ticket_id'] for x in fresh['tickets']},'duplicate edition ticket')
        seen.update(x['ticket_id'] for x in fresh['tickets'])
        for x in fresh['tickets']:all_tickets.append(dict(x,race_id=c['race_id']))
        candidates=[('本紙',f['run_id'],'EDITOR',f.get('editor_rankings',[]))]
        candidates += [(x['name'],x['run_id'],x.get('status'),x.get('ranking',[])) for x in f['readers'].values()]
        field={x['number']:x['name'] for x in c['horses']}
        facts={x['number']:x for x in result.get('rank_facts',[])} if result else {}
        for name,run_id,role,rank in candidates:
            state='PENDING_RESULT' if result is None else 'HOLD_REFERENCE'
            pick=None;actual=None
            full=len(rank)==len(field) and {x['number']:x.get('name') for x in rank}==field and all(x.get('score') is not None for x in rank)
            eligible=full and 'HOLD' not in f.get('classification','') and 'ENTERTAINMENT' not in str(role)
            if not eligible:state='NO_FULL_REFERENCE'
            else:
                pick=rank[0]['number']
                if result and result['status']=='CANCELED':state='VOID_RACE'
                elif result and pick in result.get('refund_numbers',[]):state='REFUND_PICK'
                elif result and result['status']=='FINAL':
                    fact=facts.get(pick)
                    if fact and fact['name']==field[pick] and fact['status'] in ('FINISHED','競走中止','失格'):
                        actual=fact.get('finish')
                        require((fact['status']=='FINISHED' and type(actual)==int and actual>0) or (fact['status']!='FINISHED' and actual is None),'bad official rank fact')
                        state='EVALUATED_REFERENCE'
                    else:state='HOLD_OFFICIAL_RANK'
            refs.append(dict(race_id=c['race_id'],person=name,run_id=run_id,role=role,venue=c.get('venue'),surface=c.get('surface'),distance=c.get('distance'),
              pick_number=pick,actual_finish=actual,state=state,forecast_sha256=e['sha256']['forecast'],result_hash=fresh['structured_result_hash'],
              note='Uncalibrated preoff reference only; not estimated actual win probability.'))
    require(aggregate(all_tickets,s['normal']['invested_yen'])==s['normal'],'edition aggregate mismatch')
    result=dict(schema='PRISM_FEEDBACK_V070',classification='READ_ONLY_REFERENCE_EVALUATION_NO_RETRAINING',edition_date=s['edition_date'],
      source_edition_summary_sha256=expected_summary_sha,as_of=s['as_of'],normal=s['normal'],reference_rows=refs,ordinary_ticket_rows=all_tickets,
      triple_separate=s.get('triple_separate'),model_updated=False,new_tickets=0)
    result.update(summarize(refs,all_tickets))
    return result

def summarize(refs,tickets):
    names=sorted({r['person'] for r in refs}|{r['person'] for r in tickets})
    people={};conditions={}
    for name in names:
        a=[x for x in refs if x['person']==name];b=[x for x in tickets if x['person']==name]
        conditions_by=defaultdict(list)
        for r in a:conditions_by[(str(r['venue']),str(r['surface']),str(r['distance']))].append(r)
        people[name]=dict(reference=stats(a),virtual_tickets=aggregate(b,sum(r['virtual_yen'] for r in b)),by_bet_type={
           typ:aggregate([r for r in b if r['bet_type']==typ],sum(r['virtual_yen'] for r in b if r['bet_type']==typ)) for typ in sorted({r['bet_type'] for r in b})})
        conditions[name]=[dict(venue=k[0],surface=k[1],distance=k[2],reference=stats(v)) for k,v in sorted(conditions_by.items())]
    return dict(people=people,conditions=conditions,coverage_note='Uncalibrated rankings only. Pending results/refunds and unavailable forecasts excluded from rank denominator. Full return/ROI null until all included virtual tickets settle. Triple separate.')

def period(inputs):
    """inputs: [(path,expected_sha)] from independently preserved feedback records."""
    refs=[];tickets=[];triples=[];days=set();sources=[];keys=set();ids=set()
    for p,expected in inputs:
        b=Path(p).read_bytes();require(sha(b)==expected,'feedback SHA mismatch');x=json.loads(b)
        require(x['schema']=='PRISM_FEEDBACK_V070' and x['model_updated'] is False,'wrong feedback record')
        require(x['edition_date'] not in days,'duplicate edition date (choose one authorized revision)')
        days.add(x['edition_date']);sources.append(expected)
        for r in x['reference_rows']:
            k=(r['race_id'],r['person']);require(k not in keys,'duplicate reference row');keys.add(k);refs.append(r)
        for r in x['ordinary_ticket_rows']:
            require(r['ticket_id'] not in ids,'duplicate ordinary ticket');ids.add(r['ticket_id']);tickets.append(r)
        if x.get('triple_separate') is not None:triples.append(x['triple_separate'])
    return dict(schema='PRISM_PERIOD_FEEDBACK_V070',days=sorted(days),source_feedback_sha256=sources,
      ordinary=aggregate(tickets,sum(x['virtual_yen'] for x in tickets)),triple_separate=triples,**summarize(refs,tickets),model_updated=False)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--edition',type=Path,required=True);p.add_argument('--expected-summary-sha256',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();v=feedback(a.edition,a.expected_summary_sha256)
    with a.output.open('x',encoding='utf-8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
    print('feedback',v['edition_date'],len(v['reference_rows']),v['normal']['pending_ticket_count'],'pending tickets')
