"""PRISM v063 representative-team replay of frozen shared cards.
Never backdates a new forecast, never fetches or writes evidence or archived input.
"""
from __future__ import annotations
import argparse, json, hashlib, copy
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from live_pipeline import local_reports,digest

ROOT=Path(__file__).resolve().parent
VERSION='0.6.4'
TEAMS={
 'ability':('堂前岳',['黒川統司'],'ability'),
 'pace':('高梨慧',['早瀬展','戸倉迅'],'agari'),
 'course':('宮坂直矩',['橘潮','藤代環'],'course'),
 'condition':('佐伯恒一',['鷹取美冬','三崎レイ','桐生駿','牧野俊介'],'condition'),
 'pedigree':('白峰遥',[],None),
 'value':('御影透',['穴見爆'],'nvalue'),
 'learning':('児玉栞',[],None)}
def load_roster():
 p=ROOT/'character_roles_20261123.json'; raw=p.read_bytes()
 data=json.loads(raw); out={}
 for r in data['rows']:
  name=r['名前'].replace(' ','');out[name]=dict(person_id=r['url'].rsplit('/',1)[1],legacy_record=r)
 required={p for rep,members,_ in TEAMS.values() for p in [rep,*members]}|{'篠宮律','りお'}
 if set(out)!=required:raise ValueError('legacy roster mismatch')
 return out,hashlib.sha256(raw).hexdigest()
def read_verified(directory):
 def read(name):
  p=directory/(name+'.json');return p.read_bytes()
 s=json.loads(read('snapshot'));a,b,f=map(read,('active_card','card','forecast'))
 for k,v in [('active_card_sha256',a),('card_sha256',b),('forecast_sha256',f)]:
  if hashlib.sha256(v).hexdigest()!=s[k]:raise ValueError('immutable SHA mismatch '+k)
 c=json.loads(a);old=json.loads(f);cut=c['post_time'][:10]
 if c['race_id']!=old['race_id']:raise ValueError('race/card mismatch')
 if digest(c)!=old['common_card_hash']:
  full=json.loads(b)
  if digest(full)!=old['common_card_hash'] or not c.get('official_cancelled_numbers'):raise ValueError('race/card mismatch')
  # archived forecast included scratches. Replay active field only and withhold aggregate.
  old['_cancelled_active_card_mismatch']=True
 if datetime.fromisoformat(s['saved_at'])>=datetime.fromisoformat(c['post_time']):raise ValueError('archive not preoff')
 if not c.get('result_fields_excluded'):raise ValueError('unverified result exclusion')
 for h in c['horses']:
  if any(p['date']>=cut for p in h['past_runs']):raise ValueError('target/future history')
 ctx=old.get('annual_context')
 for e in (ctx or {}).get('entries',[]):
  for k in ('history','complete_sectional_evidence'):
   if any(p.get('date','9999')>=cut for p in e.get(k,[])):raise ValueError('target/future context')
 return c,old,s
