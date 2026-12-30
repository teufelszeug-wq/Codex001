"""Local numbered flat race edition. Originals are immutable."""
import argparse,json
from datetime import datetime,timezone
from copy import deepcopy
from statistics import mean
from pathlib import Path
from uuid import uuid4
from .core import load_card,validate,run,save
from .discussion import prepare
from .reporting import save_markdown

def merge(card,snap):
    c=deepcopy(card)
    rows=snap['rows']
    t=datetime.fromisoformat(snap['as_of'])
    if not snap['source'].strip() or t.utcoffset() is None or t>=datetime.fromisoformat(c['post_time']) or t>datetime.now(timezone.utc):
        raise ValueError('不正な市場時刻または出典')
    if snap['race_id']!=c['race_id'] or len(rows)!=len(c['horses']):
        raise ValueError('レースまたは頭数不一致')
    by={x['number']:x for x in rows}
    for h in c['horses']:
        x=by.get(h['number'])
        if not x or (x['name'],x['frame'])!=(h['name'],h['frame']):
            raise ValueError('馬番・馬名・枠不一致')
        if h.get('odds_observed_at') and t<datetime.fromisoformat(h['odds_observed_at']):
            raise ValueError('古いオッズ')
        h.update(odds=x['odds'],odds_source=snap['source'],odds_observed_at=snap['as_of'])
        if 'career' in x: h['display_record']=x['career']
    c['sources'].append(dict(url=snap['source'],observed_at=snap['as_of'],fields='単勝・出馬表表示成績'))
    validate(c)
    return c

def orders(c,r):
    # Preserve the legacy forecasts. Derive only views where a legacy rule abstained.
    fs={f['id']:f for f in r['forecasts']}
    a=r['analysis']['rows']
    def rank(key,values,reason):
        if fs[key].get('ranking') or len(values)<2: return
        ranking=[dict(number=x['number'],name=x['name'],score=round(v,5),samples=n)
                 for x,v,n in sorted(values,key=lambda t:(-t[1],-t[2],t[0]['number']))]
        fs[key].update(status='PARTIAL_RULE' if len(values)<len(a) else 'RULE_BASELINE',
                       method=key+'_local_053',reason=reason+f'。比較対象{len(values)}頭。',
                       ranking=ranking,features=[],missing=[])
    # Relative finish with a neutral two-start prior, latest start weighted twice.
    rio=[]; course=[]; closing=[]; value=[]
    for x in a:
        runs=[p for p in x['history'] if p.get('surface')==c['surface'] and p.get('finish') and p['field_size']>1 and p.get('race_type','flat')=='flat']
        rel=lambda p:(p['field_size']-p['finish'])/(p['field_size']-1)
        if runs:
            rio.append((x,(1+sum(map(rel,runs))+rel(runs[0]))/(len(runs)+3),len(runs)))
            weights=[(2 if p['venue']==c.get('venue') else 1)/(1+abs(p['distance']-c['distance'])/300) for p in runs]
            course.append((x,(1+sum(w*rel(p) for w,p in zip(weights,runs)))/(2+sum(weights)),len(runs)))
    rank('rio',rio,'直近を二度数えた着順の安定感。相手の強さに注意')
    rank('course',course,'同場を倍にして距離が近いほど着順を重視')
    for x in r['independent_evidence']['shared']['rows']:
        splits=[p for p in x['same_race_splits'] if p['observed_rivals_including_self']>=3 and p['places_gained_after_last_recorded_position'] is not None]
        if splits:
            v=mean(-p['delta_to_fastest_observed']+.4*p['places_gained_after_last_recorded_position']/(p['field_size']-1) for p in splits)
            closing.append((x,v,len(splits)))
    rank('agari',closing,'アガ参考。共通の過去レースで三頭以上の上がり差と追い上げを比較')
    if r['analysis']['market_snapshot']['status']=='COMPLETE' and all(x['recent_rating_median'] is not None for x in a):
        for x in a:
            market=sum(y['odds']<x['odds'] for y in a)
            ability=sum(y['recent_rating_median']>x['recent_rating_median'] for y in a)
            value.append((x,market-ability,x['rating_sample_count']))
    rank('nvalue',value,'映像未反映の人気差参考。近走評価の中央値が単勝人気より上位の馬を探す。期待値は未算出')
    if c.get('model_family')=='nar_dirt':
        from .nar import evaluate
        evaluate(c,r,fs)
    for f in fs.values():
        f['execution_id']=uuid4().hex
        f['decision']='比較対象限定で見送り' if f['status']=='PARTIAL_RULE' else ('娯楽枠' if f['id']=='arcana' else ('仮想単勝百円' if f.get('ranking') else '資料不足で見送り'))
    return fs

