"""Readable diagnosis of a saved development forecast; no generated facts."""
from pathlib import Path


def fmt(v,digits=2):
    return '未取得' if v is None else f'{v:.{digits}f}'


def render(report):
    a=report['analysis']; fs={f['id']:f for f in report['forecasts']}
    editor={x['number']:x for x in fs['editor']['ranking']}
    ev={r['number']:r for r in a['evidence']['horses']}
    nar={x['number']:x for x in a.get('nar_metrics',[])}
    lines=[f"# PRISM BETA {report['version']} 全頭分析",'',f"{report['race']['name']} | {report['race']['race_id']}",
           f"実行ID: `{report['run_id']}`",f"保存時刻: {report['created_at']}",
           '開発試験。正式な発走前予想・校正勝率ではない。', '',
           f"過去走取得: {a['history_horses']}/{len(a['rows'])}頭・{a['history_runs']}走。",'',
           '|馬番|馬名|近3走公開指数|取得過去走|観測上がり平均|暫定総合点|',
           '|---:|---|---:|---:|---:|---:|']
    if nar: lines[-2]=lines[-2].replace('近3走公開指数','格・着順評価')
    for r in a['rows']:
        n=r['number']; value=nar[n]['ability'] if nar else r['speed_mean3']; lines.append(f"|{n}|{r['name']}|{fmt(value,3)}|{r['history_count']}|{fmt(r['recent_agari_mean'])}|{fmt(editor.get(n,{}).get('score'),4)}|")
    lines+=['','## 全頭の評価根拠','']
    for r in a['rows']:
        n=r['number']; e=ev[n]; s=editor.get(n,{}); lines.append(f"### {n} {r['name']}")
        if nar:
            v=nar[n]
            lines.append(f"格・着順評価 {v['ability']:.3f}、場と距離の評価 {v['course']:.3f}。比較対象{v['starts']}走、うち海外の馬場種別未確認{v['unknown_surface']}走。")
            for p in r['history']:
                lines.append(f"- {p['date']} {p['venue']} {p['race']} {p['distance']}m {p['finish']}着／{p['field_size']}頭")
        else: lines.append(f"公開指数平均 {fmt(r['speed_mean3'])}、前走 {fmt(r['speed_last'])}。取得済み過去走 {r['history_count']}件。")
        if r.get('recent_rating_median') is not None:
            lines.append(f"近走評価の中央値 {r['recent_rating_median']:g}、直近評価 {r['recent_rating_last']}。単勝 {fmt(r['odds'],1)}。")
        if e['relative_finish_mean'] is not None: lines.append(f"観測走の相対着順 {fmt(e['relative_finish_mean'],3)}（0〜1、クラス補正なし）。")
        for c in e['same_race_agari_comparisons']:
            lines.append(f"{c['date']} {c['race']} 上がり{c['agari_seconds']}秒、取得済み{c['observed_rivals']}頭内の最速との差 {c['delta_to_fastest_observed']:.1f}秒（全{c['field_size']}頭の比較ではない）。")
        if s.get('contributions'):
            lines.append('本紙暫定点の寄与: '+ '、'.join(f"{k} {v:+.4f}" for k,v in s['contributions'].items())+'。')
        lines.append('不足: '+('、'.join(e['missing']) or '対象項目なし')+'。'); lines.append('')
    if a.get('observations'):
        o=a['observations']; lines+=['','## 血統・調教・距離経験（共通資料）','',f"血統 {o['pedigree_count']}頭、報道最終追い時計 {o['workout_count']}頭、同距離の観測過去走 {o['exact_distance_horses']}頭。",'', '|馬番|馬名|父|母|母父|調教コース|4F|1F|', '|---:|---|---|---|---|---|---:|---:|']
        for x in o['horses']:
            p=x['pedigree'] or {}; w=x['workout'] or {}; lines.append(f"|{x['number']}|{x['name']}|{p.get('sire','未取得')}|{p.get('dam','未取得')}|{p.get('damsire','未取得')}|{w.get('course','未取得')}|{fmt(w.get('f4'),1)}|{fmt(w.get('f1'),1)}|")
        lines+=['','同距離の取得済み成績：']
        for x in o['horses']:
            for h in x['exact_distance_runs']:
                lines.append(f"- {x['number']} {x['name']}：{h['date']} {h['venue']} {h['race']} {h['finish']}着/{h['field_size']}頭、上がり{fmt(h.get('agari'),1)}秒。")
        lines+=['','同条件調教時計の部分比較：']
        for g in o['workout_comparisons']:
            lines.append(f"- {g['date']} {g['course']} {g['going']} {g['effort']}：取得{g['sample_count']}頭、各最速との差（4F/1F）"+'、'.join(f"{x['number']}番 {x['f4_delta']:+.1f}/{x['f1_delta']:+.1f}秒" for x in g['horses']))
        lines+=['','動画資料：']+[f"- {v['url']}（リンクのみ・未視聴）" for v in o['race_video_refs']]+['- '+x for x in o['limitations']]+['']
    lines+=['## 専門家の予想と準備状況','']
    for f in report['forecasts']:
        top=f.get('ranking',f.get('picks',[]))[:3]
        lines.append(f"- {f['name']} [{f['status']}]："+('、'.join(f"{x['number']} {x['name']}" for x in top) or '最終順位なし')+'。'+f.get('reason',''))
    if report.get('nvalue_model'):
        nv=report['nvalue_model']
        lines+=['','## N-Value 独立能力・価格比較（開発試験）','',
                f"方式: {nv['method']} / {nv['status']} / {nv['family']}",
                f"市場: {nv.get('market_status')}、映像レビュー: {nv.get('video_review_coverage',0)}頭、位置資料: {nv.get('position_coverage',0)}頭。"]
        if nv.get('rows'):
            lines+=['',f"展開の仮説重み: {nv['scenario_weights']}。{nv['scenario_weights_reason']}",
                    f"確率区分: {nv['model_probability_status']}。{nv['calibration_reason']}",
                    f"平場代替カバー: {nv.get('class_form_coverage') or '該当なし'}",
                    '未校正のモデル配分は勝率保証・購入推奨ではない。期待払戻率は確率仮定に依存する。',
                    '|馬番|馬名|試算配分%|校正勝率%|感度下限%|感度上限%|観測単勝|条件付き期待払戻率%|',
                    '|---:|---|---:|---:|---:|---:|---:|---:|']
            pct=lambda x:fmt(100*x,2) if x is not None else '未取得'
            for x in nv['rows']:
                lines.append(f"|{x['number']}|{x['name']}|{pct(x['raw_win_share'])}|{pct(x['calibrated_win_probability'])}|{pct(x['sensitivity_min'])}|{pct(x['sensitivity_max'])}|{fmt(x['market_odds'],1)}|{pct(x['conditional_expected_return_ratio'])}|")
            lines+=['','根拠・注意:']+['- '+x for x in nv.get('limits',[])]
        else:
            lines.append(nv['reason'])
        for e in nv.get('input_errors',[]):lines.append('入力拒否・安全な代替実行: '+e)
    lines+=['','## データ上の制約']+['- '+x for x in a['evidence']['limitations']]+['- '+x for x in a['warnings']]
    if report.get('edition'):
        lines+=['','## 仮想検証と見送り','']+[f"- {f['name']}　{f['decision']}" for f in report['forecasts']]
        lines+=['','## 模擬座談会','']
        for title,body in report['discussion']['script']:
            lines+=['### '+title,'',body,'']
        lines+=['## 出典','']+['- '+s['url'] for s in report['race']['sources'] if isinstance(s,dict) and s.get('url')]
    return '\n'.join(lines)+'\n'


def save_markdown(report,path):
    with Path(path).open('x',encoding='utf-8') as f: f.write(render(report))
