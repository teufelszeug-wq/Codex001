"""Shared observed features and evidence-based previews. No imputed video or odds."""
from collections import defaultdict
from statistics import mean
from .discipline import discipline


def build(rows):
    # Compare raw final 3F only within the identical observed race (not across courses).
    events=defaultdict(list)
    for row in rows:
        for h in row['history']:
            if discipline(h)=='flat' and h.get('finish') is not None and h.get('agari') is not None:
                key=(h['date'],h['venue'],h['race'],h['surface'],h['distance'],h['field_size'])
                events[key].append((row['number'],h['agari']))
    comparisons=defaultdict(list)
    for key, observations in sorted(events.items()):
        if len(observations)<2: continue
        fastest=min(t for _,t in observations)
        for n,t in observations:
            comparisons[n].append({'date':key[0],'venue':key[1],'race':key[2],'distance':key[4],
                'agari_seconds':t,'delta_to_fastest_observed':round(t-fastest,3),
                'observed_rivals':len(observations),'field_size':key[5]})
    result=[]
    for r in rows:
        runs=[h for h in r['history'] if discipline(h)=='flat' and h.get('finish') is not None]
        finishes=[(h['field_size']-h['finish'])/(h['field_size']-1) for h in runs if h['field_size']>1]
        starts=[(h['positions'][0]-1)/(h['field_size']-1) for h in runs if h.get('positions') and h['field_size']>1]
        result.append({'number':r['number'],'name':r['name'],'observed_runs':len(runs),
            'relative_finish_mean':round(mean(finishes),4) if finishes else None,
            'first_recorded_position_fraction':round(mean(starts),4) if starts else None,
            'same_race_agari_comparisons':comparisons[r['number']],
            'sources':sorted({h['source'] for h in runs}),
            'missing':[k for k in ('video_ability','workout_index','agari_index','odds') if r[k] is None]})
    return {'horses':result,'paired_event_count':sum(len(v)>=2 for v in events.values()),
            'limitations':['同一レース内の取得済み出走馬のみ比較。全出走馬中の最速とは限らない。',
            '通過順位は最初に記録された地点。スタート反応や脚質を直接測定した値ではない。',
            '相対着順は取得済み過去走の記述統計。クラス・馬場・斤量補正や能力推定ではない。']}


def previews(analysis, forecasts):
    fs={f['id']:f for f in forecasts}
    rows=analysis['rows']; ev=analysis['evidence']['horses']; obs=analysis.get('observations',{})
    raw={x['number']:x for x in obs.get('horses',[])}
    # These are intermediate reading materials, never substituted for final forecasts.
    return {
        'nvalue':{'stage':'ABILITY_REVIEW_PREPARATION','final_status':fs['nvalue']['status'],
                  'ability_reference':fs['ability'].get('ranking',[]),
                  'observations':[{'number':r['number'],'name':r['name'],'observed_runs':r['history_count'],
                    'recent_margin_mean':r['recent_margin_mean'],'late_position_gain':r['late_position_gain'],
                    'video_ability':r['video_ability'], 'exact_distance_runs':raw.get(r['number'],{}).get('exact_distance_runs',[])} for r in rows],
                  'note':'共通指数による回顧候補と観測事実のみ。映像・不利補正・勝率校正・期待値を実装したN-Valueの最終予想ではない。'},
        'agari':{'stage':'SECTIONAL_REVIEW_PREPARATION','final_status':fs['agari']['status'],
                 'observations':[{'number':r['number'],'name':r['name'],'recent_agari_mean':r['recent_agari_mean'],
                    'sample_count':r['observed_agari_count'],'same_race_comparisons':e['same_race_agari_comparisons']} for r,e in zip(rows,ev)],
                 'note':'上がり3Fと同一レース内の部分比較。区間ラップ・加速力・持続力を推定したアガ理論ではない。'},
        'condition':{'stage':'CONDITION_REVIEW_PREPARATION','final_status':fs['condition']['status'],
                     'observations':[{'number':r['number'],'name':r['name'],'days_since_latest_observed':r['days_since_latest_observed'],
                        'workout_index':r['workout_index'],'video_ability':r['video_ability'], 'workout':raw.get(r['number'],{}).get('workout')} for r in rows],
                     'workout_comparisons':obs.get('workout_comparisons',[]), 'video_refs':obs.get('race_video_refs',[]),
                     'note':'最新取得走からの経過日数は実際の休養期間を保証しない。状態の良否は判定しない。'}}