def dialogue(c,r,fs):
    def pick(k):
        return fs[k]['ranking'][0]['name'] if fs[k].get('ranking') else '保留'
    top=fs['editor']['ranking']
    if not top: return []
    leader=next(x for x in r['analysis']['rows'] if x['number']==top[0]['number'])
    rt=leader['recent_rating_median']
    evidence=f"近走評価の中央値は{rt:g}。直近の評価は{leader['recent_rating_last']}だ。" if rt is not None else '近走の公開指数を軸にした。'
    if 'nar_metrics' in r['analysis']:
        h=next(h for h in c['horses'] if h['number']==top[0]['number'])
        last=max(h['past_runs'],key=lambda p:p['date'])
        evidence=f"前走の{last['race']}は{last['finish']}着。近走の相手と着順を重く見た。"
        horse={h['number']:h for h in c['horses']}
        def explain(key):
            h=horse[fs[key]['ranking'][0]['number']]
            d=h['distance_record']
            return f"{h['name']}は出馬表の距離欄で{sum(d)}戦、三着以内が{sum(d[:3])}回。"
        runner=horse[top[1]['number']]
        other=max(runner['past_runs'],key=lambda p:p['date'])
        total=len(fs['agari']['ranking'])
        if r.get('nvalue_model',{}).get('market_status')!='COMPLETE' and total:
            return [
                ('全頭比較',f"篠宮律　{len(c['horses'])}頭を比べて、軸は{pick('editor')}。{evidence}"),
                ('舞台適性',f"りお　{c['venue']}の{c['distance']}米ならどうですか。\n宮坂直矩　{explain('course')}ただ、出走数も見ておこう。\nりお　{explain('rio')}こちらも気になります。"),
                ('末脚の見方',f"高梨慧　末脚で面白いのは{pick('agari')}。\n篠宮律　同じレースを走った馬同士で比べられたのは{total}頭だね。\n高梨慧　ええ。映像も確認できていないから、単勝は控えます。"),
                ('対抗の反証',f"黒川統司　能力で選ぶと{pick('ability')}。\n篠宮律　対抗の{runner['name']}は前走の{other['race']}で{other['finish']}着。今回は相手も舞台も変わる。\n御影透　人気との差が読めるまで私は見送る。"),
                ('結論と仮想単勝',f"篠宮律　本紙は{pick('editor')}から。相手は{runner['name']}。\nりお　私は{pick('rio')}。通算の安定感を買います。単勝は一人百円で検証します。")]
    nv=r.get('nvalue_model',{})
    if nv.get('market_status')=='COMPLETE' and nv.get('theoretical_value_rank'):
        candidate=next(x for x in nv['rows'] if x['number']==nv['theoretical_value_rank'][0])
        market_line=f"御影透　能力と価格は別。{candidate['name']}の価格差は参考になるけれど、校正と感度の確認までは結論にしない。"
    else:
        market_line=f"御影透　能力の比較では{pick('nvalue')}。市場の資料と校正が不足しているので単勝は見送る。"
    return [
      ('全頭比較',f"篠宮律　{len(c['horses'])}頭を比べて、軸は{pick('editor')}。{evidence}"),
      ('舞台適性',f"りお　{c.get('venue','今回')}の{c['distance']}米でも同じですか。\n宮坂直矩　私の一番手は{pick('course')}。距離が近くても直線の長さや坂で変わるよ。"),
      ('末脚と状態',f"高梨慧　末脚からは{pick('agari')}。\nりお　それでも追い切りや映像で確認できていない状態まで、良いとは言い切れませんね。"),
      ('人気とのずれ',market_line+"\n篠宮律　相手関係が違う。人気薄というだけで本命を動かすのは早いよ。"),
      ('結論と仮想単勝',f"篠宮律　本紙は{pick('editor')}。相手は{top[1]['name']}。\nりお　私は{pick('rio')}。検証は本命の単勝を百円ずつにします。")]
    
