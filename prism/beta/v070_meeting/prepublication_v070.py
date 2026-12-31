"""Separate v070 wrapper around the real v069 preoff entry.

No automatic publication. New root only; frozen forecast and ledger semantics
unchanged. The host dispatches specialist jobs and independently obtains an
editor review; the optional meeting layer must never stop an otherwise ready
paper. Nothing here verifies the truth of arbitrary natural-language prose or
cryptographically attests agent execution.
"""
import argparse, hashlib, json, os, fcntl
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from material_pack import prepare as prepare_pack
from meeting_queue import Queue
from actual_exchange_gate import canonical_bytes, digest, timestamp, validate_exchange

def sha(b): return hashlib.sha256(b).hexdigest()
def file_sha(p): return sha(Path(p).read_bytes())
def read(p): return json.loads(Path(p).read_bytes())
def ensure(x,msg):
    if not x: raise ValueError(msg)
def now(): return datetime.now(timezone.utc)
def stable(p,data):
    p=Path(p);raw=canonical_bytes(data)+b'\n'
    if p.exists():ensure(p.read_bytes()==raw,"immutable output mismatch: "+str(p))
    else:
        with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def new_output(p,data):
    if p:
        with Path(p).open('xb') as f:f.write(canonical_bytes(data)+b'\n')
def sha_manifest(root, expected):
    for key,value in expected.items():
        p=(root/key).resolve()
        ensure(root.resolve() in p.parents and p.is_file() and file_sha(p)==value,"artifact missing or changed: "+key)
@contextmanager
def lock(root):
    with (root/'.prepare.lock').open('a+b') as f:
        fcntl.flock(f.fileno(),fcntl.LOCK_EX);yield

def owned(root,spec):
    root=Path(root).resolve()
    if not root.exists():root.mkdir(parents=True)
    check=root/'prepare_spec.json'
    if not check.exists():ensure(not list(root.iterdir()),"new isolated root required; existing unrelated files")
    stable(check,spec)
    return root

def verify_base(root):
    spec=read(root/'prepare_spec.json');base=read(root/'base_receipt.json')
    ensure(base['spec_sha256']==file_sha(root/'prepare_spec.json'),"spec mismatch")
    event=root/'events'/base['event_id'];ensure(event.is_dir(),"event missing")
    if base['status']=='FACT_ONLY_UNSUPPORTED_MODEL':
        ensure(file_sha(event/'fact_only.json')==base['fact_only_sha256'],"fact-only receipt changed")
        return base,event
    sha_manifest(event/'frozen',base['frozen_files'])
    ensure(file_sha(event/'editorial_handoff.json')==base['editorial_handoff_sha256'],"v069 handoff changed")
    hand=read(event/'editorial_handoff.json')
    ensure(hand['frozen_files']==base['frozen_files'] and hand['publication']=='NOT_ISSUED',"v069 frozen handoff mismatch")
    if base['paper_proof']:
        p=event/'paper_proof'/'proof_manifest.json'
        ensure(file_sha(p)==base['proof_manifest_sha256'],"proof receipt changed")
        sha_manifest(p.parent,read(p)['files'])
    return base,event

