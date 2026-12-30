from __future__ import annotations
import json, math, sqlite3, hashlib
from datetime import datetime, date, timezone
from pathlib import Path
from statistics import mean, pstdev
from uuid import uuid4
from .astronomy import astronomy, geography
from .history import validate_history, features
from .discipline import discipline
from .calendar import calendar_data
from .evidence import build, previews
from .observations import validate_observations, build_observations, validate_video_refs

VERSION='0.5.6'
ROSTER = {
    'editor': '篠宮律', 'rio': 'りお', 'nvalue': '御影透', 'agari': '高梨慧',
    'ability': '黒川統司', 'course': '宮坂直矩', 'condition': '三崎レイ', 'arcana': '月詠紫苑（仮）',
}

def load_card(path):
    card=json.loads(Path(path).read_text(encoding='utf-8'))
    validate(card)
    return card

def validate(card):
    hs=card['horses']; n=card['expected_count']
    if not isinstance(n,int) or n<2 or len(hs)!=n: raise ValueError('出走頭数不一致')
    # Separate active projection from the physical, numbered full card. Only
    # explicitly verified pre-off scratches may create holes; never renumber.
    if card.get('active_projection'):
        listed=card.get('listed_count'); excluded=card.get('official_cancelled_numbers')
        if type(listed) is not int or not isinstance(excluded,list) or not excluded or any(type(x) is not int or x<1 or x>listed for x in excluded) or len(set(excluded))!=len(excluded):
            raise ValueError('公式取消の根拠・馬番不正')
        if n!=listed-len(excluded) or sorted(h['number'] for h in hs)!=[i for i in range(1,listed+1) if i not in excluded]:
            raise ValueError('出走馬と公式取消の照合不一致')
        if not card.get('official_cancelled_source'):raise ValueError('公式取消の出典なし')
    elif sorted(h['number'] for h in hs)!=list(range(1,n+1)): raise ValueError('馬番欠損・重複')
    if len({h['name'] for h in hs})!=n or any(not h['name'].strip() for h in hs): raise ValueError('馬名欠損・重複')
    if not card.get('sources'): raise ValueError('出典必須')
    if datetime.fromisoformat(card['post_time']).utcoffset() is None: raise ValueError('発走時刻のタイムゾーン必須')
    validate_video_refs(card.get('video_refs',[]))
    for h in hs:
        validate_history(h,datetime.fromisoformat(card['post_time']))
        validate_observations(h,datetime.fromisoformat(card['post_time']))
        if not 1<=h['frame']<=8: raise ValueError('枠番不正')
        for k in ('speed_mean3','speed_last','odds','agari_index','workout_index','video_ability'):
            v=h.get(k)
            if v is not None and (not isinstance(v,(float,int)) or isinstance(v,bool) or not math.isfinite(v)): raise ValueError(f'不正な数値: {k}')
        if h.get('odds') is not None:
            if h['odds']<1: raise ValueError('オッズ不正')
            t=datetime.fromisoformat(h.get('odds_observed_at',''))
            if t.utcoffset() is None or t>=datetime.fromisoformat(card['post_time']) or not h.get('odds_source'): raise ValueError('オッズ出典・時刻不正')
        for k in ('career','course'):
            if k in h and (len(h[k])!=4 or any(not isinstance(v,int) or v<0 for v in h[k])): raise ValueError(f'成績不正: {k}')

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def shrunk_top3(record,prior=.30,strength=5):
    if record is None: return None
    # A known record of zero starts is distinct from unknown data.
    if not sum(record): return prior
    return (sum(record[:3])+prior*strength)/(sum(record)+strength)

def optional_analysis(fn, *args):
    # Optional modules must not block the basic forecast.
    try: return fn(*args)
    except Exception as exc: return {'status':'ERROR','reason':f'{type(exc).__name__}: {exc}'}

