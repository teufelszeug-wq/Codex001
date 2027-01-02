"""All 48 saved actual *unnumbered* inputs reject numbered entry. Synthetic
numbered copies test only parser, with no outputs usable as live data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from test_numbered_card_v074 import baseline,fixture,ROOT,NOW
from numbered_card_v074 import parse,load,sha,dt,normalize,raw,delta,req
from prior_binding_v074 import binding
import hashlib,sys,json
def check():
 counts=Counter();details=[]
 for day in ('04','05'):
  for v in ('KYOTO','NAKAYAMA'):
   for no in range(1,13):
    rid=f'202701{day}-JRA-{v}-{no:02}'
    p,mp,pp,oldp,rep=baseline(rid);m,plan,old=map(load,(mp,pp,oldp))
    # Actual saved raw: reject since observed before confirmed numbered release
    try:parse(p,m,plan,dt('2027-01-02T18:35:00+09:00'))
    except ValueError:counts['actual_unnumbered_rejected']+=1
    else:raise AssertionError('unnumbered accepted')
    plan['classification']='SYNTHETIC_TEST';plan['numbered_release_not_before']='2027-01-03T10:00:00+09:00'
    with TemporaryDirectory() as tmp:
     sp=Path(tmp)/'explicitly_synthetic.html';sp.write_bytes(fixture(p,changes=False))
     sm=dict(m,classification='SYNTHETIC_TEST',sha256=sha(sp),observed_at='2027-01-03T10:31:00+09:00')
     cap,side=parse(sp,sm,plan,NOW,'SYNTHETIC_TEST')
     card,_=normalize(cap,plan,NOW,hashlib.sha256(raw(cap)).hexdigest(),mode='SYNTHETIC_TEST')
     q=delta(old,card);assert q['status']=='EXACT_ID_COMPARISON' and not q['changes'],(rid,q)
     b=binding(p,mp,oldp,rep,side,card)
     assert len(b['references'])==b['counts'].get('EXACT_PRIOR_REFERENCE_ONLY',0),rid
     counts.update(synthetic_races=1,synthetic_heads=len(card['horses']),exact_card_reference_bindings=len(b['references']),synthetic_jump=int(card['race_type']=='jump'))
     details.append(dict(race_id=rid,source_sha=sha(p),baseline_sha=sha(oldp),head_count=len(card['horses']),reference_count=len(b['references']),classification='SYNTHETIC_PARSER_TEST_NOT_DRAW'))
 assert counts==dict(actual_unnumbered_rejected=48,synthetic_races=48,synthetic_heads=722,exact_card_reference_bindings=142,synthetic_jump=2),counts
 return dict(classification='SYNTHETIC_PARSER_TEST_ONLY',counts=dict(counts),details=details,real_numbered_cards=0,forecast=0,tickets=0,publication=0)
if __name__=='__main__':Path(sys.argv[1]).write_bytes(raw(check()));print('48 original rejection and synthetic parser comparison passed')
