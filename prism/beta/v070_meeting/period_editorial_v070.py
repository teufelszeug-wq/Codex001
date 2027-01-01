"""Read-only, calendar-aware period report from pinned published feedback.
No forecasts, actual wagers, settlement rerun, or change to source bytes.
"""
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from calendar import monthrange
from zoneinfo import ZoneInfo
import argparse,json
from settle_virtual_v070 import sha,require,aggregate,hash_ok,stamp
from review_feedback_v070 import summarize
JST=ZoneInfo('Asia/Tokyo')
FINAL_STATES={'WIN','LOSE','REFUND','SPECIAL_PAYOUT'}

def days(a,b):
    return [a+timedelta(days=n) for n in range((b-a).days+1)]
def week_start(d):return d-timedelta(days=d.weekday())
def month_start(d):return d.replace(day=1)
def dateval(s):
    d=date.fromisoformat(s);require(d.isoformat()==s,'noncanonical date');return d
def read_pinned(root,rel,expected):
    p=Path(rel);require(not p.is_absolute() and '..' not in p.parts and '\\' not in str(p),'unsafe path')
    f=(root/p).resolve();require(f.is_relative_to(root.resolve()),'path escapes input root')
    b=f.read_bytes();require(hash_ok(expected) and sha(b)==expected,'pinned SHA mismatch')
    return json.loads(b)

def load_day(root,e,asof):
    d=dateval(e['date'])
    q=read_pinned(root,e['feedback'],e['feedback_sha256'])
    s=read_pinned(root,e['summary'],e['summary_sha256'])
    require(q['schema']=='PRISM_FEEDBACK_V070' and q['classification']=='READ_ONLY_REFERENCE_EVALUATION_NO_RETRAINING' and q['model_updated'] is False and q['new_tickets']==0,'not frozen feedback')
    require(s['schema']=='PRISM_EDITION_VIRTUAL_SETTLEMENT_v070' and s['actual_purchase'] is False and s['new_tickets']==0 and bool(s.get('publication_reference')),'not published virtual settlement')
    require(s['edition_date']==q['edition_date']==e['date'] and q['source_edition_summary_sha256']==e['summary_sha256'] and q['as_of']==s['as_of'],'source chain/date mismatch')
    t=stamp(s['as_of']);require(d<=t.astimezone(JST).date() and t<=asof,'feedback not observable as of report')
    rr=q['reference_rows'];tt=q['ordinary_ticket_rows'];bindings=s['source_bindings']
    ids={b['race_id'] for b in bindings}
    require(len(ids)==len(bindings)==s['normal_races'] and all(x[:8]==d.strftime('%Y%m%d') for x in ids),'edition race list mismatch')
    binding={b['race_id']:b for b in bindings}
    require(len({(x['race_id'],x['person']) for x in rr})==len(rr) and {x['race_id'] for x in rr}==ids and all(x['race_id'] in ids for x in tt),'duplicate/missing/wrong reference or race')
    require(all(x['forecast_sha256']==binding[x['race_id']]['sha256']['forecast'] for x in rr),'reference forecast binding mismatch')
    require(len({x['ticket_id'] for x in tt})==len(tt),'duplicate ordinary ticket')
    for x in tt:
        require(type(x['points']) is int and x['points']>0 and x['virtual_yen']==100*x['points'],'bad ordinary virtual unit')
        state=x['status'];v=x['returned_yen']
        if state in FINAL_STATES:
            y=x['yen_per_100']
            require(type(v) is int and v>=0 and type(y) is int and y>=0 and y*x['points']==v,'bad settled value')
            require((state!='REFUND' or y==100) and (state!='LOSE' or y==0) and (state!='WIN' or y>0),'bad settled status')
        else:require(state.startswith('PENDING') and v is None,'unknown state or pending payment')
    agg=aggregate(tt,sum(x['virtual_yen'] for x in tt))
    require(agg==s['normal']==q['normal'] and sum(x['points'] for x in tt)==s['normal_points'],'ordinary aggregate mismatch')
    require(q.get('triple_separate')==s.get('triple_separate'),'separate triple mismatch')
    tr=q.get('triple_separate')
    if tr:
        require(tr.get('no_purchase') is True and not tr.get('synthetic_test_only'),'not actual official virtual triple')
        require(tr['virtual_unit_yen']==100 and tr['virtual_investment_yen']==tr['points']*100,'bad triple unit')
    expected=e['expected_flat_races'];fact_only=e['fact_only_races']
    require(type(expected) is int and expected>0 and type(fact_only) is int and fact_only>=0 and expected>=len(ids),'bad declared official day coverage')
    complete=s['status']=='SETTLED' and agg['pending_ticket_count']==0 and len(ids)==expected
    require(not complete or sum(s['ordinary_status_counts'].values())==s['normal_races'],'incomplete settlement coverage')
    return dict(date=d,summary=s,refs=rr,tickets=tt,triple=tr,complete=complete,expected_flat_races=expected,fact_only_races=fact_only,feedback_sha256=e['feedback_sha256'],summary_sha256=e['summary_sha256'])

