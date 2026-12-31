"""Read-only preparation of evidence-bound independent-agent briefing packs.
No generation of dialogue, predictions, wagers, or changes to frozen inputs.
"""
from __future__ import annotations
import argparse, hashlib, json
from datetime import date, datetime
from pathlib import Path

VERSION = '0.7.0-material-pack.1'
DEFAULT = ('篠宮律','りお','宮坂直矩','戸倉迅','桐生駿')
COMMON = ('number','frame','name','jockey','trainer','weight','weight_allowance_symbol')
ROLE_FIELDS = {
 '宮坂直矩': ('course','distance_record','course_record_basis','past_runs'),
 '戸倉迅': ('past_runs',), '桐生駿': ('official_current_pair_record','official_jockey_id','jockey_id_verified_source','jockey_profile_url','past_runs'),
 '堂前岳': ('career','past_runs'), '高梨慧': ('past_runs',),
 '早瀬展': ('past_runs',), '橘潮': ('past_runs','course','distance_record'),
 '佐伯恒一': ('past_runs','observations'), '白峰遥': ('pedigree','past_runs'),
 '牧野俊介': ('stable_comments','observations'), '鷹取美冬': ('training','observations'),
 '三崎レイ': ('video_observations','observations'), '藤代環': ('weather','observations'),
 '黒川統司': ('career','past_runs'), '児玉栞': ('past_runs',),
 '穴見爆': ('past_runs','career'), '御影透': ('past_runs',),
 '篠宮律': ('course','distance_record','past_runs'), 'りお': ('course','distance_record','past_runs'),
}
TARGET = {'result','results','winner','finish','finish_order','payout','refund','payoff','post_race','result_time'}
def sha(b): return hashlib.sha256(b).hexdigest()
def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def stamp(s):
    t=datetime.fromisoformat(s.replace('Z','+00:00'))
    if t.utcoffset() is None: raise ValueError('naive timestamp')
    return t
