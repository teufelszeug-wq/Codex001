"""Strict read-only, as-of rider research evidence. Not an engine or a betting
service. Local NAR abbreviations and PDF-only rows never become ID-linked pair
history. Historical QA must not pass hindsight-collected evidence as preoff.
"""
import argparse,hashlib,json,re,sqlite3,zipfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
from contextlib import closing
JST=timezone(timedelta(hours=9));STATE='OFFICIAL_JRA_ID'
WARNING='Partial observed sample; selected ten only; no NAR rider ID verified. Raw win/top2/top3 rates are not rider causal effects.'
def sha(b):return hashlib.sha256(b).hexdigest()
def stamp(v):
 t=datetime.fromisoformat(v)
 if t.utcoffset() is None:raise ValueError('timestamp requires offset')
 return t
def open_db(path,expected_sha,version='v20'):
 p=Path(path);b=p.read_bytes();member=f'{version}_rider_study_final/riders.sqlite'
 if sha(b)!=expected_sha:raise ValueError('DB ZIP SHA mismatch')
 with zipfile.ZipFile(p) as z:
  m=json.loads(z.read(f'manifest_{version}.json'));raw=z.read(member)
 if m['files'].get(member)!=sha(raw):raise ValueError('DB member SHA mismatch')
 c=sqlite3.connect(':memory:');c.deserialize(raw);c.execute('PRAGMA temp_store=MEMORY');c.execute('PRAGMA query_only=ON');c.row_factory=sqlite3.Row
 if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('DB check failed')
 return c,sha(raw)
def metrics(rows):
 n=len(rows);w=sum(r['finish']==1 for r in rows);t2=sum(r['finish'] in (1,2) for r in rows);t3=sum(r['finish'] in (1,2,3) for r in rows)
 return dict(starts=n,wins=w,top2=t2,top3=t3,win_pct=round(100*w/n,1) if n else None,top2_pct=round(100*t2/n,1) if n else None,top3_pct=round(100*t3/n,1) if n else None,sample_status='NO_OBSERVATIONS' if not n else 'SMALL_LT_10' if n<10 else 'OBSERVED')
def split(rows,asof,available):
 pre=[];retro=[];unknown=[]
 for r in rows:
  try:ts=stamp(r['observed_at'])
  except (ValueError,TypeError):unknown.append(r);continue
  (pre if ts<=asof and available else retro).append(r)
 return dict(available_at_cutoff=metrics(pre),retrospective_only=metrics(retro),unproven_timestamp=metrics(unknown),all_observed_before_date=metrics(rows))
def supported_rider(h,cut):
 j=h.get('official_jockey_id');p=h.get('jockey_id_verified_source')
 if not isinstance(p,dict) or not isinstance(j,str) or p.get('official_id')!=j:return None
 if not isinstance(p.get('url'),str) or not p['url'].startswith('https://www.jra.go.jp/') or not re.fullmatch(r'[0-9a-f]{64}',p.get('sha256','')):return None
 try:
  if stamp(p['observed_at'])>cut:return None
 except (ValueError,TypeError,KeyError):return None
 if re.fullmatch(r'JRA:\d{5}',j):return j[4:]
 return None
def horse_key(c,h):
 keys=[h.get('official_jra_id'),h.get('official_nar_id'),h.get('official_horse_id')]
 keys=[k for k in keys if isinstance(k,str) and re.fullmatch(r'(?:JRA|NAR):\d+',k)]
 if len(set(keys))!=1:return None
 r=c.execute('SELECT * FROM horses WHERE horse_key=?',(keys[0],)).fetchone()
 if not r:return None
 p=h.get('pedigree') or {};values=(h.get('name'),h.get('birth_date'),p.get('sire'),p.get('dam'),p.get('damsire'))
 old=tuple(r[k] for k in ('name','dob','sire','dam','damsire'))
 return keys[0] if all(values) and values==old and r['identity_status'] in ('JRA_EXACT_PROFILE','NAR_EXACT_COMPOSITE') else None
