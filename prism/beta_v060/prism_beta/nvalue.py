"""N-Value independent, offline model. Fixed hypothesis, not a proven betting edge.

Ability uses shared observations and never market data. Probabilities without a
chronologically validated calibration artifact are explicitly uncalibrated.
No automatic real wagering. Missing evidence is not measured as zero.
"""
from __future__ import annotations
from datetime import datetime, timezone
from math import exp, fsum, isfinite
from statistics import mean, pstdev
from uuid import uuid4
from .discipline import discipline
from .core import digest

METHOD = 'nvalue_scenario_v056'
SCENARIOS = ('slow', 'average', 'fast')


def finite(x):
    return type(x) in (int, float) and isfinite(x)


def dt(s):
    t = datetime.fromisoformat(s)
    if t.utcoffset() is None:
        raise ValueError('timezone required')
    return t


def softmax(scores, temp=1.0):
    if not finite(temp) or temp <= 0 or not scores or not all(finite(v) for v in scores.values()):
        raise ValueError('invalid score/temperature')
    peak = max(scores.values())
    w = {k: exp(max(-700.0, (v-peak)/temp)) for k,v in scores.items()}
    total = fsum(w.values())
    return {k: v/total for k,v in w.items()}


def power_calibrate(prob, temp):
    from math import log
    if any(not finite(v) or v <= 0 for v in prob.values()):
        raise ValueError('invalid probability')
    return softmax({k: log(v) for k,v in prob.items()}, temp)


def family(card):
    if card.get('model_family') == 'nar_dirt':
        if card['surface'] != 'dirt':
            raise ValueError('NAR dirt domain mismatch')
        return 'nar_dirt'
    if '-NAR-' in card['race_id'] or card.get('venue') in ('帯広','帯広ば') or 'ばんえい' in card.get('name',''):
        raise ValueError('unsupported local race family')
    if card['surface'] not in ('turf','dirt'):
        raise ValueError('unsupported surface')
    return 'jra_'+card['surface']


def z(values):
    vals = list(values.values())
    sd = pstdev(vals)
    if not sd:
        return dict.fromkeys(values, 0.0)
    mu = mean(vals)
    return {n: (v-mu)/sd for n,v in values.items()}


def clip(v, limit):
    return max(-limit, min(limit, v))


def eligible_history(row, card):
    return [r for r in row['history'] if discipline(r)=='flat' and r.get('surface')==card['surface']
            and r.get('finish') is not None and r['field_size']>1]


def relative_finish(r):
    return (r['field_size']-r['finish'])/(r['field_size']-1)


def review_observations(card, reviews, rows):
    """Explicit human/verified reviews only, not link-only video or fabricated observations.
    A positive correction denotes an adverse trip (extra effort), negative denotes benefit.
    Input values are bounded hypotheses in logit units, not observed seconds.
    """
    out = {r['number']: [] for r in rows}
    if reviews is None:
        return out
    if reviews.get('race_id')!=card['race_id'] or not isinstance(reviews.get('rows'),list):
        raise ValueError('video review race mismatch')
    hist = {r['number']: {(h['date'],h['venue'],h['race']):h for h in eligible_history(r,card)} for r in rows}
    seen = set()
    for v in reviews['rows']:
        n = v['number']; key = (v['date'],v['venue'],v['race'])
        if n not in hist or key not in hist[n] or (n,key) in seen:
            raise ValueError('video review history mismatch or duplicate')
        seen.add((n,key))
        at=dt(v['reviewed_at'])
        if not datetime.fromisoformat(v['date']).date() <= at.astimezone(dt(card['post_time']).tzinfo).date():
            raise ValueError('review precedes historical race')
        if at>=dt(card['post_time']) or at>datetime.now(timezone.utc):
            raise ValueError('video review outside pre-off window')
        if v.get('review_mode') not in ('HUMAN_REVIEWED','VERIFIED_ANALYSIS') or not isinstance(v.get('source'),str) or not v['source'].startswith('https://') or not str(v.get('observation','')).strip() or not str(v.get('observer','')).strip():
            raise ValueError('video review provenance required')
        lo,hi=v.get('start_seconds'),v.get('end_seconds')
        if not all(finite(x) for x in (lo,hi,v.get('trip_adjustment'))) or not 0<=lo<hi or not -1<=v['trip_adjustment']<=1:
            raise ValueError('invalid video interval/correction')
        out[n].append(dict(v))
    return out