def read(p): return json.loads(p.read_bytes())
def escaped(k): return str(k).replace('~','~0').replace('/','~1')
def valid_sha(x): return isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x)
def prepare(event_dir, roster_path, cutoff=None, participants=None):
    event_dir=Path(event_dir); roster_path=Path(roster_path)
    frozen=event_dir/'frozen'; cb=(frozen/'card.json').read_bytes(); c=json.loads(cb)
    snap=read(frozen/'snapshot.json'); cardsha=sha(cb); post=stamp(c['post_time']); saved=stamp(snap['saved_at'])
    if cardsha!=snap['card_sha256'] or saved>=post or stamp(snap['post'])!=post: raise ValueError('frozen card metadata mismatch')
    if not c.get('result_fields_excluded') or c.get('stage')!='NUMBERED_CONFIRMED' or set(c)&TARGET: raise ValueError('target/result exclusion failure')
    if len(c['horses'])!=c['expected_count'] or len({h['number'] for h in c['horses']})!=c['expected_count'] or any(h['number'] in c.get('official_cancelled_numbers',[]) for h in c['horses']): raise ValueError('field mismatch')
    specialist=event_dir/'specialists'; receipt_path=specialist/'stage_receipt.json'
    receipt=read(receipt_path) if receipt_path.exists() else None
    complete=receipt and receipt.get('status')=='COMPLETE'
    t=stamp(cutoff) if cutoff else max(saved,stamp(receipt['completed_at'])) if complete else saved
    if not saved<=t<post: raise ValueError('cutoff outside frozen preoff window')
    sources=c['sources']
    if not sources: raise ValueError('sources missing')
    for s in sources:
        if not s.get('url') or not any(valid_sha(s.get(k)) for k in ('sha256','capture_sha256')) or stamp(s['observed_at'])>saved: raise ValueError('invalid/future source')
    observed=max(stamp(s['observed_at']) for s in sources).isoformat()
    day=post.date(); local_day=t.astimezone(post.tzinfo).date()
    def check_observed(o):
        if isinstance(o,dict):
            for k,v in o.items():
                if k.endswith('observed_at') and v and stamp(v)>t: raise ValueError('future timestamp')
                check_observed(v)
        elif isinstance(o,list):
            for v in o: check_observed(v)
    check_observed(c)
    for h in c['horses']:
        if set(h)&TARGET: raise ValueError('target result in runner')
        for k in ('past_runs','past_nonstarts'):
            for q in h.get(k,[]):
                d=date.fromisoformat(q['date'])
                if d>=day or d>local_day: raise ValueError('future historical row')
    roster_bytes=roster_path.read_bytes(); roster=json.loads(roster_bytes)
    if stamp(roster['captured_at'])>t: raise ValueError('future roster')
    rr={r['名前'].replace(' ',''):r for r in roster['rows']}
    selected=list(dict.fromkeys(participants or DEFAULT))
    if not selected or any(p not in rr or p not in ROLE_FIELDS for p in selected): raise ValueError('unverified or unsupported participant')
    evidence=[]; pointers={}
    def add(pointer,value):
        if pointer in pointers: return pointers[pointer]
        d=sha(canonical(value)); eid=sha(canonical([cardsha,pointer,d]))
        evidence.append(dict(id=eid,card_sha256=cardsha,observed_at=observed,payload=value,sha256=d,pointer=pointer))
        pointers[pointer]=eid; return eid
    def refs(pointer,value):
        ids=[add(pointer,value)]
        if isinstance(value,dict):
            for k,v in sorted(value.items()): ids+=refs(pointer+'/'+escaped(k),v)
        elif isinstance(value,list):
            for i,v in enumerate(value): ids+=refs(pointer+'/'+str(i),v)
        return ids
    common=[]
    for k in ('race_id','venue','name','post_time','distance','surface','turn','expected_count','official_grade','history_basis','comparison_limitations'):
        if k in c: common+=refs('/'+k,c[k])
    briefings=[]
    for p in selected:
        r=rr[p]; field_ids=[]; missing=[]
        for i,h in enumerate(c['horses']):
            for k in dict.fromkeys(COMMON+ROLE_FIELDS[p]):
                v=h.get(k)
                if v is None or v==[] or v=={}:
                    missing.append({'number':h['number'],'field':k,'reason':'NOT_AVAILABLE_IN_FROZEN_CARD'})
                    if k in h: field_ids+=refs('/horses/'+str(i)+'/'+escaped(k),v)
                    continue
                field_ids+=refs('/horses/'+str(i)+'/'+escaped(k),v)
        briefings.append({'person':p,'person_id':r['url'].rsplit('/',1)[-1],'role':r['専門領域'],'meeting_role':r['会議上の役割'],'voice':r['性格・口調'] if r.get('設定状態')=='確定' else None,'role_record_status':r.get('設定状態'),'evidence_ids':list(dict.fromkeys(common+field_ids)),'missing':missing,'derived_material_ids':[],'assignment':'独立して資料と根拠を検討。根拠IDを明記、観察事実と解釈・未確認を区別。質問や補足は自然に。結論・反論・発言数を強制しない。'})
    derived=[]; derived_missing=[]
    for role,filename in [('戸倉迅','position.json'),('桐生駿','jockey.json')]:
        if role not in selected: continue
        usage=next(b for b in briefings if b['person']==role)
        path=specialist/'evidence'/filename
        if not complete or not path.exists() or stamp(receipt['completed_at'])>t:
            derived_missing.append({'person':role,'reason':'SPECIALIST_STAGE_NOT_AVAILABLE_BY_CUTOFF'}); continue
        data=path.read_bytes(); sh=sha(data); z=json.loads(data)
        if receipt['files'].get('evidence/'+filename)!=sh or receipt['forecast_sha256']!=snap['forecast_sha256'] or z['archive_sha']!=snap['forecast_sha256']: raise ValueError('specialist receipt mismatch')
        if z['input_hash']!=sha(json.dumps(c,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()) or z['role']!=role: raise ValueError('specialist input mismatch')
        if not saved<=stamp(z['started_at'])<=stamp(z['completed_at'])<=t: raise ValueError('specialist timestamps outside cutoff')
        if z.get('video_viewed') or z.get('tickets') or z.get('status')!='EXECUTED_DESCRIPTIVE_EVIDENCE_NOT_FORECAST': raise ValueError('specialist scope mismatch')
        if {(r['number'],r['name']) for r in z['rows']}!={(h['number'],h['name']) for h in c['horses']}: raise ValueError('specialist field mismatch')
        check_observed(z)
        mid=sha(canonical([cardsha,role,sh]))
        derived.append({'id':mid,'person':role,'source_sha256':sh,'source':'specialists/evidence/'+filename,'completed_at':z['completed_at'],'input_evidence_ids':usage['evidence_ids'],'payload':z['rows'],'status':'DERIVED_DESCRIPTIVE_NOT_DIRECT_CARD_FACT'})
        usage['derived_material_ids'].append(mid)
    result={'schema':'prism.meeting_material_pack/v1','version':VERSION,'race_id':c['race_id'],'cutoff':t.isoformat(),'card_sha256':cardsha,'frozen_snapshot_sha256':sha((frozen/'snapshot.json').read_bytes()),'roster_sha256':sha(roster_bytes),'sources':sources,'participants':selected,'briefings':briefings,'evidence':evidence,'derived_materials':derived,'derived_missing':derived_missing,'global_missing':['映像視聴・調教・馬体の現認なし','当日更新未確認','内部会議未実行。資料のみ'],'no_new_forecast_or_ledger':True}
    result['pack_id']=sha(canonical(result)); return result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--event-dir',required=True,type=Path); p.add_argument('--roster',required=True,type=Path)
    p.add_argument('--cutoff'); p.add_argument('--participants',nargs='+'); p.add_argument('--out',required=True,type=Path)
    a=p.parse_args(); out=a.out.resolve(); event=a.event_dir.resolve()
    if out==event or event in out.parents: raise ValueError('output cannot be inside frozen event')
    z=prepare(event,a.roster,a.cutoff,a.participants)
    data=canonical(z)+b'\n'
    if out.exists():
        if out.read_bytes()!=data: raise FileExistsError('output differs; use new path')
    else:
        with out.open('xb') as f:f.write(data)
    print(z['pack_id'],len(z['evidence']),len(z['derived_materials']))
if __name__=='__main__':main()
