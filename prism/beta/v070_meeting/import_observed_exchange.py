"""Import an editor-observed interchange; never claim a pre-existing queue run.
The caller must personally have observed the submitted messages. IDs generated
here are archival receipt IDs, not a remote executor's cryptographic identity.
"""
import argparse,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from actual_exchange_gate import validate_exchange,digest,canonical_bytes

def import_exchange(pack,raw,card_bytes,captured_at,selected):
    index={x['pointer']:x for x in pack['evidence']}
    sha=hashlib.sha256(card_bytes).hexdigest()
    meeting={'schema':'prism.actual_exchange.v1','card_sha256':sha,'cutoff':pack['cutoff'],'roster':pack['participants'],'evidence':[],'turns':[],'editorial_selection':selected,'capture_method':'EDITOR_OBSERVED_AGENT_MESSAGES_NOT_QUEUE_DISPATCH'}
    receipts={'receipts':[],'provenance_note':'Root observed actual agent responses. Archival intake IDs, not provider execution IDs. Capture timestamp applies to receipt retention, not precise agent execution clock.'}
    used={}
    for i,m in enumerate(raw['turns'],start=1):
        claims=[]
        for p,v in m['facts'].items():
            e=index[p]
            if e['payload']!=v:raise ValueError('claimed evidence mismatches card '+p)
            used[e['id']]=e
            value=e['payload']; quote=value if isinstance(value,str) else canonical_bytes(value).decode()
            claims.append({'evidence_id':e['id'],'quote':quote})
        t={'id':f'T{i}','actor':m['actor'],'run_id':'observed-'+digest(m),'session_id':m['session_id'],'receipt_id':'receipt-'+digest(m),'kind':m['kind'],'reply_to':m['reply_to'],'claims':claims,'text':m['text'],'disposition':m['disposition'],'caveat':m['caveat']}
        r={'id':t['receipt_id'],'actor':t['actor'],'run_id':t['run_id'],'session_id':t['session_id'],'origin':'CHATGPT_AGENT','observed_at':captured_at,'card_sha256':sha,'turn_sha256':digest(t)}
        meeting['turns'].append(t);receipts['receipts'].append(r)
    meeting['evidence']=list(used.values())
    return meeting,receipts,validate_exchange(meeting,receipts,card_bytes)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--pack',type=Path,required=True);ap.add_argument('--messages',type=Path,required=True);ap.add_argument('--card',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--select',action='append',default=[]);args=ap.parse_args()
    pack=json.loads(args.pack.read_bytes());raw=json.loads(args.messages.read_bytes())
    trio=import_exchange(pack,raw,args.card.read_bytes(),datetime.now(timezone.utc).isoformat(),args.select)
    for name,record in zip(('observed_meeting.json','observed_receipts.json','observed_validation.json'),trio):
        with (args.out/name).open('x') as f:json.dump(record,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in trio[2].items() if k!='selected_facts'},ensure_ascii=False))
