"""Day-of official CSV comparison against immutable issued ledger archives.
Only actual preoff observations (not outcomes). Changed cards are new versions,
and the original published ledger is never edited. A new reference forecast is
not an additional registered virtual ticket."""
from pathlib import Path
from zipfile import ZipFile
from datetime import datetime,timezone
from contextlib import ExitStack
import json,re
from copy import deepcopy
from nar_result_adapter_v070 import data,key,require,stamp,sha

def read(p):return json.loads(Path(p).read_bytes())
def put(p,v):
    with Path(p).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def weight(v):
    m=re.fullmatch(r'[^0-9]*([0-9]+(?:\.[0-9]+)?)',v);require(bool(m),'unknown assigned weight');return float(m[1])
def subseq(s,t):
    it=iter(''.join(s.split()));return all(ch in it for ch in ''.join(t.split()))
def compare(spec,root,official,cap,out,*,now=None):
    root=Path(root);out=Path(out);s=read(spec);now=now or datetime.now(timezone.utc)
    rr,hh,pp,observed,url,h=data(official,cap)
    require(stamp(observed)<=now,'future capture')
    day=s['date'].replace('-','');require(not pp,'result rows present: preoff-wide receipt prohibited')
    require(all(r['競走年月日']==day for r in rr+hh),'official day mismatch')
    races={key(r):r for r in rr};require(len(races)==len(rr)==s['expected_races'],'race coverage mismatch')
    require(all(not r['着順'] and r['着差'] in ('','出走取消','競走除外') for r in hh),'target result found')
    require(not any(r.get('タイム') or r.get('上がり3F') for r in hh),'target outcome fields found')
    out.mkdir(parents=True,exist_ok=False);cards=out/'cards';cards.mkdir()
    rows=[];affected=[];total=0;change=0
    with ExitStack() as st:
        archives={}
        from edition_settlement_v070 import safe
        for a,v in s['archives'].items():
            safe(v['filename']);p=root/v['filename'];require(sha(p.read_bytes())==v['sha256'],'source archive pin mismatch')
            z=st.enter_context(ZipFile(p));require(z.testzip() is None,'archive integrity');archives[a]=z
        for e in s['entries']:
            rid=e['race_id'];b={}
            for k,v in e['files'].items():safe(v['member']);b[k]=archives[v['archive']].read(v['member'])
            c,l,rc=[json.loads(b[k]) for k in ('card','ledger','receipt')]
            require(c['race_id']==l['race_id']==rc['race_id']==rid and sha(b['ledger'])==rc['virtual_ledger_sha256']==e['expected_ledger_sha256'] and
               sha(b['card'])==rc['card_sha256'] and sha(b['forecast'])==rc['forecast_sha256'] and sha(b['snapshot'])==rc['snapshot_sha256'],'issued source mismatch')
            k=(c['venue'],day,str(int(rid[-2:])))
            r=races[k];hr=[x for x in hh if key(x)==k];by={int(x['馬番']):x for x in hr};require(len(by)==len(hr),'duplicate horse rows')
            prior={x['number']:x for x in c['horses']};old=set(c.get('official_cancelled_numbers',[]))
            require(set(by)==set(prior)|old and int(r['頭数'])==len(by),'official field mismatch')
            require(stamp(observed)<stamp(c['post_time']),'after post, no update')
            require(r['発走時刻'].zfill(4)==stamp(c['post_time']).strftime('%H%M'),'post time differs, manual hold')
            require(int(r['距離'])==c['distance'],'distance mismatch')
            canc={n for n,x in by.items() if x['着差'] in ('出走取消','競走除外')}
            require(old<=canc,'previous scratch reversal, manual review')
            new=sorted(canc-old)
            for n,a in prior.items():
                x=by[n];require(a['name']==x['馬名'] and int(x['枠番'])==a['frame'],'horse or frame changed, manual hold')
                require(float(a['weight'])==weight(x['負担重量']),'assigned weight changed, manual hold')
                require(subseq(a['jockey'],x['騎手名']),'abbreviation not compatible, verify jockey change')
            hits=[]
            for q in l['submissions']:
                for t in q['tickets']:
                    if t['bet_type']=='枠連':continue # cannot infer frame refund from horse scratch
                    if set(t['combination'])&set(new):hits.append(dict(ticket_id=t['ticket_id'],person=q['person'],bet_type=t['bet_type'],virtual_yen=t['yen'],status='PENDING_OFFICIAL_REFUND'))
            total+=l['points'];affected+=hits
            row=dict(race_id=rid,post_time=c['post_time'],registered=len(by),active=len(by)-len(canc),prior_cancels=sorted(old),
                     new_scratch=[dict(number=n,name=by[n]['馬名'],status=by[n]['着差']) for n in new],
                     weather=r['天候'] or None,going=r['馬場'] or None,bodyweights_available=sum(bool(x['馬体重']) for x in hr if int(x['馬番']) not in canc),
                     prior_ledger_sha256=sha(b['ledger']),prior_card_sha256=sha(b['card']),prior_points=l['points'],affected_tickets=hits,
                     jockey_name_check='RAW_ABBREVIATION_COMPATIBILITY_ONLY_NOT_ID')
            rows.append(row)
            if new:
                change+=1;updated=deepcopy(c);updated['horses']=[a for a in updated['horses'] if a['number'] not in canc];updated['expected_count']=len(updated['horses'])
                updated['official_cancelled_numbers']=sorted(canc);updated['official_cancelled_source']=dict(url=url,observed_at=observed,sha256=h)
                updated['going']=r['馬場'] or None;updated['weather']=r['天候'] or None;updated['sources'].append(dict(url=url,observed_at=observed,sha256=h))
                updated['race_day_revision']=dict(original_card_sha256=sha(b['card']),original_ledger_sha256=sha(b['ledger']),no_additional_registered_tickets=True,change_source_sha256=h)
                d=cards/rid;d.mkdir();put(d/'card.json',updated)
    require(total==s['expected_points'],'wrong published points')
    ret=dict(schema='PRISM_RACE_DAY_DELTA_v070',classification='PREOFF_STATE_ONLY_NO_NEW_REGISTERED_TICKET',date=s['date'],observed_at=observed,
             official_url=url,official_zip_sha256=h,selection_spec_sha256=sha(Path(spec).read_bytes()),race_count=len(rows),
             original_registered=sum(x['registered'] for x in rows),prior_active=sum(x['registered']-len(x['prior_cancels']) for x in rows),
             active=sum(x['active'] for x in rows),new_scratch_races=change,new_scratch_count=sum(len(x['new_scratch']) for x in rows),
             original_points=total,new_registered_points=0,affected_ticket_count=len(affected),affected_virtual_yen=sum(x['virtual_yen'] for x in affected),
             settlement_status='PENDING_NOT_OFFICIAL_REFUND',races=rows,notes=['馬場天候は観測事実。現在モデルの当日馬場補正は未確認。人気・結果・払戻を予想入力に入れない。','差分参考のみ、前日登録票は変更しない。'])
    put(out/'delta_receipt.json',ret);return ret
