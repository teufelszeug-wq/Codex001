"""Offline chronological temperature calibration. Fit only frozen before-off records.
No calibration is asserted when sample count or holdout gates fail.
"""
from __future__ import annotations
from math import log, fsum, isfinite
from datetime import datetime, timezone
from statistics import mean
from pathlib import Path
import json, argparse
from .core import digest
from .nvalue import METHOD, dt, power_calibrate

MIN_TRAIN=40
MIN_HOLDOUT=20
GRID=(0.55,0.7,0.85,1.0,1.2,1.45,1.75,2.1,2.5,3.0)


def make_sample(report,result):
    return _make_sample(report,result,None,None)


def make_replay_sample(report,result,frozen_report,card):
    """Historically reconstructed model output, not a prospective prediction.
    Only an archived pre-off original with the exact same input hash is accepted.
    """
    return _make_sample(report,result,frozen_report,card)


def _make_sample(report,result,frozen_report,card):
    r=report['race']; m=report.get('nvalue_model',{})
    if m.get('method')!=METHOD or m.get('status') not in ('MODEL_UNCALIBRATED','CALIBRATED_MODEL') or not m.get('rows'):
        raise ValueError('not a frozen N-Value pre-off original')
    if result.get('status')!='FINAL' or result.get('race_id')!=r['race_id'] or len(result.get('winners',[]))!=1 or result.get('refund_numbers'):
        raise ValueError('result mismatch, dead heat or field changed')
    replay = frozen_report is not None
    if replay:
        if report.get('edition')!='REPLAY' or frozen_report.get('edition')!='PRE_START_BETA':
            raise ValueError('replay evidence requires separately archived pre-off original')
        if report['nvalue_model'].get('review_input_hash') is not None:
            raise ValueError('replay cannot add new review evidence to frozen original')
        if frozen_report['race']['race_id']!=r['race_id'] or frozen_report['race']['post_time']!=r['post_time']:
            raise ValueError('frozen original race mismatch')
        if not card or digest(card)!=report['analysis']['input_hash'] or digest(card)!=frozen_report['analysis']['input_hash']:
            raise ValueError('frozen input digest mismatch')
        forecast_time=frozen_report['created_at']
        if dt(report['created_at'])<dt(r['post_time']):
            raise ValueError('replay timestamp mismatch')
    else:
        if report.get('edition')!='PRE_START_BETA':
            raise ValueError('not a frozen pre-off original')
        forecast_time=report['created_at']
    if dt(forecast_time)>=dt(r['post_time']) or dt(result['observed_at'])<dt(r['post_time']):
        raise ValueError('non-preoff inputs or invalid result timestamp')
    actual={x['number']:x['name'] for x in result.get('results',[])}
    expected={x['number']:x['name'] for x in m['rows']}
    if (not actual or len(actual)!=len(result['results']) or actual!=expected or
        not str(result.get('source','')).startswith('https://') or
        [x['number'] for x in result['results'] if x.get('finish')==1]!=result['winners']):
        raise ValueError('full official result identity and source required')
    return {'race_id':r['race_id'],'family':m['family'],'base_method':m['base_method'],'method':METHOD,'post_time':r['post_time'],
            'forecast_time':forecast_time,'record_kind':'POINT_IN_TIME_REPLAY' if replay else 'PROSPECTIVE',
            'replay_generated_at':report['created_at'] if replay else None,
            'frozen_input_report_digest':digest(frozen_report) if replay else None,
            'result_time':result['observed_at'],'winner':str(result['winners'][0]),
            'prob':{str(x['number']):x['raw_win_share'] for x in m['rows']},'forecast_digest':digest(report),
            'result_digest':digest(result),'source':result['source']}


def validate_sample(s):
    if s.get('method')!=METHOD or s.get('family') not in ('jra_turf','jra_dirt','nar_dirt') or not s.get('race_id') or not s.get('base_method'):
        raise ValueError('wrong method/family')
    if not dt(s['forecast_time'])<dt(s['post_time'])<=dt(s['result_time']) or dt(s['result_time'])>datetime.now(timezone.utc):
        raise ValueError('temporal leakage')
    if s.get('record_kind') not in ('PROSPECTIVE','POINT_IN_TIME_REPLAY'):
        raise ValueError('unknown observation class')
    if s['record_kind']=='POINT_IN_TIME_REPLAY' and (not s.get('frozen_input_report_digest') or dt(s['replay_generated_at'])<dt(s['post_time'])):
        raise ValueError('replay provenance missing')
    p=s['prob']
    if len(p)<2 or s['winner'] not in p or not all(type(x) in (int,float) and isfinite(x) and 0<x<1 for x in p.values()) or abs(fsum(p.values())-1)>1e-8:
        raise ValueError('invalid probability vector/winner')
    if not all(isinstance(s.get(k),str) and len(s[k])==64 and all(c in '0123456789abcdef' for c in s[k]) for k in ('forecast_digest','result_digest')) or not str(s.get('source','')).startswith('https://'):
        raise ValueError('source/digest missing')