def prepare(card,root,config,roster,actors,mode='DEVELOPMENT',stage='PRE_DAY',restriction='AUTO'):
    card,root,config,roster=map(lambda p:Path(p).resolve(),(card,root,config,roster))
    for p in (card,config,roster):
        ensure(root not in p.parents and p.parent not in root.parents and p!=root,"input/output must be disjoint")
    ensure(actors and len(set(actors))==len(actors),"unique actors required")
    spec={'schema':'prism.prepublication_v070/v1','card_sha256':file_sha(card),'config_sha256':file_sha(config),
          'roster_sha256':file_sha(roster),'actors':actors,'mode':mode,'stage':stage,'restriction':restriction}
    root=owned(root,spec)
    with lock(root):
        if (root/'base_receipt.json').exists():base,event=verify_base(root)
        else:
            # Same function and renderer used by v069_daily/preoff_rev5_resume.py.
            import preoff_pipeline
            from render_visible_lossless_v069r5 import render
            preoff_pipeline.render=render
            result=preoff_pipeline.run_event(card,root/'events',config,mode,stage,restriction,True)
            event=Path(result['event_dir']);base={'schema':'prism.prepublication_base/v1','event_id':event.name,
                 'status':result['status'],'spec_sha256':file_sha(root/'prepare_spec.json')}
            if result['status']=='FACT_ONLY_UNSUPPORTED_MODEL':
                base.update(fact_only_sha256=file_sha(event/'fact_only.json'))
            else:
                h=result['handoff']
                base.update(frozen_files=h['frozen_files'],editorial_handoff_sha256=file_sha(event/'editorial_handoff.json'),
                            paper_proof=result['paper_proof'],paper_proof_error=result['paper_proof_error'],
                            classification=h['classification'],virtual_points=h['virtual_points'],virtual_yen=h['virtual_yen'])
                if result['paper_proof']:base['proof_manifest_sha256']=file_sha(event/'paper_proof'/'proof_manifest.json')
            stable(root/'base_receipt.json',base);verify_base(root)
        optional={'status':'FACT_ONLY_NO_MEETING','paper_blocked':False}
        if base['status']!='FACT_ONLY_UNSUPPORTED_MODEL':
            try:
                meeting=root/'meeting';meeting.mkdir(exist_ok=True)
                pack=prepare_pack(event,roster,participants=actors)
                pp=meeting/'pack.json';stable(pp,pack)
                db=meeting/'queue.sqlite'
                if db.exists():
                    q=Queue(db,readonly=True)
                    try:
                        c,p,a=q.meta()
                        ensure(file_sha(pp)==sha(canonical_bytes(p)+b'\n') and sha(c)==spec['card_sha256'] and a==actors,"queue inputs changed")
                        optional=q.handoff()
                    finally:q.close()
                else:
                    q=Queue.init(db,(event/'frozen/card.json').read_bytes(),pp.read_bytes(),actors)
                    try:optional=q.handoff()
                    finally:q.close()
                optional.update(pack_sha256=file_sha(pp),queue=str(db))
            except Exception as exc:
                optional={'status':'FAILED_OPTIONAL_NOT_BLOCKING','reason':f'{type(exc).__name__}: {exc}',
                          'paper_blocked':False,'selected_facts':[]}
        verify_base(root)
        return {'base':base,'event_dir':str(event),'optional_meeting':optional,'automatic_publication':False,
                'meeting_blocks_paper':False,'forecast_or_ledger_changed':False}

def review_selection(review_path,observation_path,base,event,q):
    raw=Path(review_path).read_bytes();review=json.loads(raw);obs=read(observation_path)
    ensure(review.get('schema')=='prism.editor_semantic_review/v2' and review.get('editor')=='篠宮律',"independent editor review required")
    ensure(review.get('status')=='REVIEWED_INTERNAL_ONLY' and review.get('publication_authorized') is False and review.get('predictions_or_tickets_added') is False,"review scope invalid")
    ensure(review.get('card_sha256')==base['frozen_files']['card.json'] and review.get('snapshot_sha256')==base['frozen_files']['snapshot.json'],"review frozen card/snapshot mismatch")
    ensure(isinstance(review.get('note'),str) and review['note'].strip(),"editor review reason required")
    ensure(obs.get('schema')=='prism.editor_observation/v1' and obs.get('actor')=='篠宮律' and obs.get('origin') in ('CHATGPT_AGENT','WORK_AGENT') and obs.get('review_sha256')==sha(raw) and isinstance(obs.get('session_id'),str) and obs['session_id'].strip(),"observer receipt mismatch")
    m,r,c=q.exchange();validate_exchange(m,r,c)
    selected=review.get('selected_turn_ids');reviewed=review.get('reviewed_answer_sha256')
    ensure(isinstance(selected,list) and len(set(selected))==len(selected) and isinstance(reviewed,dict),"editor selection malformed")
    receipts={x['id']:x for x in r['receipts']}
    turns={t['id']:receipts[t['receipt_id']] for t in m['turns']}
    ensure(set(selected).issubset(reviewed) and set(reviewed).issubset(turns),"reviewed/selected turn absent")
    ensure(all(reviewed[k]==turns[k]['answer_sha256'] for k in reviewed),"reviewed answer hash mismatch")
    ensure(obs.get('session_id') not in {x['session_id'] for x in turns.values()} and all(x['actor']!='篠宮律' for x in turns.values()),"editor must be distinct from participating speakers")
    when=timestamp(obs['observed_at'])
    ensure(max(timestamp(t['observed_at']) for t in turns.values())<=when<=now() and when<timestamp(read(event/'frozen/card.json')['post_time']),"editor observation outside preoff window")
    return selected,{'review_sha256':sha(raw),'observer_receipt_sha256':file_sha(observation_path),
                     'selected_turn_ids':selected,'status':'INDEPENDENT_REVIEW_RECEIPT_BOUND_NOT_AUTOPUBLICATION'}