def hit_stats(tickets):
    evaluable=[t for t in tickets if t['status'] in ('WIN','LOSE')]
    winners=[t for t in evaluable if t['status']=='WIN']
    groups=defaultdict(list)
    for t in tickets:groups[t['race_id']].append(t)
    ready=[v for v in groups.values() if all(x['status'] in FINAL_STATES for x in v) and any(x['status'] in ('WIN','LOSE') for x in v)]
    hit_races=sum(any(x['status']=='WIN' for x in v) for v in ready)
    n=len(evaluable);nn=len(ready)
    return dict(ticket_hit_count=len(winners),ticket_evaluated_count=n,ticket_hit_pct=round(100*len(winners)/n,2) if n else None,
      race_hit_count=hit_races,race_evaluated_count=nn,race_hit_pct=round(100*hit_races/nn,2) if nn else None,
      refunded=sum(x['status']=='REFUND' for x in tickets),special=sum(x['status']=='SPECIAL_PAYOUT' for x in tickets),
      pending=sum(x['status'].startswith('PENDING') for x in tickets),large_confirmed_payout_count=sum(x['yen_per_100']>=10000 for x in winners),
      definition='Distinct submitted tickets; WIN/LOSE only. Race denominator requires all submitted tickets final and at least one WIN/LOSE. Refunds and special payouts excluded from hits. Large payout means official >=10000 yen per 100 yen, ordinary tickets only.')

def summarize_window(loaded,start,end,scope_start,asof):
    a=asof.astimezone(JST).date(); window=days(start,end)
    selected=[loaded[d] for d in window if d in loaded]
    covered=[x['date'] for x in selected]
    pre=[d for d in window if d<scope_start]
    absent=[d for d in window if scope_start<=d<=a and d not in loaded]
    future=[d for d in window if d>a]
    unsettled=[x['date'] for x in selected if not x['complete']]
    complete=(a>end and not (pre or absent or future or unsettled) and len(covered)==len(window))
    refs=[r for x in selected for r in x['refs']]
    tickets=[r for x in selected for r in x['tickets']]
    summary=summarize(refs,tickets);people=summary['people'];conditions=summary['conditions']
    names=set(people)
    for n in names:
        tt=[t for t in tickets if t['person']==n]
        people[n]['hits']=hit_stats(tt)
        people[n]['has_submissions']=bool(tt)
    current=aggregate(tickets,sum(x['virtual_yen'] for x in tickets))
    triple=[dict(date=x['date'].isoformat(),record=x['triple']) for x in selected if x['triple'] is not None]
    return dict(start=start.isoformat(),end=end.isoformat(),status='COMPLETE' if complete else 'PARTIAL',
      covered_dates=[d.isoformat() for d in covered],not_in_scope=[d.isoformat() for d in pre],missing_dates=[d.isoformat() for d in absent],
      future_dates=[d.isoformat() for d in future],unsettled_dates=[d.isoformat() for d in unsettled],published_races=sum(x['summary']['normal_races'] for x in selected),
      expected_flat_races=sum(x['expected_flat_races'] for x in selected),fact_only_races=sum(x['fact_only_races'] for x in selected),
      ordinary=current,ordinary_hits=hit_stats(tickets),people=people,conditions=conditions,triple_separate=triple,
      period_metric_note='ROI is for included published virtual tickets only; a partial calendar period is not a complete-week/month result.')

