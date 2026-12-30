"""Independently executable local rule readers; no external AI API.
All readers consume the same immutable shared input; no other reader outputs.
"""
import sys,json,math,hashlib
from pathlib import Path
from statistics import mean,median
from datetime import datetime,timezone,date
from uuid import uuid4
R=Path(__file__).resolve().parent;B=R
sys.path.insert(0,str(B))
from prism_beta.core import digest,arcana
from prism_beta.nar import grade
from prism_beta.nvalue import model
NAMES={'ability':'堂前岳','course':'宮坂直矩','rio':'りお','nvalue':'御影透','agari':'高梨慧','condition':'佐伯恒一','arcana':'月詠紫苑（仮）'}
def rel(r):return (r['field_size']-r['finish'])/max(1,r['field_size']-1)
def rsort(rows):return sorted(rows,key=lambda r:(-r['score'],r['number']))
def dirt_runs(h):return sorted([r for r in h['past_runs'] if r['surface']=='dirt' and r.get('finish') is not None],key=lambda r:r['date'],reverse=True)
def mk(h,**kw):return dict(number=h['number'],name=h['name'],**kw)
def ability(c):
 result=[]
 for h in c['card']['horses']:
  hist=dirt_runs(h);vals=[grade(r['race'])*(.25+.75*rel(r)) for r in hist]
  assert vals
  s=.60*mean(vals)+.40*median(vals[:3])
  result.append(mk(h,score=s,components=dict(grade_relative_finish_mean=mean(vals),latest3_median=median(vals[:3]),runs=len(vals),annual_peak_rating_context=h.get('pre_rating')),reason='格別相対着順の平均と直近3走中央値。年度最高Rtは別資料で欠損馬に0を入れない。'))
 return dict(method='class_relative_finish_robust_median_v058',status='FULL_FIELD_LOCAL_RULE_UNCALIBRATED',rows=result,ranking=rsort(result))
def course(c):
 from prism_beta.core import shrunk_top3
 result=[];xp={r['number']:r for r in c['expanded_history']['rows']}
 for h in c['card']['horses']:
  base=.45*shrunk_top3(h['course'])+.55*shrunk_top3(h['distance_record'])
  same=[r for r in xp[h['number']]['prior_official_history'] if r['venue']==c['card']['venue'] and r['surface']==c['card']['surface'] and r['distance']==c['card']['distance'] and r['finish'] is not None]
  record=[sum(r['finish']==n for r in same) for n in (1,2,3)]+[sum(r['finish']>3 for r in same)]
  exact=shrunk_top3(record) if same else None
  # Limited independent course view; never treat no captured record as zero ability.
  score=.75*base+.25*exact if exact is not None else base
  result.append(mk(h,score=score,components=dict(venue_starts=sum(h['course']),distance_starts=sum(h['distance_record']),official_exact_observed=len(same),exact_top3=sum(record[:3]),exact_shrunk=exact,card_record_fit=base),reason='場と距離の縮約3着内率を軸に、公式原本の大井2000m同条件を別証拠として補助。重複軸のため寄与を制限、未観測の0と未経験を区別する。'))
 return dict(method='course_distance_exact_observation_shrink_v058',status='FULL_FIELD_LOCAL_RULE_UNCALIBRATED',rows=result,ranking=rsort(result))
def rio(c):
 result=[];xp={r['number']:r for r in c['expanded_history']['rows']}
 for h in c['card']['horses']:
  runs=dirt_runs(h);vals=[rel(r) for r in runs];assert vals
  recent=mean(vals[:3]);allmean=mean(vals);improve=recent-mean(vals[3:]) if len(vals)>3 else None
  top3=sum(r['finish']<=3 for r in runs)/len(runs)
  score=.50*recent+.30*allmean+.20*top3
  ext=xp[h['number']]
  result.append(mk(h,score=score,components=dict(recent3_relative=recent,all_observed_relative=allmean,top3_rate=top3,change=improve,runs=len(runs),expanded_source_rows=len(ext['prior_official_history'])),reason='近況の安定感と着順の変化を評価する記者の別仮説。格・市場ではなく一貫性を重視。相手強化・状態は質問として残す。',questions=['相手の格が変わっても直近の安定感が通用するか。','過去資料の不足を他の担当の検討で補えるか。']))
 return dict(method='rio_recent_consistency_v058',status='FULL_FIELD_LOCAL_RULE_UNCALIBRATED',rows=result,ranking=rsort(result),learning_status='SAVED_DAILY_OBSERVATIONS_ONLY_NO_DIRT_MODEL_RETRAINING')
