"""Merge separately sourced observations without overwriting prior cards."""
import copy,json
from pathlib import Path
from .core import validate

def merge(card,overlay):
    if overlay['race_id']!=card['race_id']: raise ValueError('異なるレース')
    result=copy.deepcopy(card)
    bynum={h['number']:h for h in result['horses']}
    seen=set()
    for row in overlay['horses']:
        n=row['number']
        if n in seen or n not in bynum or row['name']!=bynum[n]['name']: raise ValueError('馬の照合失敗')
        seen.add(n)
        for k,v in row.items():
            if k in ('number','name'): continue
            if k not in ('past_runs','pedigree','workout','video_refs','odds','odds_observed_at','odds_source','agari_index','workout_index','video_ability'): raise ValueError('未対応の追加項目: '+k)
            if k=='past_runs' and k in bynum[n]:
                existing=bynum[n][k]
                if not v and existing: raise ValueError('空の過去走追加で削除はできない')
                known={(r['date'],r['venue'],r['race']):r for r in existing}
                incoming=set()
                for obs in v:
                    key=(obs['date'],obs['venue'],obs['race'])
                    if key in incoming: raise ValueError('追加過去走重複')
                    incoming.add(key)
                    if key in known:
                        if known[key]!=obs: raise ValueError('過去走観測の競合: '+str(key))
                    else: existing.append(copy.deepcopy(obs)); known[key]=obs
                existing.sort(key=lambda r:r['date'],reverse=True)
                continue
            if k in bynum[n] and bynum[n][k]!=v: raise ValueError('既存観測の上書きは禁止: '+k)
            if k=='odds':
                from datetime import datetime
                t=datetime.fromisoformat(row['odds_observed_at'])
                if t.utcoffset() is None or t>=datetime.fromisoformat(card['post_time']) or not row.get('odds_source'): raise ValueError('オッズ出典・時刻不正')
            bynum[n][k]=copy.deepcopy(v)
    if not overlay.get('sources'): raise ValueError('追加データ出典必須')
    result['sources']+=copy.deepcopy(overlay['sources'])
    if 'video_refs' in overlay:
        if 'video_refs' in result and result['video_refs']!=overlay['video_refs']: raise ValueError('動画登録の上書き禁止')
        result['video_refs']=copy.deepcopy(overlay['video_refs'])
    result['ingest']='base_card_plus_observations'
    validate(result)
    return result

def merge_file(base,addition,output):
    result=merge(json.loads(Path(base).read_text()),json.loads(Path(addition).read_text()))
    with Path(output).open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    return result
