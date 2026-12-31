"""Shared factual observations, not handicap ratings or claimed video interpretation."""
from collections import defaultdict
from datetime import date, datetime
from math import isfinite
from statistics import mean
from .discipline import discipline


def validate_observations(h,post):
    if 'pedigree' in h:
        p=h['pedigree']
        for k in ('sire','dam','damsire','source'):
            if k=='damsire' and p.get(k) is None and h.get('identity_match')=='NO_MATCH_OR_AMBIGUOUS': continue
            if not isinstance(p.get(k),str) or not p[k].strip(): raise ValueError('血統の欠損: '+k)
    if 'workout' in h:
        w=h['workout']
        for k in ('source','course','stage'):
            if not isinstance(w.get(k),str) or not w[k].strip(): raise ValueError('調教の欠損: '+k)
        if w.get('date') and date.fromisoformat(w['date'])>post.date(): raise ValueError('対象レース後の調教')
        if w.get('date')==str(post.date()): raise ValueError('当日調教の時刻未確認')
        for k in ('f4','f1'):
            v=w.get(k)
            if type(v) not in (int,float) or not isfinite(v) or not (8<=v<=90): raise ValueError('調教時計不正: '+k)
        if w['f4']<=w['f1']: raise ValueError('累積調教時計不正')
    validate_video_refs(h.get('video_refs',[]))

def validate_video_refs(refs):
    for v in refs:
        if v.get('status')!='LINK_ONLY' or not v.get('url','').startswith(('https://','http://')) or not v.get('source') or v.get('horses_confirmed'):
            raise ValueError('動画観測は未視聴リンクのみ。個体確認を主張しない')


def build_observations(card,rows):
    groups=defaultdict(list)
    observed=[]
    for h,r in zip(card['horses'],rows):
        w=h.get('workout'); p=h.get('pedigree')
        if w and w.get('date') and w.get('going') and w.get('effort'):
            # Even these are merely comparisons, not corrected for training intent/position.
            key=(w['date'],w['course'],w['going'],w['effort'])
            groups[key].append((h['number'],w['f4'],w['f1']))
        same=[x for x in r['history'] if discipline(x)=='flat' and x.get('finish') is not None and x['surface']==card['surface'] and x['distance']==card['distance']]
        observed.append({'number':h['number'],'name':h['name'],'pedigree':p,'workout':w,
                         'exact_distance_runs':same,
                         'video_refs':h.get('video_refs',[]),
                         'observed_long_distance_runs':r['long_distance_count']})
    comparisons=[]
    for key,vals in sorted(groups.items()):
        if len(vals)<2: continue
        best4=min(x[1] for x in vals); best1=min(x[2] for x in vals)
        comparisons.append({'date':key[0],'course':key[1],'going':key[2],'effort':key[3],
             'sample_count':len(vals),'horses':[{'number':n,'f4_delta':round(f4-best4,2),'f1_delta':round(f1-best1,2)} for n,f4,f1 in vals]})
    return {'horses':observed,'pedigree_count':sum(x['pedigree'] is not None for x in observed),
            'workout_count':sum(x['workout'] is not None for x in observed),
            'exact_distance_horses':sum(bool(x['exact_distance_runs']) for x in observed),
            'workout_comparisons':comparisons,'race_video_refs':card.get('video_refs',[]),
            'limitations':['調教時計比較は同日・同調教場所・同コース・同馬場・同脚色の取得済み馬のみ。負荷・調教意図・走路位置の補正なし。',
                '過去走は部分収集。未観測の距離経験を未経験とはみなさない。','血統から適性を推定するモデルは未校正。映像リンクは視聴・解析済みではない。']}
