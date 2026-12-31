"""Immutable 100-yen virtual settlement of preoff v064 ledgers.

Only official structured-result adapter input is accepted for FINAL/CANCELED;
this module verifies structure and linkage, NOT official source bytes/authenticity.
It does not buy anything, fetch results, edit originals, or fabricate a payout.
Expected receipt/ledger SHA256 must come from a separately preserved issue record.
A proof receipt binds bytes but is not itself proof of publication.
"""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import argparse, hashlib, json, re

ARITY={'単勝':1,'複勝':1,'馬連':2,'馬単':2,'ワイド':2,'三連複':3,'三連単':3,'枠連':2}
ORDERED={'馬単','三連単'}
SHA=re.compile(r'^[0-9a-f]{64}$')
def require(v,msg):
    if not v:raise ValueError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def digest(o):return sha(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
def read(p):return json.loads(Path(p).read_bytes())
def integer(v,minval=0):return type(v)==int and v>=minval
def stamp(v):
    try:t=datetime.fromisoformat(v.replace('Z','+00:00'))
    except (TypeError,ValueError,AttributeError):raise ValueError('invalid timestamp')
    require(t.utcoffset() is not None,'naive timestamp');return t
def hash_ok(v):return isinstance(v,str) and bool(SHA.fullmatch(v))
def combo(kind,numbers,field,frames,*,strict=False):
    require(kind in ARITY and isinstance(numbers,list) and len(numbers)==ARITY[kind] and
            all(integer(x,1) for x in numbers),'wrong ticket arity/type')
    if kind=='枠連':
        counts=Counter(frames.values())
        require(all(counts[x]>=1 for x in numbers) and (numbers[0]!=numbers[1] or counts[numbers[0]]>=2),
                'frame not present or same-frame pair impossible')
    else:require(len(set(numbers))==len(numbers) and set(numbers)<=field,'invalid horse combination')
    key=tuple(numbers if kind in ORDERED else sorted(numbers))
    if strict:require(tuple(numbers)==key,'noncanonical unordered ledger combination')
    return kind,key

def load_originals(ledger_path,card_path,forecast_path,snapshot_path,receipt_path,expected_ledger_sha256,expected_receipt_sha256):
    paths=map(Path,(ledger_path,card_path,forecast_path,snapshot_path,receipt_path))
    blobs=[p.read_bytes() for p in paths]
    ld,c,f,s,r=map(json.loads,blobs); hashes=list(map(sha,blobs))
    require(hash_ok(expected_ledger_sha256) and hashes[0]==expected_ledger_sha256,'expected original ledger SHA mismatch')
    require(hash_ok(expected_receipt_sha256) and hashes[4]==expected_receipt_sha256,'expected issue receipt SHA mismatch')
    require(r.get('virtual_ledger_sha256')==hashes[0] and r.get('card_sha256')==hashes[1] and
            r.get('forecast_sha256')==hashes[2] and r.get('snapshot_sha256')==hashes[3] and r.get('source_immutable') is True,
            'receipt original hashes mismatch')
    require(s.get('card_sha256')==hashes[1] and s.get('forecast_sha256')==hashes[2],'snapshot byte mismatch')
    rid=c['race_id'];run=f['run_id']
    require(ld.get('schema')=='PRISM_VIRTUAL_LEDGER_v064' and ld.get('classification')=='PREOFF_VIRTUAL_ONLY' and
            ld.get('no_purchase') is True and type(ld.get('unit_yen'))==int and ld['unit_yen']==100,'not an original preoff virtual 100-yen ledger')
    require(c.get('stage')=='NUMBERED_CONFIRMED' and c.get('result_fields_excluded') and
            all(x.get('race_id')==rid for x in (ld,f,r)),'race identity or preoff card mismatch')
    require(ld['card_hash']==f['common_card_hash']==digest(c) and ld['forecast_hash']==digest(f) and
            ld['forecast_run_id']==s['execution']==r['run_id']==run,'content/run ID mismatch')
    post=stamp(c['post_time'])
    require(all(stamp(x)==post for x in (ld['post_time'],s['post'],r['post_time'])),'post time mismatch')
    created,saved,issued=map(stamp,(ld['created_at'],s['saved_at'],r['paper_generated_at']))
    # A historical final ledger may replace an *unissued* draft after the
    # forecast was frozen. The final snapshot explicitly binds the ledger
    # hash and its own preoff save time; do not weaken the ordinary gate.
    require(saved==stamp(r['forecast_saved_at']) and issued<post,'forecast/receipt not chronological preoff')
    if 'ledger_gate' in s:
        require(s.get('ledger_gate')=='FINAL_PREOFF_LEDGER_REPLACES_UNISSUED_DRAFT_ONLY' and
                s.get('ledger_sha256')==hashes[0] and hash_ok(s.get('unissued_draft_ledger_sha')) and
                s['unissued_draft_ledger_sha']!=hashes[0] and
                stamp(f['created_at'])<=saved<=created<=stamp(s['ledger_saved_at'])<=issued,
                'explicit final ledger freeze not chronological preoff')
    else:
        require(stamp(f['created_at'])<=created<=saved<=issued,
                'forecast/ledger/snapshot/receipt not chronological preoff')
        if 'ledger_saved_at' in s or 'ledger_sha256' in s:
            require(s.get('ledger_sha256')==hashes[0] and stamp(s['ledger_saved_at'])==saved,
                    'simultaneous ledger freeze mismatch')
    hs=c['horses'];field={h['number'] for h in hs}
    require(len(hs)==len(field)==c['expected_count']==f['field_size'] and all(integer(n,1) for n in field)
            and not(field&set(c.get('official_cancelled_numbers',[]))),'frozen field mismatch')
    frames={h['number']:h['frame'] for h in hs if type(h.get('frame'))==int and 1<=h['frame']<=8}
    readers={x['name']:(x['run_id'],x['status']) for x in f['readers'].values()}
    readers['本紙']=(run,'EDITOR')
    flat=[];submission_ids=set();ticket_ids=set();people=set()
    for q in ld['submissions']:
        name=q['person']; sr=q['source_run_id'];sid=q['submission_id']
        require(name in readers and readers[name]==(sr,q['source_status']) and name not in people,'source/person mismatch')
        require(sid==digest([rid,name,sr]) and sid not in submission_ids,'submission ID duplicate/mismatch')
        submission_ids.add(sid);people.add(name);pts=0
        for t in q['tickets']:
            bet=t['bet_type']
            if bet=='枠連':require(len(frames)==len(field),'complete frozen frame assignments required')
            key=combo(bet,t['combination'],field,frames,strict=True)
            tid=t['ticket_id'];n=t['point_count'];y=t['yen']
            require(tid==digest([rid,name,sr,bet,list(key[1])]) and tid not in ticket_ids,'ticket ID duplicate/mismatch')
            require(integer(n,1) and integer(y) and y==100*n,'ticket amount/unit mismatch')
            ticket_ids.add(tid);pts+=n;flat.append((q,t,key))
        require(integer(q['point_count']) and integer(q['virtual_yen']) and q['point_count']==pts and q['virtual_yen']==pts*100
                and q['status']==('VIRTUAL_SUBMITTED' if pts else 'HOLD_NO_BET'),'submission total/status mismatch')
    total=sum(t['point_count'] for _,t,_ in flat)
    require(integer(ld['points']) and integer(ld['virtual_yen']) and ld['points']==total and ld['virtual_yen']==total*100,'ledger total mismatch')
    if ld.get('upper_limit_yen') is not None:
        require(integer(ld['upper_limit_yen'],1) and ld['virtual_yen']<=ld['upper_limit_yen'],'ledger upper limit exceeded')
    return ld,c,field,frames,post,created,flat,{'ledger_sha256':hashes[0],'card_sha256':hashes[1],'forecast_sha256':hashes[2],
               'snapshot_sha256':hashes[3],'receipt_sha256':hashes[4],'receipt_paper_status':r.get('paper_status'),
               'receipt_proves_publication':False}

def parse_result(result,rid,field,frames,post,created,now):
    require(result.get('race_id')==rid and result.get('status') in ('PENDING','FINAL','CANCELED'),'result identity/status mismatch')
    status=result['status']
    observed=stamp(result['observed_at'])
    require(created<=observed<=now,'result observed before ledger or in future')
    if status=='PENDING':
        require(not any(result.get(k) for k in ('payouts','refund_numbers','refund_combinations','special_payouts','complete_bet_types')),
                'pending cannot contain validated final payments')
        return status,{},set(),set(),{},set(),False
    require(hash_ok(result.get('source_sha256')) and isinstance(result.get('source_url'),str) and result['source_url'].startswith('https://'),
            'official adapter source hash/URL required')
    if status=='CANCELED':
        require(not any(result.get(k) for k in ('payouts','special_payouts')),'canceled race cannot have payouts')
        return status,{},set(),set(),{},set(),False
    require(observed>=post,'final result before scheduled post')
    for k in ('payouts','complete_bet_types','refund_numbers','refund_combinations','special_payouts'):
        require(isinstance(result.get(k),list),'final structured result missing list '+k)
    kinds=result['complete_bet_types'];require(len(set(kinds))==len(kinds) and set(kinds)<=ARITY.keys(),'invalid complete bet-types')
    complete=set(kinds);nums=result['refund_numbers']
    require(all(integer(n,1) for n in nums) and len(set(nums))==len(nums) and set(nums)<=field,'invalid refunded horse numbers')
    rn=set(nums);rc=set();wins={};special={}
    for r in result['refund_combinations']:
        k=combo(r['bet_type'],r['combination'],field,frames)
        require(k not in rc,'duplicate refund combination');rc.add(k)
    for p in result['payouts']:
        k=combo(p['bet_type'],p['combination'],field,frames)
        require(k not in wins and integer(p['yen_per_100'],1),'duplicate/invalid payout')
        require(k not in rc and (k[0]=='枠連' or not(rn&set(k[1]))),'win/refund overlap')
        wins[k]=p['yen_per_100']
    for p in result['special_payouts']:
        k=p['bet_type'];v=p['yen_per_100']
        require(k in ARITY and k not in special and type(v)==int and v in (70,80)
                and not any(x[0]==k for x in wins),'duplicate/invalid special payout or conflict')
        special[k]=v
    frame_complete=result.get('frame_refund_complete',False)
    require(type(frame_complete)==bool,'invalid frame refund completeness')
    return status,wins,rn,rc,special,complete,frame_complete

def aggregate(rows,invested):
    paid=[x for x in rows if x['returned_yen'] is not None]; returned=sum(x['returned_yen'] for x in paid)
    settled=sum(x['virtual_yen'] for x in paid);final=settled==invested
    return {'invested_yen':invested,'settled_invested_yen':settled,'pending_yen':invested-settled,
      'returned_yen':returned if final else None,'confirmed_returned_yen':returned,
      'net_yen':returned-invested if final else None,'roi_percent':round(100*returned/invested,6) if final and invested else None,
      'winning_ticket_count':sum(x['status']=='WIN' for x in paid),'refunded_ticket_count':sum(x['status']=='REFUND' for x in paid),
      'special_ticket_count':sum(x['status']=='SPECIAL_PAYOUT' for x in paid),'pending_ticket_count':len(rows)-len(paid)}
def settle(ledger_path,card_path,forecast_path,snapshot_path,receipt_path,expected_ledger_sha256,expected_receipt_sha256,result,*,now=None):
    now=now or datetime.now(timezone.utc);require(now.utcoffset() is not None,'naive as-of')
    ld,c,field,frames,post,created,flat,bindings=load_originals(ledger_path,card_path,forecast_path,snapshot_path,receipt_path,
                                                             expected_ledger_sha256,expected_receipt_sha256)
    if result is None:result={'race_id':ld['race_id'],'status':'PENDING','observed_at':now.isoformat()}
    status,wins,rn,rc,special,complete,frame_complete=parse_result(result,ld['race_id'],field,frames,post,created,now)
    rows=[]
    kinds_with_payout={x[0] for x in wins}
    for q,t,key in flat:
        kind,nums=key;points=t['point_count'];v=None;state='PENDING_RESULT'
        if status=='CANCELED' or (status=='FINAL' and (key in rc or kind!='枠連' and rn&set(nums))):
            state='REFUND';v=100
        elif status=='FINAL':
            if kind=='枠連' and rn and not frame_complete:state='PENDING_FRAME_REFUND'
            elif kind not in complete:state='PENDING_INCOMPLETE_BET_TYPE'
            elif key in wins:state='WIN';v=wins[key]
            elif kind in special:state='SPECIAL_PAYOUT';v=special[kind]
            elif kind in kinds_with_payout:state='LOSE';v=0
            else:state='PENDING_MISSING_PAYOUT_TABLE'
        rows.append({'ticket_id':t['ticket_id'],'submission_id':q['submission_id'],'person':q['person'],
                     'bet_type':kind,'combination':list(nums),'points':points,'virtual_yen':t['yen'],'status':state,
                     'yen_per_100':v,'returned_yen':v*points if v is not None else None})
    people={q['person']:aggregate([row for row in rows if row['person']==q['person']],q['virtual_yen']) for q in ld['submissions']}
    totals=aggregate(rows,ld['virtual_yen'])
    state='PENDING' if status=='PENDING' else 'PARTIAL_HOLD' if totals['pending_yen'] else 'SETTLED_VIRTUAL_ONLY'
    return {'schema':'prism.virtual_settlement/v070','race_id':ld['race_id'],'classification':'VIRTUAL_100_YEN_NO_PURCHASE',
      'status':state,'official_result_status':status,'as_of':now.isoformat(),'source_bindings':bindings,'structured_result_hash':digest(result),
      'source_url':result.get('source_url'),'source_sha256':result.get('source_sha256'),
      'source_note':'Official original bytes/authenticity and complete types must be verified by the result adapter. PENDING with no source is a local hold, not an official result.',
      'totals':totals,'people':people,'tickets':rows,'new_tickets':0,'actual_purchase':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('ledger','card','forecast','snapshot','receipt','result','output'):p.add_argument('--'+k,type=Path,required=k!='result')
    p.add_argument('--expected-ledger-sha256',required=True);p.add_argument('--expected-receipt-sha256',required=True)
    a=p.parse_args();paths=(a.ledger,a.card,a.forecast,a.snapshot,a.receipt)
    before=[sha(x.read_bytes()) for x in paths]
    result=settle(*paths,a.expected_ledger_sha256,a.expected_receipt_sha256,read(a.result) if a.result else None)
    require(before==[sha(x.read_bytes()) for x in paths],'original modified')
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(result['status'],result['totals'])