def collect(c,card,h,asof,available):
 day=asof.astimezone(JST).date().isoformat();rid=supported_rider(h,asof);hk=horse_key(c,h)
 out=dict(number=h['number'],name=h['name'],rider_id_status='NO_VERIFIED_JRA_ID' if not rid else 'JRA_ID_SOURCE_REPORTED',horse_key_verified_against_db=hk,pair_status='ID_NOT_VERIFIED_OR_NOT_IN_STUDY',jockey_only=None,pair=None)
 if not rid:return out
 names=c.execute("SELECT DISTINCT jockey FROM rides WHERE jockey_id=? AND jockey_identity_status=? AND provider='JRA'",(rid,STATE)).fetchall()
 if len(names)!=1:out['rider_id_status']='NOT_IN_SELECTED_STUDY_OR_AMBIGUOUS';return out
 canonical=names[0][0];base="day<? AND (finish>0 OR finish_raw='中止')"
 confirmed=c.execute(f"SELECT * FROM rides WHERE {base} AND jockey_id=? AND jockey_identity_status=? AND provider='JRA'",(day,rid,STATE)).fetchall()
 unlinked=c.execute(f'SELECT * FROM rider_pdf_only WHERE {base} AND jockey=?',(day,canonical)).fetchall()
 name_only=c.execute(f"SELECT * FROM rides WHERE {base} AND jockey=? AND jockey_identity_status='EXACT_NAME_ONLY' AND provider='JRA'",(day,canonical)).fetchall()
 nar=c.execute(f"SELECT * FROM rides WHERE {base} AND jockey_id=? AND jockey_identity_status='JRA_AFFILIATION_EXACT_SHORT_NAME_MATCH_TO_JRA_ID_NAR_ID_UNVERIFIED' AND provider='NAR'",(day,rid)).fetchall()
 cond=(card.get('venue'),card.get('surface'),card.get('distance'))
 def co(rows):return [r for r in rows if None not in cond and (r['venue'],r['surface'],r['distance'])==cond]
 cohorts={'jra_id_verified':confirmed,'jra_rider_name_only_unlinked_pdf':unlinked,'jra_rider_name_only_linked_horse':name_only,'nar_affiliate_alias_not_official_nar_id':nar}
 out['rider_id_status']='VERIFIED_ID_MATCH_JRA_COHORT'
 out['jockey_only']={k:{'all_conditions':split(v,asof,available),'exact_venue_surface_distance':split(co(v),asof,available)} for k,v in cohorts.items()}
 if hk:
  pair=[r for r in confirmed if r['horse_key']==hk]
  out['pair_status']='JRA_HORSE_AND_JOCKEY_ID_MATCH_ONLY' if pair else 'NO_ID_MATCHED_PAIR_OBSERVED_NOT_ZERO_ABILITY'
  out['pair']={'rates':split(pair,asof,available),'rows':[{k:r[k] for k in ('day','race_key','horse_key','jockey_id','finish','finish_raw','source_url','source_sha','observed_at')} for r in sorted(pair,key=lambda r:(r['day'],r['race_key']))]}
 return out
def report(c,card,asof,zip_sha,receipt=None):
 cut=stamp(asof);post=stamp(card['post_time'])
 if cut>=post:raise ValueError('not preoff cutoff')
 ts=[stamp(s['observed_at']) for s in card.get('sources',[])]
 if not ts:raise ValueError('card lacks source timestamp')
 live=max(ts)<=cut
 available=False
 if receipt:
  # Only use receipts supplied by the caller after verifying Library delivery.
  if receipt.get('verified_sha256')!=zip_sha:raise ValueError('checkpoint receipt wrong SHA')
  available=bool(live and receipt.get('library_reference') and stamp(receipt['verified_at'])<=cut)
 return dict(race_id=card['race_id'],asof=asof,history_day_cutoff_exclusive=cut.astimezone(JST).date().isoformat(),checkpoint_receipt=receipt,checkpoint_and_card_available=available,card_sources_observed_before_cutoff=live,warning=WARNING,rows=[collect(c,card,h,cut,available) for h in card['horses']],purpose='DESCRIPTIVE_EVIDENCE_ONLY',tickets=[])
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--card',required=True);p.add_argument('--db-zip',required=True);p.add_argument('--expected-sha',required=True);p.add_argument('--version',default='v20');p.add_argument('--asof',required=True);p.add_argument('--receipt');a=p.parse_args()
 b=Path(a.card).read_bytes();db,h=open_db(a.db_zip,a.expected_sha,a.version)
 with closing(db):r=report(db,json.loads(b),a.asof,a.expected_sha,json.loads(Path(a.receipt).read_text()) if a.receipt else None)
 r.update(card_sha=sha(b),zip_sha=a.expected_sha,db_member_sha=h)
 assert Path(a.card).read_bytes()==b
 print(json.dumps(r,ensure_ascii=False,allow_nan=False))
