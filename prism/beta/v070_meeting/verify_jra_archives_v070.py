"""Read archived official JRA result HTML, never treat it as a forecast."""
import argparse,json
from datetime import datetime
from pathlib import Path
from jra_result_adapter_v070 import adapt
from settle_virtual_v070 import sha
def run(root):
    now=datetime.fromisoformat('2027-01-02T00:00:00+09:00')
    paths=sorted(root.glob('20261012_jra_*_result.html'))
    assert len(paths)==24
    extra=['20260104_jra_nakayama03_result','20261017_jra_kyoto12_result','20261017_jra_tokyo05_result']
    paths += [root/(x+'.html') for x in extra]
    reports={}
    for p in paths:
        d,_,v,_=p.stem.split('_');rid=f'{d}-JRA-{v[:-2].upper()}-{v[-2:]}'
        c=p.with_suffix('.capture.txt');before=[sha(x.read_bytes()) for x in (p,c)]
        r=adapt(p,c,rid,as_of=now); assert r['classification']=='ARCHIVE_RESULT_PROOF_ONLY_NOT_LEDGER_BOUND'
        assert before==[sha(x.read_bytes()) for x in (p,c)]
        reports[rid]=r
    assert len(reports)==27
    all_types=[r for r in reports.values() if len(r.get('complete_bet_types',[]))==8]
    assert len(all_types)==25
    six=reports['20261012-JRA-TOKYO-08'];assert six['official_horse_rows']==6 and six['unresolved_bet_types']==['枠連']
    assert reports['20261017-JRA-TOKYO-05']['status']=='PENDING'
    def get(rid,kind,nums):
        return next(v['yen_per_100'] for v in reports[rid]['payouts'] if v['bet_type']==kind and v['combination']==nums)
    assert get('20261012-JRA-TOKYO-01','単勝',[15])==270
    assert get('20261012-JRA-TOKYO-01','三連単',[15,6,4])==1690
    ex=reports['20260104-JRA-NAKAYAMA-03'];assert ex['refund_numbers']==[5] and ex['frame_refund_complete'] is False
    assert get('20260104-JRA-NAKAYAMA-03','枠連',[7,7])==6160
    assert get('20261017-JRA-KYOTO-12','三連単',[5,7,10])==39590 and get('20261017-JRA-KYOTO-12','三連単',[5,10,7])==35460
    dnf=reports['20261012-JRA-TOKYO-04'];assert dnf['refund_numbers']==[] and any(x['number']==7 and x['status']=='中止' for x in dnf['rank_facts'])
    return dict(schema='PRISM_JRA_HISTORICAL_RESULT_PROOF_v1',classification='ARCHIVED_OFFICIAL_POST_OFF_RESULTS_NOT_PREOFF_OR_SETTLEMENT',actual_purchase=False,new_tickets=0,total=len(reports),all_eight_types=len(all_types),partial_type=1,held=1,explicit_payout_rows=sum(len(r.get('payouts',[])) for r in reports.values()),reports=reports)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    x=run(a.root)
    with a.out.open('x') as f:json.dump(x,f,ensure_ascii=False,sort_keys=True,indent=2)
    print({k:v for k,v in x.items() if k!='reports'})