def handoff(root,review=None,editor_observation=None,output=None):
    root=Path(root).resolve()
    base,event=verify_base(root)
    if base['status']=='FACT_ONLY_UNSUPPORTED_MODEL':optional={'status':'FACT_ONLY_NO_MEETING','selected_facts':[]}
    else:
        optional={'status':'NOT_RUN_OR_PREPARATION_FAILED_OPTIONAL','selected_facts':[]}
        pp=root/'meeting/pack.json';db=root/'meeting/queue.sqlite'
        try:
            if pp.is_file() and db.is_file():
                q=Queue(db,readonly=True)
                try:
                    c,p,a=q.meta();spec=read(root/'prepare_spec.json')
                    ensure(sha(c)==base['frozen_files']['card.json'] and p.get('frozen_snapshot_sha256')==base['frozen_files']['snapshot.json'] and file_sha(pp)==sha(canonical_bytes(p)+b'\n') and a==spec['actors'],"queue frozen binding mismatch")
                    if review or editor_observation:
                        ensure(review and editor_observation,"both review and observation receipt required")
                        selected,checked=review_selection(review,editor_observation,base,event,q)
                        optional=q.handoff(selected);optional['editor_review']=checked
                    else:
                        optional=q.handoff();optional['editor_review']={'status':'NOT_REVIEWED_NO_SELECTED_FACTS'}
                finally:q.close()
        except Exception as exc:
            optional={'status':'FAILED_OPTIONAL_NOT_BLOCKING','reason':f'{type(exc).__name__}: {exc}','selected_facts':[]}
    result={'schema':'prism.prepublication_handoff/v1','base':base,'event_dir':str(event),
            'optional_meeting':optional,'meeting_blocks_paper':False,'automatic_publication':False,
            'forecast_or_ledger_changed':False,'publication':'NOT_ISSUED_BY_WRAPPER',
            'note':'Only selected facts with independent editor receipt binding; host retains editorial/publication authority.'}
    verify_base(root);new_output(output,result);return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);subs=p.add_subparsers(dest='command',required=True)
    q=subs.add_parser('prepare');q.add_argument('--card',required=True);q.add_argument('--out',required=True);q.add_argument('--config',required=True);q.add_argument('--roster',required=True);q.add_argument('--actor',required=True,action='append');q.add_argument('--mode',choices=['LIVE','DEVELOPMENT'],default='DEVELOPMENT');q.add_argument('--stage',default='PRE_DAY');q.add_argument('--restriction',default='AUTO')
    q=subs.add_parser('handoff');q.add_argument('--out',required=True);q.add_argument('--review');q.add_argument('--editor-observation');q.add_argument('--output')
    a=p.parse_args(argv)
    try:
        r=prepare(a.card,a.out,a.config,a.roster,a.actor,a.mode,a.stage,a.restriction) if a.command=='prepare' else handoff(a.out,a.review,a.editor_observation,a.output)
        print(json.dumps(r,ensure_ascii=False));return 0
    except Exception as e:
        print(json.dumps({'status':'FAILED_SOURCE_INTEGRITY_OR_OUTPUT','reason':f'{type(e).__name__}: {e}'},ensure_ascii=False));return 1
if __name__=='__main__':raise SystemExit(main())