def nvalue(c):
 new=model(c['card'],c['analysis']);old=model(c['baseline_control_card'],c['baseline_control_analysis'])
 assert len(new['rows'])==len(old['rows'])==15 and abs(sum(x['raw_win_share'] for x in new['rows'])-1)<1e-8
 oldby={h['number']:h for h in old['rows']};rows=[]
 for x in new['rows']:
  r=copy_row=dict(x)
  r.update(score=x['raw_win_share'],baseline_raw_win_share=oldby[x['number']]['raw_win_share'],delta_raw_share=x['raw_win_share']-oldby[x['number']]['raw_win_share'])
  rows.append(r)
 return dict(method=new['method']+'_separate_process',status=new['status'],rows=sorted(rows,key=lambda x:x['number']),ranking=rsort(rows),model=new,market_status=new['market_status'],baseline_control=dict(ability_input_hash=old['ability_input_hash'],model_probability_status=old['model_probability_status'],note='同一原本、海外馬場・場名の公式照合のみ補充。市場なし。年度Rtは文脈でありNAR基準置換なし。'))
def pct(rank,n):
 assert n>1 and 1<=rank<=n;return (n-rank)/(n-1)
def weighted(v,day):
 w=[.5**((date.fromisoformat(day)-date.fromisoformat(x['date'])).days/180) for x in v]
 return sum(a*x['percentile'] for a,x in zip(w,v))/sum(w)
def agari(c):
 result=[];cut=c['card']['post_time'][:10]
 for h in c['sectional_evidence']['rows']:
  races=[]
  for r in h['rows']:
   if r['older_domestic']:continue
   others=[x['agari'] for x in r['comparators']]
   if len(others)<3:continue
   rank=1+sum(x<r['agari'] for x in others)+.5*(sum(x==r['agari'] for x in others)-1)
   races.append(dict(date=r['date'],provider=r['provider'],metric='DOMESTIC_600M_TIME_RANK',rank=rank,field=len(others),percentile=pct(rank,len(others)),source=r['source']))
  if h['number']==11:
   for kr in c['foreign_other_horses']['kra_sectionals']:
    assert kr['number']==11 and kr['date']<cut
    a=kr['last_600m'];vals=[y['last_600m'] for y in kr['comparators']]
    rank=1+sum(x<a for x in vals)+.5*(sum(x==a for x in vals)-1)
    races.append(dict(date=kr['date'],provider='KRA',metric='KOREA_OFFICIAL_INDIVIDUAL_600M_TIME_RANK',rank=rank,field=len(vals),percentile=pct(rank,len(vals)),source=kr['source']))
  if h['number']==5:
   for day,r in c['foreign_sectionals']['records'].items():
    if r['metric']=='AVERAGE_FINAL_2F_SPEED':
     rank=r['late_speed_rank'];n=r['field_size']
     # International final-2F speed relative rank; not a synthesized domestic 3F time.
     races.append(dict(date=day,metric='TPD_FINAL_2F_AVERAGE_SPEED_RANK',rank=rank,field=n,percentile=pct(rank,n),source=r['source']))
    elif r['metric'].startswith('TWO_INDIVIDUAL'):
     ranks=r['reported_individual_split_ranks'];n=r['field_size']
     races.append(dict(date=day,metric='TPD_MEAN_OF_TWO_INDIVIDUAL_FURLONG_RANK_PERCENTILES',ranks=ranks,field=n,percentile=mean(pct(k,n) for k in ranks),source=r['source']))
  assert races,(h['number'],h['name'])
  score=weighted(races,cut)
  result.append(mk(h,score=score,components=races,comparison_family='FOREIGN_SECTIONAL_RELATIVE_PROXY' if h['number']==5 else 'DOMESTIC_PLUS_KOREA_600M_RELATIVE_RANK' if h['number']==11 else 'DOMESTIC_600M_RELATIVE_RANK',reference_count=len(races),reason='同じ過去レース内の相対終盤順位を180日半減重みで参照。海外の2F等代理指標は別種として明記し、3F秒へ逆算せず混合比較は感度試験。'))
 domestic=rsort([x for x in result if x['number']!=5])
 return dict(method='late_relative_rank_mixed_window_sensitivity_v058',status='FULL_FIELD_REFERENCE_MIXED_WINDOW_UNCALIBRATED',rows=result,ranking=rsort(result),domestic_only=domestic,mixing_not_validated=True)