def analyze(card):
    """One pass over input; no invented observations; no winner probability claim."""
    validate(card)
    if discipline(card)!='flat': raise ValueError('障害または種別未確認は平地分析不可')
    rows=[]
    for h in card['horses']:
        a=h.get('speed_mean3'); b=h.get('speed_last')
        rows.append(dict(number=h['number'],frame=h['frame'],name=h['name'],jockey=h.get('jockey'),
            weight=h.get('weight'),pre_rating=h.get('pre_rating'),speed_mean3=a,speed_last=b,
            speed_change=b-a if a is not None and b is not None else None,
            career_top3=shrunk_top3(h.get('career')),course_top3=shrunk_top3(h.get('course')),
            course_starts=sum(h['course']) if 'course' in h else None,
            odds=h.get('odds'),agari_index=h.get('agari_index'),workout_index=h.get('workout_index'),
            video_ability=h.get('video_ability'), **features(h,card)))
    # Only simultaneous, sourced complete odds form a market comparison snapshot.
    times={datetime.fromisoformat(h['odds_observed_at']).astimezone(timezone.utc) for h in card['horses'] if h.get('odds') is not None}
    market_ready=all(r['odds'] is not None for r in rows) and len(times)==1
    for r in rows: r['market_strength']=-math.log(r['odds']) if market_ready else None
    return {'race_id':card['race_id'],'input_hash':digest(card),'rows':rows,
            'standardized_features':standardize(rows),
            'market_snapshot':{'status':'COMPLETE' if market_ready else 'INCOMPLETE_OR_ASYNCHRONOUS',
                'observed_at':next(iter(times)).isoformat() if market_ready else None},
            'coverage':{k:sum(r[k] is not None for r in rows) for k in rows[0] if k not in ('name','number','frame','history','history_count','same_surface_count','observed_agari_count')},
            'evidence':build(rows),
            'observations':build_observations(card,rows),
            'history_horses':sum(r['history_count']>0 for r in rows),'history_runs':sum(r['history_count'] for r in rows),
            'calendar':optional_analysis(calendar_data,card['post_time']),
            'astronomy':optional_analysis(astronomy,card['post_time']),'geography':optional_analysis(geography,card),
            'course_zero_starts':[r['number'] for r in rows if r['course_starts']==0],
            'warnings':['外部公開SP指数を初期入力に利用。PRISM独自能力指数ではない。','複勝内率は5走相当の事前分布で縮約した参考値。既知の未出走は事前平均0.30を使用（観測値ではない）。距離・クラス補正未実装。']}

def standardize(rows):
    """Compute full-field standardized numerical features once, for every policy."""
    columns={}
    for k in rows[0]:
        if k in ('number','frame'): continue
        vals=[r[k] for r in rows]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in vals): continue
        sd=pstdev(vals)
        if not sd: continue
        mu=mean(vals)
        columns[k]={'mean':mu,'sd':sd,'values':{str(r['number']):(v-mu)/sd for r,v in zip(rows,vals)}}
    return columns

def active_weights(columns,weights):
    return {k:w for k,w in weights.items() if k in columns and w!=0}

def ranked(rows, scores, weights=None, columns=None):
    columns=standardize(rows) if columns is None else columns
    active=active_weights(columns,weights or {})
    total=sum(abs(w) for w in active.values())
    return [{'number':r['number'],'name':r['name'],'score':round(scores[r['number']],4),
             'contributions':{k:round(w*columns[k]['values'][str(r['number'])]/total,4) for k,w in active.items()}}
            for r in sorted(rows,key=lambda r:(-scores[r['number']],r['number']))]

def score_policy(rows,weights,columns=None):
    """Use common standardized features, never impute missing observations."""
    columns=standardize(rows) if columns is None else columns
    active=active_weights(columns,weights)
    if not active: return None,[]
    total=sum(abs(w) for w in active.values())
    return {r['number']:sum(w*columns[k]['values'][str(r['number'])] for k,w in active.items())/total for r in rows},list(active)

def digital_root(n):
    n=abs(int(n)); return 0 if not n else 1+(n-1)%9

def arcana(card,analysis):
    rows=analysis['rows']
    # Explicit PRISM experimental symbolism, NOT historical Onmyodo or probability.
    day=datetime.fromisoformat(card['post_time']).date().isoformat()
    root=digital_root(int(day.replace('-','')))
    matches=[r for r in rows if digital_root(r['number'])==root]
    return {'id':'arcana','name':ROSTER['arcana'],'status':'EXPERIMENTAL_ENTERTAINMENT','method':'date_number_match_v1',
            'date_root':root,'picks':[{'number':r['number'],'name':r['name']} for r in matches],
            'reason':'開催日の数字を一桁に縮約し、同じ数字根の馬番を抽出する独自仮説。陰陽道の史実的規則ではない。',
            'astronomy_status':analysis['astronomy']['status'],'calendar':analysis['calendar'],
            'missing':(['天体暦'] if analysis['astronomy']['status']!='COMPUTED' else [])+(['日干支'] if analysis['calendar']['status']!='COMPUTED' else [])+['地相・方位','伝統占法','世相'],
            'included_in_editor':False}