def generate(c, nvalue_reviews=None, nvalue_calibration=None, nvalue_virtual=False):
    if c.get('stage')!='NUMBERED_CONFIRMED': raise ValueError('確定カード必須')
    if any(h.get('odds') is not None and datetime.fromisoformat(h['odds_observed_at'])>datetime.now(timezone.utc) for h in c['horses']):
        raise ValueError('未到来のオッズ')
    r=run(c)
    if not r['analysis']['coverage']['speed_mean3']:
        r['analysis']['warnings']=['近走評価は取得できた走だけを使用。競走条件や斤量による補正なし。']
    r['legacy_previews']=r.pop('specialist_previews')
    r['legacy_forecasts']=deepcopy(r['forecasts'])
    for f in r['forecasts']:
        if f['id']=='condition' and not f.get('ranking'):
            f['reason']='調教後の体重と当日の状態は別。映像や調教の評価がそろうまで印を保留。'
        if f['id']=='editor' and 'recent_rating_median' in f.get('features',[]):
            f['reason']='近走の評価中央値を六割五分、直近の評価を三割五分。高い水準を保つ馬を重視。'
        if f['id']=='ability' and 'recent_rating_median' in f.get('features',[]):
            f['reason']='近走の評価中央値を軸に年度評価が全頭にあれば加味。'
    fs=orders(c,r)
    r['nvalue_legacy_054']=deepcopy(fs['nvalue'])
    # N-Value reads the common analysis after NAR metrics are available.
    # Preserve old rank-gap output for comparison, never re-use its automatic ticket.
    from .nvalue import model
    errors=[]
    try:
        nv=model(c,r['analysis'],nvalue_reviews,nvalue_calibration)
    except (ValueError,KeyError,TypeError) as exc:
        if nvalue_reviews is None and nvalue_calibration is None:
            raise
        errors.append(str(exc))
        nv=model(c,r['analysis'])  # recorded fallback; rejected input not used
    nv['input_errors']=errors
    r['nvalue_model']=nv
    rows=nv.get('rows',[])
    ranking=[dict(number=x['number'],name=x['name'],score=round(x['raw_win_share'],8),
                  raw_win_share=x['raw_win_share']) for x in rows]
    # Display is an ability/scenario share ranking; market/value order stays separate.
    fs['nvalue'].update(status=nv['status'],method=nv['method'],execution_id=nv['execution_id'],
        reason=nv['reason']+' 能力順位を表示し、期待値順位は別管理。',ranking=ranking,
        features=['shared_ability','distance_course','pace_scenarios','reviewed_trip'],
        missing=(['calibration'] if nv.get('model_probability_status')!='TIME_SPLIT_CALIBRATED' else [])+
                (['market'] if nv.get('market_status')!='COMPLETE' else [])+
                (['video_review'] if nv.get('video_review_coverage',0)<len(c['horses']) else []),
        decision='未校正・資料不足のため見送り' if nv['status']!='CALIBRATED_MODEL' else '頑健性条件未達または仮想検証未指定で見送り')
    r['tickets']=[dict(agent=f['id'],kind='WIN',number=f['ranking'][0]['number'],stake=100)
                  for f in fs.values() if f['id']!='nvalue' and f['status']=='RULE_BASELINE' and f.get('ranking')]
    if nvalue_virtual and nv.get('virtual_selection') is not None and not errors:
        r['tickets'].append(dict(agent='nvalue',kind='WIN',number=nv['virtual_selection'],stake=100))
        fs['nvalue']['decision']='校正・感度条件を満たした仮想単勝百円（実購入なし）'
    r['discussion']=prepare(r)
    r['discussion']['script']=dialogue(c,r,fs)
    r['discussion']['mode']='LOCAL_TEMPLATE'
    r['discussion']['note']='規則ベースの模擬対話'
    r['discussion']['topics'][-1]['question']='仮想検証の対象と見送りを確認。'
    r['note']='ローカル規則によるベータ版。N-Valueは未校正・頑健性不足なら見送り。他の暫定規則の仮想単勝各100円。'
    r['created_at']=datetime.now(timezone.utc).isoformat()
    before=datetime.fromisoformat(r['created_at'])<datetime.fromisoformat(c['post_time'])
    r['edition']='PRE_START_BETA' if before else 'REPLAY'
    return r

def main():
    p=argparse.ArgumentParser()
    p.add_argument('card',type=Path)
    p.add_argument('--market',type=Path)
    p.add_argument('--out',type=Path,default=Path('issues'))
    p.add_argument('--paper',action='store_true')
    p.add_argument('--nar-html',type=Path)
    p.add_argument('--history',type=Path)
    p.add_argument('--nvalue-reviews',type=Path)
    p.add_argument('--nvalue-calibration',type=Path)
    p.add_argument('--nvalue-virtual',action='store_true',help='校正と感度条件が成立した場合のみ仮想100円。実購入なし')
    a=p.parse_args()
    if a.nar_html:
        from .nar import normalize
        c=normalize(json.loads(a.card.read_text(encoding='utf8')),a.nar_html.read_bytes())
    else: c=load_card(a.card)
    if a.market: c=merge(c,json.loads(a.market.read_text(encoding='utf8')))
    r=generate(c,
        json.loads(a.nvalue_reviews.read_text(encoding='utf8')) if a.nvalue_reviews else None,
        json.loads(a.nvalue_calibration.read_text(encoding='utf8')) if a.nvalue_calibration else None,
        a.nvalue_virtual)
    if a.history:
        from .review import prior
        r['prior_performance']=prior(a.history,c)
    folder=a.out/r['run_id']
    path=save(r,c,folder)
    (folder/'input.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf8')
    save_markdown(r,path.with_suffix('.md'))
    print(path,flush=True)
    for f in r['forecasts']:
        print(f['name'],f['decision'],[v['name'] for v in f.get('ranking',f.get('picks',[]))[:3]],flush=True)
    if a.paper:
        from .newspaper import render_paper
        render_paper(r,c,folder/'paper')
if __name__=='__main__': main()
