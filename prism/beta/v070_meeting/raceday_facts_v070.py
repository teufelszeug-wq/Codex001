"""Compare two official preoff observations; store actual weight and market facts.
No market/weight forecast adjustment, tickets or post-off input allowed."""
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import urlparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import json, re, math
from nar_result_adapter_v070 import data, rows, key, require, stamp, sha
from race_day_delta_v070 import compare,put

def load_odds(z,c):
    b=Path(z).read_bytes();l=Path(c).read_text().splitlines()
    require(len(l)==3 and l[2]==sha(b),'odds ZIP SHA mismatch')
    u=urlparse(l[1]);require(u.scheme=='https' and u.hostname in ('keiba.go.jp','www.keiba.go.jp') and u.path=='/KeibaWeb/DataDownload/OddsDataDownload' and u.query=='type=daily','wrong official odds source')
    with ZipFile(z) as q:
        require(q.testzip() is None and len(q.namelist())==1,'odds ZIP integrity')
        return rows(q,'_odds.csv'),l
def index(xs,keyfunc):
    d={}
    for x in xs:
        k=keyfunc(x);require(k not in d,'duplicate key');d[k]=x
    return d
def facts(spec,aroot,oldzip,oldcap,oldreceipt,newzip,newcap,oddszip,oddscap,out,*,now=None):
    out=Path(out);now=now or datetime.now(timezone.utc)
    require(not out.exists(),'output exists')
    pr,ph,pp,pt,pu,ps=data(oldzip,oldcap);cr,ch,cp,ct,cu,cs=data(newzip,newcap)
    prior=json.loads(Path(oldreceipt).read_bytes());require(prior.get('official_zip_sha256')==ps and prior.get('observed_at')==pt,'previous receipt not bound')
    require(not pp and not cp and stamp(pt)<stamp(ct)<=now,'chronology or result rows')
    o,ol=load_odds(oddszip,oddscap);ot,ou,os=ol
    require(stamp(ct)<=stamp(ot)<=now,'odds timestamp boundary')
    require(all(not x['着順'] and not x['タイム'] and not x['上がり3F'] for x in ph+ch),'outcome leakage')
    rk=key;hk=lambda x:key(x)+(int(x['馬番']),)
    p=index(pr,rk);c=index(cr,rk);a=index(ph,hk);b=index(ch,hk)
    require(p.keys()==c.keys() and a.keys()==b.keys(),'coverage differs')
    outcomes=[k for k in c if any(c[k][f] for f in c[k] if f.startswith(('ハロンタイム','上がり','コーナー通過順')))]
    require(not outcomes,'target result stats')
    scratch=lambda x:x['着差'] in ('出走取消','競走除外')
    old_cancel={k for k,x in a.items() if scratch(x)};new_cancel={k for k,x in b.items() if scratch(x)}
    require(old_cancel<=new_cancel,'scratch reversal requires manual review')
    active=set(b)-new_cancel
    # All odds are a separate source, never a feature in the frozen model.
    single=index([x for x in o if x['賭式']=='単勝'],lambda x:key(x)+(int(x['番号1']),))
    require(set(single)==active,'single odds field not equal active runners')
    require(all(key(x) in c for x in o),'odds outside race coverage')
    for k,r in c.items():
        when=stamp(f"{k[1][:4]}-{k[1][4:6]}-{k[1][6:]}T{r['発走時刻'].zfill(4)[:2]}:{r['発走時刻'].zfill(4)[2:]}:00+09:00")
        require(stamp(ct)<when and stamp(ot)<when,'after post no preoff receipt')
    out.mkdir();v=compare(spec,aroot,newzip,newcap,out/'issued_check',now=now)
    require(prior['original_points']==v['original_points'] and prior['selection_spec_sha256']==v['selection_spec_sha256'],'original publication changed')
    arows=index(prior['races'],lambda x:x['race_id']);currows=index(v['races'],lambda x:x['race_id'])
    require(arows.keys()==currows.keys() and all(arows[k]['prior_ledger_sha256']==currows[k]['prior_ledger_sha256'] for k in arows),'original ledger changed')
    by=defaultdict(list);race_d=Counter();horse_d=Counter();changes=[]
    for k,r in c.items():
        for f,y in r.items():
            if p[k][f]!=y:race_d[f]+=1;changes.append(dict(race_key=k,field=f,old=p[k][f],new=y))
    for k,r in b.items():
        x=a[k]
        for f,y in r.items():
            if x[f]!=y:horse_d[f]+=1
        if k in new_cancel:continue
        o0=single[k];val=float(o0['オッズ']);require(math.isfinite(val) and val>=0,'malformed odds')
        w=r['馬体重'];d=r['馬体重増減']
        require((not w and not d) or (w.isdigit() and int(w)>0 and re.fullmatch(r'[+-]?\d+',d)),'malformed bodyweight')
        by[k[:3]].append(dict(number=k[3],frame=int(r['枠番']),horse=r['馬名'],bodyweight_kg=int(w) if w else None,bodyweight_change_kg=int(d) if w else None,prior_bodyweight_kg=int(x['馬体重']) if x['馬体重'] else None,weight_changed=bool(w and w!=x['馬体重']) or (bool(d) and d!=x['馬体重増減']),single_odds_raw=o0['オッズ'],single_odds=val if val>0 else None,popularity_raw=o0['人気'],odds_valid_for_display=val>0))
    rr=[]
    for k,r in sorted(c.items()):
        venue,day,n=k;rid=f'{day}-NAR-{venue}-{int(n):02d}';require(rid in currows,'unmapped issued race')
        orig=currows[rid]
        rr.append(dict(race_id=rid,name=r['レース名'],venue=venue,post_time=orig['post_time'],weather=r['天候'],going=r['馬場'],distance=int(r['距離']),registered=orig['registered'],active=orig['active'],new_since_previous_cancellations=sorted([z[3] for z in new_cancel-old_cancel if z[:3]==k]),entries=sorted(by[k],key=lambda x:x['number']),prior_ledger_sha256=orig['prior_ledger_sha256']))
    res=dict(classification='PREOFF_OFFICIAL_REFERENCE_FACTS_NO_NEW_MODEL_OR_TICKETS',date=prior['date'],previous_observed_at=pt,race_observed_at=ct,odds_observed_at=ot,prior_source_sha256=ps,race_source_sha256=cs,odds_source_sha256=os,prior_source_url=pu,race_source_url=cu,odds_source_url=ou,race_count=len(rr),active=len(active),registered=len(b),cancellations=len(new_cancel),new_cancellations_since_previous=len(new_cancel-old_cancel),race_metadata_changed_fields=dict(race_d),horse_changed_fields=dict(horse_d),race_metadata_changes=changes,bodyweight_published=sum(x['bodyweight_kg'] is not None for rs in rr for x in rs['entries']),bodyweight_updated=sum(x['weight_changed'] for rs in rr for x in rs['entries']),bodyweight_races=[rs['race_id'] for rs in rr if any(x['weight_changed'] for x in rs['entries'])],positive_single_odds=sum(x['odds_valid_for_display'] for rs in rr for x in rs['entries']),zero_single_odds=sum(not x['odds_valid_for_display'] for rs in rr for x in rs['entries']),odds_rows=len(o),odds_bet_type_counts=dict(Counter(x['賭式'] for x in o)),original_points=v['original_points'],affected_points=v['affected_ticket_count'],affected_yen=v['affected_virtual_yen'],new_registered_points=0,reference_prediction_updates=0,settlement_status='PENDING_OFFICIAL_REFUND',races=rr,notes=['単勝オッズは独立した観測事実、0は未成立・欠損扱い。勝率や期待値の計算には使用しない。','馬体重は観測事実、状態評価や予想補正は未実装。前日印・仮想券は変更しない。'])
    put(out/'day_facts.json',res);return res