def predict(card,analysis):
    if discipline(card)!='flat': raise ValueError('障害または種別未確認は平地予想不可')
    rows=analysis['rows']; out=[]; columns=analysis['standardized_features']
    specs={
        'ability':({'speed_mean3':.7,'speed_last':.3},[], '近3走平均重視の指数基準'),
        'course':({'course_top3':.65,'speed_mean3':.35},['course_top3'],'同競馬場の実績重視（距離適性は未実装）'),
        'rio':({'career_top3':.65,'speed_last':.35},['career_top3'],'通算好走傾向と直近指数の比較。取材・人格推論は未実装'),
        'nvalue':({'speed_mean3':.55,'video_ability':.45,'market_strength':-.20},['video_ability','odds','market_strength'],'映像能力と市場評価の乖離を調べる仮の基準。勝率・期待値の計算ではなく公開手法の実装未完。'),
        'agari':({'agari_index':1},['agari_index'],'上がり・ラップ入力が必要。アガ理論未実装'),
        'condition':({'workout_index':.6,'video_ability':.4},['workout_index','video_ability'],'調教と映像の入力が必要。状態推定未実装'),
    }
    for key,(weights,required,reason) in specs.items():
        method=key+('_baseline_v2' if key=='nvalue' else '_baseline_v1')
        if key=='ability' and not ({'speed_mean3','speed_last'} & columns.keys()) and 'recent_rating_median' in columns:
            weights={'recent_rating_median':.7,'pre_rating':.3}
            method='ability_observed_jra_rating_baseline_v1'
            reason='既存SP指数の代替ではなく観測済みレース別Rt中央値と取得済み年度PRの試作比較。欠損は補完しない。未校正。'
        missing=[k for k in required if any(r[k] is None for r in rows)]
        scores,used=score_policy(rows,weights,columns)
        status='WAITING_DATA' if missing or scores is None else 'RULE_BASELINE'
        out.append({'id':key,'name':ROSTER[key],'status':status,'method':method,'reason':reason,'features':used,'missing':missing,
                    'ranking':ranked(rows,scores,weights,columns) if status=='RULE_BASELINE' else []})
    # A distinct provisional editorial formula, not a renamed specialist ranking.
    editor_weights={'speed_mean3':.55,'speed_last':.25,'career_top3':.10,'course_top3':.10}
    editor_method='editor_baseline_v1'
    editor_reason='共通の全頭比較。未取得情報を補完せず、占術を混合しない。暫定順位であり校正勝率ではない。'
    if not ({'speed_mean3','speed_last'} & columns.keys()) and 'recent_rating_median' in columns:
        editor_weights={'recent_rating_median':.65,'recent_rating_last':.35}
        editor_method='editor_observed_jra_rating_baseline_v1'
        editor_reason='登録由来の統一単位の過去走Rt中央値と最新取得Rtを比較する試作式。出走確定後のみ。未校正。'
    scores,used=score_policy(rows,editor_weights,columns)
    out.insert(0,{'id':'editor','name':ROSTER['editor'],'status':'RULE_BASELINE' if scores else 'WAITING_DATA','method':editor_method,
                  'features':used,'ranking':ranked(rows,scores,editor_weights,columns) if scores else [],'reason':editor_reason})
    out.append(arcana(card,analysis))
    return out

def run(card,virtual_test=False):
    if discipline(card)!='flat':
        raise ValueError('障害または種別未確認は平地予想不可。障害は --jump-preview へ')
    if card.get('prediction_eligible') is False:
        raise ValueError('未確定登録・合成カードは通常実行不可')
    analysis=analyze(card)
    report= {'version':VERSION,'run_id':uuid4().hex,'created_at':datetime.now(timezone.utc).isoformat(),
            'classification':'DEVELOPMENT_TEST','race':{k:v for k,v in card.items() if k!='horses'},
            'analysis':analysis,'forecasts':predict(card,analysis),
            'calibration':'UNVALIDATED','tickets':[], 'note':'試作テスト。正式な発走前確定予想ではない。オッズ・確率校正なしのため買い目は生成しない。'}

    if virtual_test:
        report['tickets']=[{'agent':f['id'],'kind':'WIN','number':f['ranking'][0]['number'],'stake':100} for f in report['forecasts'] if f['status']=='RULE_BASELINE' and f.get('ranking')]
        report['note']='開発用の固定100円仮想単勝。投票推奨や校正済み期待値ではない。'
    report['specialist_previews']=previews(analysis,report['forecasts'])
    from .independent import build_shared,execute_readers
    shared=build_shared(card,analysis)
    report['independent_evidence']={'shared':shared,**execute_readers(shared)}
    from .discussion import prepare
    report['discussion']=prepare(report)
    return report

def save(report,card,outdir):
    outdir=Path(outdir); outdir.mkdir(parents=True,exist_ok=True)
    p=outdir/(report['race']['race_id']+'_'+report['run_id']+'.json')
    with p.open('x',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    with sqlite3.connect(outdir/'prism_beta.sqlite3') as db:
        db.execute('CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, race_id TEXT NOT NULL, created_at TEXT NOT NULL, input_hash TEXT NOT NULL, input_json TEXT NOT NULL, report_json TEXT NOT NULL)')
        db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?)',(report['run_id'],card['race_id'],report['created_at'],report['analysis']['input_hash'],json.dumps(card,ensure_ascii=False),json.dumps(report,ensure_ascii=False)))
    return p