def metrics(samples,temp):
    losses=[]; briers=[]
    for s in samples:
        p=power_calibrate(s['prob'],temp)
        losses.append(-log(p[s['winner']]))
        briers.append(fsum((v-(n==s['winner']))**2 for n,v in p.items()))
    return {'log_loss':mean(losses),'brier_multiclass_sum':mean(briers),'n':len(samples)}


def fit(samples,family,base_method=None):
    if not isinstance(samples,list):
        raise ValueError('sample list required')
    for s in samples: validate_sample(s)
    samples=[s for s in samples if s['family']==family]
    methods={s['base_method'] for s in samples}
    if base_method is None:
        if len(methods)>1:raise ValueError('mixed ability scales; specify base_method')
        base_method=next(iter(methods)) if methods else None
    samples=[s for s in samples if s['base_method']==base_method]
    if len({s['race_id'] for s in samples})!=len(samples):
        raise ValueError('duplicate race')
    samples=sorted(samples,key=lambda s:dt(s['post_time']))
    # Split on whole race dates; same day remains in one side.
    train=[];hold=[]
    for i in range(len(samples)-MIN_HOLDOUT,MIN_TRAIN-1,-1):
        if dt(samples[i-1]['post_time']).date()<dt(samples[i]['post_time']).date():
            x,y=samples[:i],samples[i:]
            if max(dt(s['result_time']) for s in x)<min(dt(s['forecast_time']) for s in y):
                train,hold=x,y;break
    base={'method':METHOD,'family':family,'base_method':base_method,'dataset_digest':digest(samples),'sample_count':len(samples),'sample_kind_counts':{kind:sum(s['record_kind']==kind for s in samples) for kind in ('PROSPECTIVE','POINT_IN_TIME_REPLAY')},'samples':samples}
    if not train or not hold:
        return {**base,'status':'INSUFFICIENT_TIME_SPLIT','reason':f'need >= {MIN_TRAIN} earlier training and >= {MIN_HOLDOUT} later holdout races with results available before holdout forecasts'}
    temp=min(GRID,key=lambda t:(metrics(train,t)['log_loss'],abs(t-1)))
    b=metrics(hold,1.0); v=metrics(hold,temp)
    accepted=v['log_loss']<=b['log_loss']+1e-12 and v['brier_multiclass_sum']<=b['brier_multiclass_sum']+1e-12
    return {**base,'status':'ACCEPTED_HOLDOUT' if accepted else 'REJECTED_HOLDOUT','temperature':temp,
            'train':metrics(train,temp),'holdout_baseline':b,'holdout_calibrated':v,
            'train_result_through':max(dt(s['result_time']) for s in train).isoformat(),
            'validation_result_through':max(dt(s['result_time']) for s in hold).isoformat(),
            'note':'Temperature calibration only; a chronological holdout gate, not a guaranteed betting edge. Historical replay and prospective counts are kept distinct.'}


def verify_for_card(artifact,card,family,base_method=None):
    # Recompute the artifact from its contents, not a self-asserted accepted flag.
    if base_method is not None and artifact.get('base_method')!=base_method:raise ValueError('calibration ability scale mismatch')
    rebuilt=fit(artifact['samples'],family,artifact.get('base_method'))
    if rebuilt!=artifact or rebuilt['status']!='ACCEPTED_HOLDOUT':
        raise ValueError('calibration artifact invalid or holdout gate failed')
    if dt(rebuilt['validation_result_through'])>=dt(card['post_time']):
        raise ValueError('calibration future leakage')
    # Date-specific time split cannot use the same race even if input timestamps differ.
    if card['race_id'] in {s['race_id'] for s in artifact['samples']}:
        raise ValueError('calibration includes target race')


def main():
    p=argparse.ArgumentParser(description='N-Value temporal calibration (offline)')
    p.add_argument('manifest',type=Path,help='JSON array of {report,result} file paths, relative to manifest')
    p.add_argument('--family',required=True,choices=['jra_turf','jra_dirt','nar_dirt'])
    p.add_argument('--base-method',help='separate model scales when manifest contains mixed cohorts')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    pairs=json.loads(a.manifest.read_text(encoding='utf8'))
    samples=[]
    def load(pair,k):return json.loads((a.manifest.parent / pair[k]).read_text(encoding='utf8'))
    for pair in pairs:
        report,result=load(pair,'report'),load(pair,'result')
        if 'frozen_report' in pair:
            samples.append(make_replay_sample(report,result,load(pair,'frozen_report'),load(pair,'input')))
        else:
            samples.append(make_sample(report,result))
    artifact=fit(samples,a.family,a.base_method)
    with a.out.open('x',encoding='utf8') as f:json.dump(artifact,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(artifact['status'],artifact['sample_count'])
if __name__=='__main__':main()
