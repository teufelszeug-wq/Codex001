"""Immutable race-day observations across flat and fact-only Banei.
Official results never enter preoff data; already-off races are excluded individually.
A rider change cannot inherit a prior rider's pairing statistics. No new forecasts or tickets.
"""
from pathlib import Path
from zipfile import ZipFile
from contextlib import ExitStack
from datetime import datetime,timezone
from collections import Counter
from nar_result_adapter_v070 import data, key, require, stamp, sha
from race_day_delta_v070 import read,put,weight,subseq
from edition_settlement_v070 import safe
import json,re

def post(k,r):
    d=k[1]; t=r['発走時刻'].zfill(4)
    return stamp(f'{d[:4]}-{d[4:6]}-{d[6:]}T{t[:2]}:{t[2:]}:00+09:00')

def observe(spec,root,official,cap,visible,out,*,fact_archive,fact_member,fact_sha,now=None,previous_zip=None,previous_capture=None):
    root=Path(root);out=Path(out);s=read(spec);vis=read(visible);now=now or datetime.now(timezone.utc)
    r,h,p,t,url,rawsha=data(official,cap);day=s['date'].replace('-','')
    require(stamp(t)<=now and stamp(vis['observed_at'])<=now and vis['date']==s['date'],'observation chronology')
    reused=False;prior_sha=None
    if stamp(vis['observed_at'])<stamp(t):
        require(previous_zip is not None and previous_capture is not None,'older change evidence lacks earlier official snapshot')
        pr,ph,pp,pt,pu,prior_sha=data(previous_zip,previous_capture)
        require(stamp(pt)<=stamp(vis['observed_at'])<stamp(t),'prior capture not bound to visible evidence')
        # Reuse only if exhaustive change fields match exactly. All outcome rows remain excluded per race below.
        dr={key(x):x for x in pr};dh={key(x)+(int(x['馬番']),):x for x in ph}
        cr={key(x):x for x in r};ch={key(x)+(int(x['馬番']),):x for x in h}
        require(dr.keys()==cr.keys() and dh.keys()==ch.keys(),'coverage changed, need fresh visible evidence')
        fields=('馬名','枠番','騎手名','負担重量','着差')
        require(all(all(dh[k][f]==ch[k][f] for f in fields) for k in dh),'new scratch or rider/weight change, need fresh visible evidence')
        reused=True
    require(all(x['競走年月日']==day for x in r+h+p),'wrong date')
    rr={key(x):x for x in r};hh={key(x)+(int(x['馬番']),):x for x in h};require(len(rr)==len(r) and len(hh)==len(h),'duplicate source row')
    vc={}
    for venue,v in vis['venues'].items():
        require(v['url'].startswith('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RaceList?'),'unexpected visible source')
        for n,b,horse,kind,reason,content in v['rows']:
            k=(venue,day,str(n),b,kind);require(k not in vc,'duplicate change');vc[k]=(horse,reason,content)
    require(set(vis['venues'])=={x[0] for x in rr},'venue evidence coverage')
    used=set();rows=[];seen=set();pts=0;skipped=[];affected=[];jockey_ref=[]
    def one(c,l,cardsha,ledgersha,fact=False):
        nonlocal pts
        k=c['venue'],day,str(int(c['race_id'][-2:]));require(k not in seen and k in rr,'race coverage');seen.add(k)
        a=rr[k];by={x[3]:v for x,v in hh.items() if x[:3]==k};prior={x['number']:x for x in c['horses']};old=set(c.get('official_cancelled_numbers',[]))
        require(set(by)==set(prior)|old and len(by)==int(a['頭数']),'registered field mismatch')
        pts+=l['points']; off=post(k,a); oldoff=stamp(c['post_time'])
        if min(off,oldoff)<=max(stamp(t),stamp(vis['observed_at'])) or any(key(x)==k for x in p) or any(x['着順'] or x['タイム'] or x['上がり3F'] or x['着差'] not in ('','出走取消','競走除外') for x in by.values()):
            skipped.append(dict(race_id=c['race_id'],status='POST_OR_OUTCOME_EXCLUDED'));return
        require(not any(a[f] for f in a if f.startswith(('ハロンタイム','上がり','コーナー通過順'))),'target result stats')
        require(int(a['距離'])==c['distance'],'distance mismatch')
        require(all(prior[n]['name']==by[n]['馬名'] and prior[n]['frame']==int(by[n]['枠番']) for n in prior),'identity mismatch')
        canc={n for n,x in by.items() if x['着差'] in ('出走取消','競走除外')};require(old<=canc,'scratch reversal')
        changes=[];entries=[]
        for n,x in sorted(by.items()):
            q=prior.get(n);status=x['着差']
            if n in canc:
                evidence=vc.get(k+(n,status));require(evidence is not None and evidence[0]==x['馬名'],'scratch evidence mismatch')
                used.add(k+(n,status));changes.append(dict(number=n,horse=x['馬名'],kind=status,reason=evidence[1],new=n not in old));continue
            require(q is not None,'missing prior horse')
            changed=not subseq(q['jockey'],x['騎手名']) or float(q['weight'])!=weight(x['負担重量'])
            if changed:
                v=vc.get(k+(n,'騎手変更'));require(v and v[0]==x['馬名'],'missing rider change evidence')
                m=re.fullmatch(r'(.+) ([0-9.]+)kg → (.+) ([0-9.]+)kg',v[2])
                require(m and subseq(q['jockey'],m[1]) and float(m[2])==float(q['weight']) and m[3]==x['騎手名'] and float(m[4])==weight(x['負担重量']),'rider change disagreement')
                used.add(k+(n,'騎手変更'));jockey_ref.append((c['race_id'],n))
                changes.append(dict(number=n,horse=x['馬名'],kind='騎手変更',reason=v[1],old_jockey=q['jockey'],new_jockey_display=x['騎手名'],old_weight=float(q['weight']),new_weight=weight(x['負担重量']),visible_details=v[2],pair_stats='UNCONFIRMED_NEW_RIDER'))
            w=x['馬体重'];d=x['馬体重増減']
            require((not w and not d) or (w.isdigit() and int(w)>0 and re.fullmatch(r'[+-]?\d+',d)),'bodyweight invalid')
            entries.append(dict(number=n,horse=x['馬名'],frame=int(x['枠番']),jockey_display=x['騎手名'],assigned_weight_display=x['負担重量'],bodyweight_kg=int(w) if w else None,bodyweight_change_kg=int(d) if w else None))
        for submit in l['submissions']:
            for ticket in submit['tickets']:
                if ticket['bet_type']!='枠連' and set(ticket['combination'])&(canc-old):affected.append(dict(race_id=c['race_id'],ticket_id=ticket['ticket_id'],virtual_yen=ticket['yen'],status='PENDING_OFFICIAL_REFUND'))
        rows.append(dict(race_id=c['race_id'],venue=k[0],race_name=a['レース名'],post_time=off.isoformat(),prior_post_time=oldoff.isoformat(),weather=a['天候'] or None,going=a['馬場'] or None,registered=len(by),active=len(entries),prior_active=len(by)-len(old),changes=changes,entries=entries,prior_card_sha256=cardsha,prior_ledger_sha256=ledgersha,prior_points=l['points'],fact_only=fact))
    with ExitStack() as stack:
        zs={}
        for a,o in s['archives'].items():
            safe(o['filename']);f=root/o['filename'];require(sha(f.read_bytes())==o['sha256'],'archive pin mismatch');zs[a]=stack.enter_context(ZipFile(f));require(zs[a].testzip() is None,'archive CRC')
        for e in s['entries']:
            b={}
            for k,v in e['files'].items():safe(v['member']);b[k]=zs[v['archive']].read(v['member'])
            c,l,rc=[json.loads(b[k]) for k in ('card','ledger','receipt')]
            require(c['race_id']==l['race_id']==rc['race_id']==e['race_id'] and sha(b['ledger'])==rc['virtual_ledger_sha256']==e['expected_ledger_sha256'] and all(sha(b[k])==rc[k+'_sha256'] for k in ('card','forecast','snapshot')),'issued pins')
            one(c,l,sha(b['card']),sha(b['ledger']))
        safe(fact_member); require(sha(zs[fact_archive].read(fact_member))==fact_sha,'fact sidecar SHA')
        for f in json.loads(zs[fact_archive].read(fact_member)):
            c=dict(f,race_id=f"{day}-NAR-{f['venue']}-{f['race_no']:02d}")
            one(c,{'points':0,'submissions':[]},fact_sha,None,True)
    require(seen==set(rr) and pts==s['expected_points'],'wrong release coverage')
    require(all(k in used or any(x['race_id']==f'{day}-NAR-{k[0]}-{int(k[2]):02d}' for x in skipped) for k in vc),'unbound visible change')
    result=dict(classification='PREOFF_PER_RACE_FACT_ONLY_NO_MODEL_OR_TICKETS',date=s['date'],observed_at=t,visible_at=vis['observed_at'],official_sha256=rawsha,official_url=url,visible_sha256=sha(Path(visible).read_bytes()),reused_visible_change_evidence=reused,previous_official_sha256=prior_sha,spec_sha256=sha(Path(spec).read_bytes()),fact_source_sha256=fact_sha,original_points=pts,original_races=len(seen),preoff_races=len(rows),skipped=skipped,races=rows,affected=affected,new_registered_points=0,reference_predictions=0,settlement_status='PENDING_OFFICIAL_REFUND',rider_changed=len(jockey_ref))
    put(out,result);return result