def model(card, analysis, reviews=None, calibration=None):
    if discipline(card)!='flat':
        raise ValueError('flat only')
    fam=family(card)
    rows=analysis['rows']; nums=[r['number'] for r in rows]
    horses={h['number']:h for h in card['horses']}
    if len(nums)<2 or len(set(nums))!=len(nums) or set(nums)!=set(horses):
        raise ValueError('runner identity mismatch')
    rv=review_observations(card,reviews,rows)
    nr={r['number']:r for r in analysis.get('nar_metrics',[])}
    plain_evidence=None
    if fam=='nar_dirt':
        base={n:nr[n]['ability'] for n in nums if n in nr}
        base_method='NAR_class_finish_observed'  # permits unknown overseas surface only here
    elif all(finite(r.get('recent_rating_median')) for r in rows):
        base={r['number']:r['recent_rating_median'] for r in rows}
        base_method='observed_Rt_median'
    elif all(finite(r.get('speed_mean3')) for r in rows):
        base={r['number']:r['speed_mean3'] for r in rows}
        base_method='published_SP_mean3'
    else:
        # No numerical substitution between incompatible public indices.
        # Instead recompute EVERY horse on the same ordinal class-form scale.
        from .nvalue_plain import calc
        base,plain_evidence=calc(rows,card)
        base_method='JRA_ordinal_class_form_fallback'
        if base is None:
            known=sum(bool(x['same']) for x in plain_evidence.values())
            return dict(method=METHOD,family=fam,status='WAITING_COMPARABLE_ABILITY',
                        execution_id=uuid4().hex,common_input_hash=analysis['input_hash'],rows=[],market_status=analysis['market_snapshot']['status'],
                        reason='同馬場・既知JRAクラスの比較可能頭数が70%未満。欠損馬を除外して勝率を作らない。',known_ability_count=known,runner_count=len(rows),virtual_selection=None)
    if len(base)!=len(nums) or not all(finite(v) for v in base.values()):
        return dict(method=METHOD,family=fam,status='WAITING_COMPARABLE_ABILITY',execution_id=uuid4().hex,
                    common_input_hash=analysis['input_hash'],rows=[],reason='全頭に共通尺度の能力資料が不足。',market_status=analysis['market_snapshot']['status'],
                    known_ability_count=len(base),runner_count=len(rows),virtual_selection=None)
    base_z=z(base)
    measured_count=(sum(x['status']=='OBSERVED_SAME_SURFACE_CLASS_FORM' for x in plain_evidence.values()) if plain_evidence is not None else len(base))
    hist={r['number']:eligible_history(r,card) for r in rows}
    lookup={r['number']:r for r in rows}
    # Compare workout clocks only inside the common engine's matched groups.
    # This is a bounded reference, not a measured condition rating.
    workouts={}
    for group in analysis.get('observations',{}).get('workout_comparisons',[]):
        for w in group['horses']:
            workouts.setdefault(w['number'],[]).append((w['f4_delta'],w['f1_delta'],group['date'],group['course'],group['sample_count']))
    # Within-horse form and first/last recorded positions, not a measured start or speed.
    early={}; late={}; feature={}
    for n in nums:
        r=lookup[n]; h=horses[n]; runs=hist[n]
        valid=[p for p in runs[:3] if p.get('positions')]
        early[n]=mean(1-(p['positions'][0]-1)/(p['field_size']-1) for p in valid) if valid else None
        late[n]=mean((p['positions'][-1]-p['finish'])/(p['field_size']-1) for p in valid) if valid else None
        if fam=='nar_dirt':
            # This observed form signal is shared with the NAR reader, not JRA turf.
            distance_fit=nr[n]['course']
            fit_kind='NAR observed venue/distance record with shrinkage'
            fit_component=0.5*(distance_fit-0.3)
            fit_samples=nr[n]['starts']
        else:
            w=[(2 if p['venue']==card.get('venue') else 1)/(1+abs(p['distance']-card['distance'])/300) for p in runs]
            distance_fit=(1+fsum(a*relative_finish(p) for a,p in zip(w,runs)))/(2+fsum(w)) if w else None
            fit_kind='distance-weighted observed relative finish, two neutral prior starts'
            fit_component=0.5*(distance_fit-0.5) if distance_fit is not None else None
            fit_samples=len(runs)
        # A small recent-form trend, comparable to its own historical value only.
        if base_method=='observed_Rt_median':
            last=r.get('recent_rating_last')
            trend=clip((last-base[n])/12,0.35) if finite(last) else None
        elif base_method=='published_SP_mean3':
            trend=clip((r['speed_last']-base[n])/12,0.35) if finite(r.get('speed_last')) else None
        else:
            trend=None
        prior_weights=[p['weight'] for p in runs if finite(p.get('weight'))]
        weight_delta=h['weight']-mean(prior_weights) if prior_weights and finite(h.get('weight')) else None
        weight_component=clip(-0.035*weight_delta,0.14) if weight_delta is not None else None
        video_component=0.6*sum(v['trip_adjustment'] for v in rv[n])/(len(rv[n])+2) if rv[n] else None
        # Negative-only clock difference from a matched-group fastest. The group
        # itself is partial coverage, so cap the effect and retain all evidence.
        matched=workouts.get(n,[])
        workout_component=clip(-0.04*mean(0.25*v[0]+v[1] for v in matched),0.10) if matched else None
        components={'ability_z':0.85*clip(base_z[n],3.5),'recent_form':trend,
                    'distance_course':fit_component,'weight_change':weight_component,'reviewed_trip':video_component,
                    'matched_workout_clock':workout_component}
        ability=fsum(v for v in components.values() if v is not None)
        feature[n]={'number':n,'name':h['name'],'base_measurement':base[n],'base_method':base_method,
                    'components':components,'ability_score':ability,'history_count':len(runs),'distance_fit':distance_fit,'fit_kind':fit_kind,'fit_samples':fit_samples,
                    'weight_delta_kg':weight_delta,'early_position_proxy':early[n],'late_position_gain':late[n],
                    'position_samples':len(valid),'video_reviews':rv[n],'matched_workout_evidence':matched,
                    'class_form_evidence':plain_evidence[n] if plain_evidence is not None else None,
                    'missing_components':[k for k,v in components.items() if v is None]}
    count=sum(x is not None for x in early.values())
    front=sum(x is not None and x>=0.75 for x in early.values())
    if count/len(nums)<0.75:
        weights={'slow':1/3,'average':1/3,'fast':1/3}; weights_reason='insufficient position coverage: equal scenario weights'
    elif front>=4:
        weights={'slow':0.20,'average':0.30,'fast':0.50}; weights_reason='four or more historical forward-position proxies'
    elif front<=1:
        weights={'slow':0.50,'average':0.30,'fast':0.20}; weights_reason='one or fewer historical forward-position proxies'
    else:
        weights={'slow':0.30,'average':0.40,'fast':0.30}; weights_reason='two or three historical forward-position proxies'
    logits={s:{} for s in SCENARIOS}
    for n in nums:
        e=early[n]; l=late[n]
        pace={'slow':None if e is None else 0.45*(e-0.5),'average':0.0,
              'fast':None if e is None else -0.45*(e-0.5)+(0.30*l if l is not None else 0)}
        feature[n]['scenario_adjustments']=pace
        for s in SCENARIOS:
            logits[s][n]=feature[n]['ability_score']+(pace[s] if pace[s] is not None else 0)
    def mixture(temp):
        each={s:softmax(logits[s],temp) for s in SCENARIOS}
        return {n:fsum(weights[s]*each[s][n] for s in SCENARIOS) for n in nums},each
    p,scenario=mixture(1)
    ability_input_hash=digest({'method':METHOD,'family':fam,'feature_values':feature,'scenario_weights':weights})
    # Calibrator provenance and chronological scope are checked before use.
    calibrated=False; temp=1.0
    cal_reason='no accepted calibration'
    if calibration is not None:
        from .nvalue_calibration import verify_for_card
        verify_for_card(calibration,card,fam,base_method)
        temp=calibration['temperature'];calibrated=True
        cal_reason='time-separated temperature calibration accepted; not a guarantee'
    final=power_calibrate(p,temp) if calibrated else p
    # Sensitivity stress, NOT a confidence interval or empirically validated error bar.
    stress=[power_calibrate(scenario[s],max(0.15,temp*t)) for s in SCENARIOS for t in (0.8,1.0,1.2)]
    stress.extend([final])
    # For weak transfer/field prior, stress this specific horse's logit by ±0.7
    # or ±1.0 respectively. This is sensitivity, not an empirical interval.
    if plain_evidence is not None:
        for n,x in plain_evidence.items():
            if x['status']=='OBSERVED_SAME_SURFACE_CLASS_FORM':continue
            amount=.7 if x['status']=='CROSS_SURFACE_WEAK_PRIOR' else 1.0
            for sign in (-1,1):
                for s in SCENARIOS:
                    stressed=softmax({k:v+(sign*amount if k==n else 0) for k,v in logits[s].items()})
                    stress.append(power_calibrate(stressed,temp))
    market=analysis['market_snapshot']['status']=='COMPLETE' and all(finite(horses[n].get('odds')) and horses[n]['odds']>=1 for n in nums)
    if market:
        timestamps={dt(horses[n]['odds_observed_at']) for n in nums}
        sources={horses[n]['odds_source'] for n in nums}
        market=len(timestamps)==1 and len(sources)==1 and next(iter(timestamps))<=datetime.now(timezone.utc) and next(iter(timestamps))<dt(card['post_time'])
    overround=fsum(1/horses[n]['odds'] for n in nums) if market else None
    for n in nums:
        v=feature[n]; lo=min(x[n] for x in stress); hi=max(x[n] for x in stress)
        odds=horses[n]['odds'] if market else None
        v.update(raw_win_share=p[n],scenario_raw_shares={s:scenario[s][n] for s in SCENARIOS},
                 calibrated_win_probability=final[n] if calibrated else None,
                 fair_odds_model=1/final[n],sensitivity_min=lo,sensitivity_max=hi,
                 market_odds=odds,market_normalized_share=(1/odds/overround if market else None),
                 break_even_probability=1/odds if market else None,
                 conditional_expected_return_ratio=final[n]*odds if market else None,
                 conditional_expected_net_ratio=final[n]*odds-1 if market else None,
                 stressed_return_ratio=lo*odds*0.9 if market else None)
    ordered=sorted(feature.values(), key=lambda x:(-x['raw_win_share'],x['number']))
    value_order=sorted(nums, key=lambda n:(-feature[n]['conditional_expected_return_ratio'],n)) if market else []
    # No theoretical output is purchase advice: any optional virtual test must be calibrated.
    coverage=sum(bool(rv[n]) for n in nums)
    candidate=None
    if calibrated and market and count==len(nums) and coverage==len(nums) and measured_count==len(nums):
        robust=[n for n in value_order if feature[n]['stressed_return_ratio']>1.10]
        candidate=robust[0] if robust else None
    return dict(method=METHOD,family=fam,status='CALIBRATED_MODEL' if calibrated else 'MODEL_UNCALIBRATED',
                execution_id=uuid4().hex,common_input_hash=analysis['input_hash'],ability_input_hash=ability_input_hash,review_input_hash=digest(reviews) if reviews else None,
                runner_count=len(nums),known_ability_count=measured_count,base_method=base_method,rows=ordered,
                class_form_coverage=(dict(observed_same_surface=measured_count,weak_transfer=sum(v['status']=='CROSS_SURFACE_WEAK_PRIOR' for v in plain_evidence.values()),prior_only=sum(v['status']=='FIELD_PRIOR_ONLY_NO_COMPARABLE_RUN' for v in plain_evidence.values())) if plain_evidence is not None else None),
                model_probability_status='TIME_SPLIT_CALIBRATED' if calibrated else 'UNCALIBRATED_HYPOTHESIS',
                calibration_reason=cal_reason,temperature=temp,scenario_weights=weights,scenario_weights_reason=weights_reason,
                position_coverage=count,video_review_coverage=coverage,market_status='COMPLETE' if market else 'WAITING_MARKET',
                market_observed_at=(next(iter(timestamps)).isoformat() if market else None),market_overround=overround,
                theoretical_value_rank=value_order,virtual_selection=candidate,
                reason='能力と展開を独自計算。未校正のため仮想購入は見送り。' if not calibrated else '時系列検証済み温度校正。見送り条件は別判定。',
                limits=['未取得の項目は寄与しないが観測値ゼロとして保存しない。','映像リンクだけでは解析扱いしない。補正は明示的なレビュー入力に限定。','調教時計は同条件グループ内のみ微小補正。負荷・追い切り意図は未評価。',
                        '展開係数・距離係数・斤量係数は未学習の仮説。最初の通過順位は発馬や速度の測定値ではない。',
                        '感度範囲はシナリオ・温度・移行事前値による試験値で信頼区間ではない。購入判断・回収率を保証しない。','平場代替は未学習のJRAクラス序列と相対着順を使用。地方戦との換算なし。芝・ダート移行は弱い事前値に限定。',
                        'オッズは能力推定に不使用。市場なしでも全頭の能力・確率試算を保持する。'])
