"""Offline fixed-100-yen virtual settlement. No wager execution."""
from datetime import datetime
from collections import Counter

def settle(report,result):
    if result['race_id']!=report['race']['race_id']: raise ValueError('race_id不一致')
    if not result.get('source'): raise ValueError('結果出典必須')
    when=datetime.fromisoformat(result['observed_at']); post=datetime.fromisoformat(report['race']['post_time'])
    if when.utcoffset() is None or when<post: raise ValueError('結果の観測日時不正')
    if result.get('status')!='FINAL': raise ValueError('公式確定結果のみ精算')
    entrants={r['number'] for r in report['analysis']['rows']}
    winners=result['winners']; payouts=result['win_payout_100']; refunds=result.get('refund_numbers',[])
    if not winners or len(set(winners))!=len(winners) or not set(winners)<=entrants or not set(refunds)<=entrants or set(winners)&set(refunds): raise ValueError('勝馬・返還番号不正')
    if set(payouts)!={str(n) for n in winners} or any(type(x) is not int or x<100 for x in payouts.values()): raise ValueError('単勝払戻不正')
    tickets=report.get('tickets',[]); rows=[]; seen=set()
    for t in tickets:
        key=(t['agent'],t['number'])
        if t['number'] not in entrants or t['kind']!='WIN' or t['stake']!=100 or key in seen: raise ValueError('買い目不正')
        seen.add(key)
        returned=t['number'] in refunds
        pay=100 if returned else payouts.get(str(t['number']),0)
        rows.append({**t,'payout':pay,'profit':pay-100,'outcome':'REFUND' if returned else 'HIT' if pay else 'MISS'})
    stake=sum(r['stake'] for r in rows); payout=sum(r['payout'] for r in rows)
    return {'race_id':result['race_id'],'run_id':report['run_id'],'classification':'DEVELOPMENT_EVALUATION_ONLY',
            'result_source':result['source'],'rows':rows,'stake':stake,'payout':payout,'profit':payout-stake,
            'roi_percent':round(payout/stake*100,2) if stake else None,'counts':dict(Counter(r['outcome'] for r in rows)),
            'note':'ベータ開発記録の検算。正式な発走前予想・実馬券の精算ではない。'}