def execute(directory:Path, temporary=None):
 c,old,s=read_verified(directory);roster,rhash=load_roster();before=digest(c)
 # One call to actual prior implementation: all seven distinct formulas, one frozen common input.
 # No impersonation, no independent LLM claim.
 context=copy.deepcopy(old.get('annual_context'))
 if old.get('_cancelled_active_card_mismatch') and context:
  active={h['number'] for h in c['horses']}
  context['entries']=[e for e in context['entries'] if e['number'] in active]
 run=local_reports(copy.deepcopy(c),context)
 if digest(c)!=before:raise ValueError('input mutation')
 temporary=temporary or {}
 if any(t not in TEAMS or not isinstance(m,list) or any(x not in roster or x in ('篠宮律','りお') for x in m) for t,m in temporary.items()):raise ValueError('invalid temporary participant')
 n=len(c['horses']); expected={(h['number'],h['name']) for h in c['horses']}
 def report(role):
  x=run['readers'][role]
  if {(r['number'],r['name']) for r in x['rows']}!=expected or len(x['rows'])!=n:raise ValueError('reader field mismatch')
  return dict(role=role,reader_run_id=x['run_id'],status=x['status'],ranking=x['ranking'],rows=x['rows'],common_hash=before)
 reps={};ids=set()
 for team,(rep,members,role) in TEAMS.items():
  newmembers=list(dict.fromkeys([*members,*temporary.get(team,[])]));newmembers=[x for x in newmembers if x!=rep]
  w=report(role) if role else None
  if w:
   if w['reader_run_id'] in ids:raise ValueError('duplicate independent id')
   ids.add(w['reader_run_id'])
  reps[team]=dict(team_run_id=uuid4().hex,representative_id=roster[rep]['person_id'],representative=rep,
   normal_members=members,temporary_members=[m for m in newmembers if m not in members],members=newmembers,
   representative_report=w,submission_status=('EXECUTED' if w else 'NOT_IMPLEMENTED'),member_evidence_refs=[])
 # Common rider evidence is computed by old engine, then handed to 桐生 without pretending an independent new prediction.
 pairs=run.get('jockey_pair_evidence',[])
 for team,t in reps.items():
  for person in t['members']:
   evidence_status='NOT_EXECUTED';ref=None
   if person=='桐生駿' and pairs:
    evidence_status='SHARED_EVIDENCE_ONLY';ref='jockey_pair_evidence'
   if person=='三崎レイ':evidence_status='NOT_VIEWED_NO_FRAME_EVIDENCE'
   t['member_evidence_refs'].append(dict(person=person,person_id=roster[person]['person_id'],status=evidence_status,ref=ref))
 # Preserve legacy numeric aggregation pending formal validation. Partial or qualitative opinions do not veto.
 # At least all field members have prior comparable evidence from ability or N-Value and old HOLD cannot be promoted.
 basis=all(any(r.get('number')==h['number'] and r.get('score') is not None for r in run['readers']['ability']['rows']) for h in c['horses'])
 aggregate=run['editor_rankings']; oldhold='HOLD' in old['classification'] or old.get('editor_rankings_not_final',False)
 usable=basis and not oldhold and bool(run['editor_sources']) and len(aggregate)==n and all(x['score'] is not None for x in aggregate)
 rio=report('rio'); sign=report('arcana')
 if rio['reader_run_id'] in ids or sign['reader_run_id'] in ids:raise ValueError('duplicate ID')
 return dict(version=VERSION,run_id=uuid4().hex,classification='ARCHIVE_REPLAY_NOT_NEW_PREOFF_FORECAST',
  run_at=datetime.now(timezone.utc).isoformat(),race_id=c['race_id'],post_time=c['post_time'],archive_saved_at=s['saved_at'],
  archive_forecast_sha256=s['forecast_sha256'],common_card_sha256=s['active_card_sha256'],common_card_hash=before,
  roster_sha256=rhash,roster_source='GitHub prism/independent-forecasts prism/data/operations/character_roles_20261123.json blob 14221b7ce2b82b25ae8d127e50371c6d7f641816',
  teams=reps,reporter=dict(person='りお',person_id=roster['りお']['person_id'],report=rio),
  entertainment=dict(person='月詠紫苑',source_status='Separate entertainment column; legacy profile unresolved',report=sign,excluded_from_editor=True),
  editor=dict(person='篠宮律',person_id=roster['篠宮律']['person_id'],rankings=aggregate if usable else [],legacy_sources=run['editor_sources'],
   independent_humanlike_review='NOT_IMPLEMENTED',publication_status='DRAFT_LIMITED_EVIDENCE' if usable else 'HOLD_DISPLAY_CARD_ONLY',
   rank_matches_archive=aggregate==old['editor_rankings'],archive_includes_scratches=old.get('_cancelled_active_card_mismatch',False),review=dict(field_identity_checked=True,archive_sha_checked=True,visual_review='NOT_EXECUTED',official_publish=False)),
  field=[dict(number=h['number'],frame=h.get('frame'),name=h['name']) for h in c['horses']],
  shared_evidence=dict(jockey_pair_evidence=pairs,workout_status='NOT_LOADED',video_status='NOT_VIEWED'),
  missing=['full persona settings not verified','pedigree independent forecast','learning after results','editor dialogue/visual review','independent member forecasts','market probability calibration'],
  network_requests=0,tickets=[])
def main():
 p=argparse.ArgumentParser();p.add_argument('--snapshot-dir',required=True,type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--temporary',default='{}')
 a=p.parse_args();x=execute(a.snapshot_dir,json.loads(a.temporary))
 with a.out.open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,indent=2)
 print(x['race_id'],x['editor']['publication_status'],x['editor']['rank_matches_archive'])
if __name__=='__main__':main()
