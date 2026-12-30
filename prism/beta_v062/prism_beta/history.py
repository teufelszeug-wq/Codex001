"""Shared race-history observations; one import, multiple consumers."""
from datetime import date, datetime
from statistics import mean, median
from math import isfinite
from .discipline import discipline

def validate_history(h,post):
    seen=set()
    for r in h.get('past_runs',[]):
        d=date.fromisoformat(r['date'])
        if d>=post.date(): raise ValueError('過去走の日付が対象レース以後')
        key=(r['date'],r['venue'],r['race'])
        if key in seen: raise ValueError('過去走重複')
        seen.add(key)
        if not r.get('source'): raise ValueError('過去走の出典なし')
        for k in ('distance','field_size'):
            if type(r[k]) is not int or r[k]<=0: raise ValueError(f'過去走 {k} 不正')
        if r.get('finish') is None:
            if r.get('status') not in ('DNF','中止','失格'): raise ValueError('非完走の明示状態必須')
            if r.get('time') is not None or r.get('agari') is not None or r.get('average_1f') is not None:
                raise ValueError('非完走行の時計は未取得にする')
        elif type(r['finish']) is not int or not 1<=r['finish']<=r['field_size']:
            raise ValueError('着順不正')
        for k in ('agari','margin'):
            v=r.get(k)
            if v is not None and (type(v) not in (int,float) or not isfinite(v)): raise ValueError(f'過去走 {k} 不正')
        if r.get('agari') is not None and not 25<=r['agari']<=60: raise ValueError('平地上がり3Fの範囲外')
        for p in r.get('positions',[]):
            if type(p) is not int or not 1<=p<=r['field_size']: raise ValueError('通過順位不正')

def features(h,card):
    runs=sorted(h.get('past_runs',[]),key=lambda r:r['date'],reverse=True)
    # Descriptive metrics, not distance-adjusted ability or genuine sectional measurements.
    same_starts=[r for r in runs if discipline(r)=='flat' and r.get('surface')==card['surface']]
    same=[r for r in same_starts if r.get('finish') is not None]
    long=[r for r in same if r['distance']>=card['distance']-400]
    last3=same[:3]
    ag=[r['agari'] for r in last3 if r.get('agari') is not None]
    margins=[r['margin'] for r in last3 if r.get('margin') is not None]
    gains=[(r['positions'][-1]-r['finish'])/max(1,r['field_size']-1) for r in last3 if r.get('positions')]
    ratings=[r['race_rating'] for r in same if type(r.get('race_rating')) is int and r['race_rating']>0]
    return {'recent_rating_median':median(ratings) if ratings else None,
            'recent_rating_last':ratings[0] if ratings else None,
            'observed_rating_max':max(ratings) if ratings else None,
            'rating_sample_count':len(ratings),
            'history_count':len(runs),'same_surface_count':len(same),'observed_flat_same_surface_starts':len(same_starts),'long_distance_count':len(long) if runs else None,
            'long_distance_top3':sum(r['finish']<=3 for r in long)/len(long) if long else None,
            'observed_agari_count':len(ag),'recent_agari_mean':mean(ag) if ag else None,'recent_margin_mean':mean(margins) if margins else None,
            'late_position_gain':mean(gains) if gains else None,
            'days_since_latest_flat_same_surface':(datetime.fromisoformat(card['post_time']).date()-date.fromisoformat(same_starts[0]['date'])).days if same_starts else None,
            'days_since_latest_observed':(datetime.fromisoformat(card['post_time']).date()-date.fromisoformat(runs[0]['date'])).days if runs else None,
            'history':runs}