def condition(c):
 result=[]
 for h in c['condition_evidence']['entries']:
  demo=[];latest=max(h['sessions'],key=lambda x:x['date']) if h['sessions'] else None
  for s in h['sessions']:
   series={}
   if s['f5'] is not None and s['f3'] is not None:
    series['prior_section_minus_final_avg_seconds_per_furlong']=round((s['f5']-s['f3'])/2-s['f3']/3,3)
   if s['f3'] is not None and s['f1'] is not None:
    series['prior_two_minus_final_furlong_seconds']=round((s['f3']-s['f1'])/2-s['f1'],3)
   demo.append(dict(date=s['date'],course=s['course'],going=s['going'],effort=s['effort'],series=series))
  d=(date.fromisoformat(c['card']['post_time'][:10])-date.fromisoformat(h['last_race_date'])).days
  if latest:
   positive=any(x>0 for t in demo for x in t['series'].values())
   verdict='終い加速の時計材料あり。調教場所・脚色によるため仕上がり点に直結させない。' if positive else '計時は確認したが終い加速を断定できる区間値なし。'
   if len(demo)>1:verdict+='複数回の調教を確認。'
  else:
   verdict='今回時計不明。前走間隔を材料とし、時計欠損のみで状態を減点しない。'
  matched=[g for g in c['condition_evidence']['matched_workout_groups'] if h['number'] in g['numbers']]
  result.append(mk(h,score=None,verdict=verdict,days_since_race=d,workout_evidence=latest,observations=demo,matched_group=matched,gap=h['gap'],external_report_only=h['external_report'],status='OBSERVED_WORKOUT_PROVISIONAL' if latest else 'INTERVAL_ONLY_PROVISIONAL',video_status='NOT_WATCHED'))
 return dict(method='condition_clock_interval_separate_evidence_v058',status='ALL_HEAD_QUALITATIVE_VIEWS_NO_COMMON_CALIBRATED_SCORE',rows=result,ranking=[],reason='異条件の時計を同一尺度へ混ぜない。全頭所見を先に発行し、パドック/馬体重・映像で更新。')
def signs(c):
 f=arcana(c['card'],c['analysis']);picked={x['number'] for x in f.get('picks',[])}
 return dict(method=f['method'],status=f['status'],rows=[mk(h,score=None,matched=h['number'] in picked) for h in c['card']['horses']],ranking=[],symbolic_picks=f.get('picks',[]),included_in_editor=False,reason=f['reason'])
F={'ability':ability,'course':course,'rio':rio,'nvalue':nvalue,'agari':agari,'condition':condition,'arcana':signs}
if __name__=='__main__':
 name=sys.argv[1];p=Path(sys.argv[2]);out=Path(sys.argv[3]);b=p.read_bytes();c=json.loads(b);frozen=digest(c);start=datetime.now(timezone.utc);assert start<datetime.fromisoformat(c['card']['post_time'])
 obj=F[name](c);assert digest(c)==frozen and p.read_bytes()==b
 exp=[(h['number'],h['name']) for h in c['card']['horses']];assert [(h['number'],h['name']) for h in obj['rows']]==exp
 obj.update(reader=name,name=NAMES[name],run_id=uuid4().hex,common_input_hash=frozen,common_file_sha256=hashlib.sha256(b).hexdigest(),started_at=start.isoformat(),completed_at=datetime.now(timezone.utc).isoformat(),classification='INDEPENDENT_LOCAL_RULE_PROCESS_PROVISIONAL_NOT_INDEPENDENT_LLM')
 with out.open('x',encoding='utf8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
 print(name,obj['status'],len(obj['rows']),obj.get('ranking',[{}])[0]['name'] if obj.get('ranking') else 'no_rank')
