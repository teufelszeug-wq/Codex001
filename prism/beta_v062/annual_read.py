"""Read an annual snapshot without copying it into the application.
Target-date filtering is strict; capture timing is retrospective, not original pre-off proof.
"""
import sqlite3,json,re,hashlib,argparse,unicodedata
norm=lambda x: "".join(unicodedata.normalize("NFKC",str(x)).split()).casefold()
from pathlib import Path
from datetime import date,datetime,timezone
from urllib.parse import urlparse,parse_qs
from shared_store import SharedStore

def official_id(h):
    u=urlparse(h.get('horse_profile_url',''))
    if u.hostname not in ('www.keiba.go.jp','sp.keiba.go.jp'):return None
    x=parse_qs(u.query).get('k_lineageLoginCode',[])
    return 'NAR:'+x[0] if len(x)==1 and re.fullmatch(r'\d+',x[0]) else None

def read_context(db_path,bundle):
    card=bundle["card"]
    expanded={x["number"]:x for x in bundle.get("expanded_history",{}).get("rows",[])}
    path=Path(db_path).resolve()
    cut=date.fromisoformat(card['post_time'][:10]).isoformat()
    c=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True);c.row_factory=sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    rows=[]
    for h in card['horses']:
        oid=official_id(h)
        ids=[r[0] for r in c.execute('SELECT identity_id FROM nar_bulk_identity WHERE verified_official_id=?',(oid,))] if oid else []
        ext=expanded.get(h['number'],{});identity=ext.get('identity');jra=ext.get('jra_profile') or {}
        if identity:
            pedigree=h.get('pedigree',{})
            if not (len(identity)==5 and identity[0]==h['name'] and list(map(norm,identity[2:]))==list(map(norm,[pedigree.get('sire'),pedigree.get('dam'),pedigree.get('damsire')]))):raise ValueError('archive identity mismatch')
            exact=[(r[0],r[1]) for r in c.execute('SELECT identity_id,verified_official_id,identity_json FROM nar_bulk_identity WHERE json_extract(identity_json,"$[0]")=?',(identity[0],)) if list(map(norm,json.loads(r[2])))==list(map(norm,identity))]
            for iid,verified in exact:
                if verified and oid and verified!=oid:raise ValueError('conflicting official horse ID')
                if iid not in ids:ids.append(iid)
        out=dict(number=h['number'],name=h['name'],official_id=oid,verified_identity_ids=ids,history=[],official_results=[],trials=[],reconstruction_ability=[],status='MISSING_VERIFIED_ID_OR_HISTORY')
        facts=[]
        if jra.get('matched') and re.fullmatch(r'JRA:\d{10}',jra.get('jra_id','')) and jra.get('source',{}).get('source_sha256'):
            for x in c.execute('SELECT e.historical_runs_json FROM jra_reconstruction_entry e JOIN jra_reconstruction_race r ON e.race_id=r.race_id WHERE e.horse_id=? AND substr(r.post_time,1,10)<?',(jra['jra_id'],cut)):facts.extend(json.loads(x[0]))
            for x in c.execute('SELECT r.race_id,substr(r.post_time,1,10) AS day,r.venue,v.actual_finish AS finish,v.status,v.time,v.agari,v.source_sha FROM jra_reconstruction_result v JOIN jra_reconstruction_race r ON v.race_id=r.race_id WHERE v.horse_id=? AND substr(r.post_time,1,10)<?',(jra['jra_id'],cut)):out['official_results'].append(dict(x))
        if oid:
            for x in c.execute('SELECT raw_json FROM prior_run WHERE horse_id=? AND run_date<?',(oid,cut)):facts.append(json.loads(x[0]))
            for x in c.execute('SELECT evidence_json FROM ability_trial WHERE horse_id=? AND trial_date<?',(oid,cut)):out['trials'].append(json.loads(x[0]))
            for x in c.execute('SELECT r.post_time,a.model_method,a.base_measurement,a.field_relative_ability_score,a.rank FROM horse_ability a JOIN race r ON r.race_id=a.race_id WHERE a.horse_id=? AND substr(r.post_time,1,10)<?',(oid,cut)):
                out['reconstruction_ability'].append(dict(x))
        for iid in ids:
            for x in c.execute('SELECT e.historical_runs_json FROM nar_bulk_entry e JOIN nar_bulk_race r ON r.race_id=e.race_id WHERE e.identity_id=? AND r.day<?',(iid,cut)):
                facts.extend(json.loads(x[0]))
            for x in c.execute('SELECT r.race_id,r.day,r.venue,v.finish,v.status,v.time,v.agari,v.source_sha FROM nar_bulk_result v JOIN nar_bulk_race r ON r.race_id=v.race_id WHERE v.identity_id=? AND r.day<?',(iid,cut)):out['official_results'].append(dict(x))
            for x in c.execute('SELECT r.day,r.race_id,a.model_method,a.base_measurement,a.relative_ability,a.rank FROM nar_bulk_ability a JOIN nar_bulk_race r ON a.race_id=r.race_id WHERE a.identity_id=? AND r.day<?',(iid,cut)):out['reconstruction_ability'].append(dict(x))
            for a in c.execute('SELECT jra_id FROM nar_bulk_verified_jra_alias WHERE identity_id=?',(iid,)):
                for x in c.execute('SELECT e.historical_runs_json FROM jra_reconstruction_entry e JOIN jra_reconstruction_race r ON e.race_id=r.race_id WHERE e.horse_id=? AND substr(r.post_time,1,10)<?',(a[0],cut)):facts.extend(json.loads(x[0]))
        seen=set()
        for x in sorted(facts,key=lambda x:x.get('date',''),reverse=True):
            if not x.get('date') or x['date']>=cut:continue
            key=(x.get('date'),x.get('venue'),x.get('race'),x.get('distance'),x.get('surface'))
            if key not in seen:out['history'].append(x);seen.add(key)
        if out['history'] or out['official_results'] or out['trials']:out['status']='CACHED_PARTIAL_EVIDENCE'
        rows.append(out)
    # Race and venue metadata are distinct from course geometry. No fabricated geometry.
    venue=card['venue']
    track=dict(venue=venue,prior_nar_races=c.execute('SELECT count(*) FROM nar_bulk_race WHERE venue=? AND day<?',(venue,cut)).fetchone()[0],prior_jra_races=c.execute('SELECT count(*) FROM jra_reconstruction_race WHERE venue=? AND substr(post_time,1,10)<?',(venue,cut)).fetchone()[0],course_geometry='NOT_IN_ANNUAL_DB')
    # Jockey names in evidence are not verified rider IDs; retain candidate observations only.
    riders={}
    for h,row in zip(card['horses'],rows):
        name=h.get('jockey')
        candidates=sorted({x.get('jockey') for x in row['history'] if x.get('jockey')})
        riders[str(h['number'])]=dict(card_jockey=name,prior_history_jockey_names=candidates,identity_status='NEEDS_RIDER_ID_FOR_STATS')
    c.close()
    return dict(classification='RETROSPECTIVE_ANNUAL_DB_REFERENCE_NOT_PREOFF_PROOF',race_id=card['race_id'],strict_prior_date=cut,entries=rows,venue_context=track,jockey_reference=riders,network_requests=0)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--annual-db',required=True);p.add_argument('--store',required=True);p.add_argument('--race',required=True);p.add_argument('--revision',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();s=SharedStore(a.store);record=s.get(a.race+'/common',a.revision)
    if record is None:raise SystemExit('common race data missing; collect once before running specialists')
    with open(a.annual_db,'rb') as f:db_hash=hashlib.file_digest(f,'sha256').hexdigest()
    revision=record.digest+'-'+db_hash
    def collect():
        o=read_context(a.annual_db,json.loads(record.payload))
        o['annual_snapshot_sha256']=db_hash;o['common_sha256']=record.digest
        now=datetime.now(timezone.utc).isoformat()
        return json.dumps(o,ensure_ascii=False,sort_keys=True).encode(),dict(source='annual sqlite snapshot '+db_hash,observed_at=now,data_as_of=now)
    cached,state=s.get_or_collect(a.race+'/annual_context',revision,collect)
    o=json.loads(cached.payload);o['cache_status']=state;o['cache_revision']=revision
    with open(a.out,'x',encoding='utf-8') as f:json.dump(o,f,ensure_ascii=False,indent=2)
    print('field',len(o['entries']),'cached',sum(r['status']=='CACHED_PARTIAL_EVIDENCE' for r in o['entries']),'prior histories',sum(len(r['history']) for r in o['entries']),'prior results',sum(len(r['official_results']) for r in o['entries']),'venue',o['venue_context'])