def streaks(weeks):
    names=sorted({n for w in weeks for n in w['people']})
    out={}
    for n in names:
        run=best=0;qualified=[]
        for w in weeks:
            if w['status']!='COMPLETE':
                run=0;continue
            h=w['people'].get(n,{}).get('hits',{})
            if h.get('race_hit_count',0)>0:
                run+=1;best=max(best,run);qualified.append(w['start'])
            else:run=0
        last_complete=next((w for w in reversed(weeks) if w['status']=='COMPLETE'),None)
        # A partial week is not a loss or hit; compute streak ending at the latest
        # complete week only, but never bridge missing/partial prior weeks.
        current=0
        if last_complete:
            j=weeks.index(last_complete)
            for w in reversed(weeks[:j+1]):
                if w['status']!='COMPLETE' or w['people'].get(n,{}).get('hits',{}).get('race_hit_count',0)==0:break
                current+=1
        out[n]=dict(complete_week_streak=current if last_complete else None,best_complete_week_streak=best if last_complete else None,
          qualified_complete_weeks=qualified,through_week=last_complete['start'] if last_complete else None,
          definition='At least one confirmed ordinary winning ticket in each consecutive complete Monday–Sunday week. No inference for partial or missing weeks.')
    return out

def report(spec,root):
    require(spec['schema']=='PRISM_PERIOD_REPORT_INPUT_v1','wrong spec')
    asof=stamp(spec['as_of']);first=dateval(spec['scope_start']);last=asof.astimezone(JST).date()
    require(first<=last and (last-first).days<=3660,'invalid reporting scope')
    rows=spec['editions'];require(len({e['date'] for e in rows})==len(rows),'duplicate edition date')
    loaded={}
    for e in rows:
        x=load_day(root,e,asof);d=x['date'];require(first<=d<=last,'edition out of scope');loaded[d]=x
    keys=[(r['race_id'],r['person']) for x in loaded.values() for r in x['refs']]
    tickets=[t['ticket_id'] for x in loaded.values() for t in x['tickets']]
    require(len(keys)==len(set(keys)) and len(tickets)==len(set(tickets)),'cross-day duplicate')
    w=week_start(first);weeks=[]
    while w<=last:
        weeks.append(summarize_window(loaded,w,w+timedelta(days=6),first,asof));w+=timedelta(days=7)
    m=month_start(first);months=[]
    while m<=last:
        e=m.replace(day=monthrange(m.year,m.month)[1]);months.append(summarize_window(loaded,m,e,first,asof));m=e+timedelta(days=1)
    return dict(schema='PRISM_PERIOD_EDITORIAL_v070',as_of=spec['as_of'],scope_start=spec['scope_start'],
      source_bindings=[{k:x[k] for k in ('feedback_sha256','summary_sha256','complete')}|dict(date=d.isoformat()) for d,x in sorted(loaded.items())],
      weeks=weeks,months=months,streaks=streaks(weeks),model_updated=False,new_tickets=0,actual_purchase=False,
      note='Read-only official virtual results and uncalibrated reference observations. No predictive certainty; refunds/pending/non-submissions are not losing predictions.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spec',type=Path,required=True);p.add_argument('--input-root',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();spec=json.loads(a.spec.read_bytes());require(stamp(spec['as_of'])<=datetime.now(JST),'report as-of is in future');v=report(spec,a.input_root)
    with a.out.open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
