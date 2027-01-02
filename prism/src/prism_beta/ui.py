"""Small, dependency-free pages for reviewing the saved PRISM archive."""
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import urlencode


def _e(value):
    return escape('' if value is None else str(value), quote=True)


def _list(value):
    return value if isinstance(value, list) else []


def _dict(value):
    return value if isinstance(value, dict) else {}


def _money(value):
    if type(value) is int:
        return f'{value:,}円'
    if type(value) is float:
        return f'{value:,.0f}円'
    return _e(value) + ('円' if value is not None else '—')


def _probability(value):
    if type(value) in (int, float):
        try:
            return f'{value * 100:.2f}%'
        except OverflowError:
            return '参考勝率の表示範囲外・未確認（保存値：' + _e(value) + '）'
    return _e(value)


_LABELS = {
    'SAVED_ARCHIVE': '保存済み', 'UNVERIFIED': '未確認', 'NOT_CHECKED': '未確認',
    'READY': '利用可能', 'BLOCKED': '起動確認が必要', 'PUBLISHED': '発行済み',
    'PROVISIONAL_PUBLISHED': '暫定版を発行済み', 'PREDICTED': '予想を保存済み',
    'PRELIMINARY': '一次予想', 'FINAL': '最終予想', 'UPDATE': '更新予想',
    'PRE_DAY': '前日刊行', 'RACE_DAY_PRE': '当日・発走前刊行', 'POST_RACE': '発走後刊行',
    'RECORDED_LOCAL_SPECIALISTS': '保存済みローカル専門プログラム',
    'DECLARATIONS_PREVIEW': '出走登録段階のプレビュー',
    'PROGRAM_ASSEMBLED': 'プログラムが構成した座談会',
    'LOCAL_SPECIALIST_PROGRAMS': 'ローカル専門プログラム',
    'LOCAL_SPECIALIST_PROGRAMS_WITH_EDITORIAL_ROUNDTABLE': 'ローカル専門プログラムと編集座談会',
    'VERIFIED_SAVED_HANDOFF_CONTRACT': '保存済み一次・座談会・FINALの整合確認',
    'SAVED_CLAIM_ONLY': '保存記録の記載のみ',
    'NOT_STARTED': '開始していません', 'EXECUTED': '処理終了', 'INCOMPLETE': '未完了',
    'forecast': '予想を作成・更新', 'all': '予想更新と結果反映', 'settle': '結果・振り返りを反映',
}


def _label(value):
    return _LABELS.get(value, value) if isinstance(value, str) else value


def _badge(value, tone=''):
    return '<span class="badge ' + _e(tone) + '">' + _e(_label(value)) + '</span>'


def _empty(text):
    return '<p class="empty">' + _e(text) + '</p>'


def _time(value):
    formatted = value or '保存時刻なし'
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if parsed.tzinfo is not None:
                formatted = parsed.astimezone(timezone(timedelta(hours=9))).strftime('%Y/%m/%d %H:%M JST')
        except (ValueError, OverflowError):
            pass
    return '<time>' + _e(formatted) + '</time>'


_CSS = '''
:root{color-scheme:light;--ink:#192c31;--muted:#637779;--line:#dce5e2;--paper:#fffefa;--green:#163f3c;--accent:#c6a36c;--wash:#f0f4f1;--red:#9d3c29}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:24px}body{margin:0;background:var(--wash);color:var(--ink);font:15px/1.7 system-ui,-apple-system,"Noto Sans JP",sans-serif}a{color:#195853;text-underline-offset:3px}a:hover{color:#97652b}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #c6a36c;outline-offset:3px}header{background:var(--green);color:white;border-bottom:4px solid var(--accent)}.top{max-width:1220px;margin:auto;display:flex;align-items:center;justify-content:space-between;gap:24px;padding:22px 28px}.brand{font-family:Georgia,serif;letter-spacing:.18em;font-size:30px;color:white;text-decoration:none}.brand small{font:11px system-ui;letter-spacing:.12em;color:#d8e4d9;display:block}.top-note{font-size:12px;color:#d8e4d9;text-align:right}.beta{border:1px solid #9db9aa;border-radius:30px;padding:3px 10px;margin-right:8px;white-space:nowrap}main{max-width:1220px;margin:auto;padding:32px 28px 60px}h1,h2,h3,p{margin-top:0}h1{font-size:30px;line-height:1.4;letter-spacing:.02em;margin-bottom:9px}h2{font-size:22px;line-height:1.5;margin-bottom:15px}h3{font-size:17px}p{margin-bottom:12px}.eyebrow{font-size:11px;font-weight:750;letter-spacing:.15em;color:#64807b;margin-bottom:8px}.lede{color:var(--muted);max-width:800px}.hero{display:flex;align-items:start;justify-content:space-between;gap:24px;margin-bottom:25px}.hero-side{text-align:right;font-size:12px;color:var(--muted);white-space:nowrap}.panel{background:var(--paper);border:1px solid var(--line);border-radius:13px;padding:24px;margin-bottom:22px;box-shadow:0 3px 12px #183c3010}.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:15px;margin-bottom:15px}.panel-heading h2{margin:0}.count{font-family:Georgia,serif;font-size:32px;color:var(--green);line-height:1.2}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:24px}.metric{padding:20px;background:var(--paper);border:1px solid var(--line);border-radius:10px}.metric span{display:block;color:var(--muted);font-size:12px;margin-bottom:6px}.metric strong{font-size:22px}.notice{border-left:4px solid var(--accent);background:#f8f1df;padding:16px 19px;border-radius:0 8px 8px 0;margin:20px 0}.notice p:last-child{margin:0}.notice.warning{border-color:#b86743;background:#fff0e5}.notice.good{border-color:#3c7967;background:#e9f3eb}.muted,.meta{color:var(--muted);font-size:13px}.badge{display:inline-block;padding:3px 9px;border:1px solid var(--line);border-radius:5px;background:#f0f4ef;color:#3b5e54;font-size:11px;line-height:1.5;overflow-wrap:anywhere}.badge.warn{background:#fbebd8;border-color:#ead0ad;color:#87521b}.badge.dark{background:var(--green);color:white;border-color:var(--green)}.badge.neutral{background:#edf0f2;color:#56686e}.filters,.run-form{display:flex;align-items:end;gap:12px;flex-wrap:wrap}.filters label,.run-form label{display:flex;flex-direction:column;gap:5px;font-size:12px;font-weight:650}.grow{flex:1;min-width:200px}input,select,button{font:inherit;min-height:43px;border:1px solid #bdcdca;border-radius:6px;padding:9px 12px;background:white;color:var(--ink)}input[type=search]{width:100%}button,.button{display:inline-block;border:1px solid var(--green);border-radius:6px;background:var(--green);color:white;cursor:pointer;padding:10px 17px;text-decoration:none;font-size:13px;font-weight:650;min-height:43px}.button.secondary{background:white;color:var(--green)}button:disabled{background:#d8dfda;border-color:#d8dfda;color:#75837b;cursor:not-allowed}table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}th{color:#6b7d78;font-size:11px;letter-spacing:.04em;font-weight:650;background:#f6f7f2}th,td{padding:13px 12px;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}.table-wrap{overflow:auto}td a.race-name{font-size:15px;font-weight:650;text-decoration:none}td small{display:block;color:var(--muted);font-size:11px}.nowrap{white-space:nowrap}.toolbar{display:flex;justify-content:space-between;gap:16px;align-items:center;margin-bottom:20px}.tabs{display:flex;gap:5px;flex-wrap:wrap;border-bottom:1px solid #cbd8d2;margin:25px 0}.tabs a{padding:12px 16px;color:#49665e;text-decoration:none;font-size:13px;font-weight:650;border-bottom:3px solid transparent}.tabs a:hover{border-color:var(--accent);background:#fffefa}section[id]{scroll-margin-top:20px}.forecast{margin-bottom:14px;border:1px solid var(--line);border-radius:8px;overflow:hidden}.forecast>summary{padding:17px 18px;background:#f8f9f4;cursor:pointer;font-weight:650}.forecast>summary .meta{font-weight:400;margin-left:12px}.forecast-body{padding:20px}.picks{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 18px}.pick{border:1px solid var(--line);padding:7px 10px;border-radius:5px;background:#f5f6f0}.pick b{color:#926b2a;margin-right:7px}.tickets{padding:14px 16px;background:#f1f5ed;border-radius:7px}.tickets ul{margin:7px 0;padding-left:22px}.diagnoses td:first-child{font-weight:650;min-width:155px}.diagnoses td:last-child{min-width:250px}.topic{border-top:1px solid var(--line);padding:18px 0}.topic>summary{cursor:pointer;font-size:17px;font-weight:650}.turn{display:grid;grid-template-columns:140px 1fr;gap:16px;padding:15px 0;border-bottom:1px solid #edf0ea}.turn:last-child{border-bottom:0}.speaker{font-size:13px;font-weight:650;color:#365f54}.turn p{white-space:pre-wrap;margin:0;overflow-wrap:anywhere}.papers{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.paper{border:1px solid var(--line);border-radius:8px;padding:20px}.paper h3{margin-bottom:9px}.asset-links{display:flex;gap:7px;flex-wrap:wrap;margin-top:15px}.asset-links a{border:1px solid var(--line);border-radius:5px;padding:6px 10px;font-size:12px;text-decoration:none}.asset-links a.pdf{background:var(--green);color:white;border-color:var(--green)}.empty{color:#75847d;padding:22px;background:#f6f7f2;border-radius:7px;border:1px dashed #d5ddd6}.text-block{white-space:pre-wrap;overflow-wrap:anywhere}.scope{border-top:1px solid var(--line);padding-top:16px;margin-top:18px}.good-text{color:#27755d}.bad-text{color:var(--red)}.footer{color:#72867c;font-size:12px;margin-top:35px;padding-top:20px;border-top:1px solid #d7e0d8}.back{text-decoration:none;font-size:13px}.version-form{display:flex;align-items:center;gap:8px}.version-form label{font-size:12px;color:var(--muted)}details.provenance{margin-top:18px;font-size:12px;color:var(--muted)}details.provenance summary{cursor:pointer}.job{border-left:4px solid var(--green);padding-left:16px}.result-scope{margin:12px 0 5px;font-size:12px;color:#6b7468}.overflow{overflow-wrap:anywhere}footer a{color:inherit}
@media(max-width:760px){.top{padding:18px 18px}.brand{font-size:25px}.top-note{font-size:10px;max-width:170px}main{padding:24px 16px 40px}h1{font-size:25px}.hero{display:block}.hero-side{text-align:left;margin-top:12px;white-space:normal}.metrics{gap:7px}.metric{padding:13px 10px}.metric strong{font-size:17px}.metric span{font-size:10px}.panel{padding:18px 15px}.toolbar{align-items:start;flex-direction:column}.papers{grid-template-columns:1fr}.turn{grid-template-columns:1fr;gap:4px}.tabs a{padding:10px 9px;font-size:12px}.forecast-body{padding:15px 12px}.forecast>summary .meta{display:block;margin:4px 0 0}th,td{padding:11px 8px}.run-form label{width:100%}.run-form button{width:100%}.version-form{flex-wrap:wrap}.panel-heading{align-items:start}.count{font-size:25px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
.turn-content{min-width:0}.turn-provenance{margin-top:10px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}.turn-provenance>summary{cursor:pointer;text-underline-offset:3px}.turn-provenance[open]{background:#f5f7f1;border:1px solid var(--line);border-radius:6px;padding:12px}.turn-provenance h4{font-size:12px;color:#47675b;margin:14px 0 7px}.turn-provenance p{white-space:normal;margin:8px 0}.turn-provenance dl{display:grid;grid-template-columns:minmax(120px,210px) minmax(0,1fr);gap:7px 14px;margin:8px 0}.turn-provenance dt,.turn-provenance dd{min-width:0;margin:0;overflow-wrap:anywhere}.turn-provenance dd{white-space:pre-wrap;color:#425a50}.turn-provenance ul{margin:0;padding-left:18px}.turn-provenance .provenance-note{font-size:11px}
@media(max-width:760px){.turn-provenance dl{grid-template-columns:minmax(0,1fr);gap:3px}.turn-provenance dd{margin-bottom:8px}.turn-provenance[open]{padding:10px}}
.saved-runners{min-width:1050px}
'''


def _page(title, body):
    return ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="referrer" content="same-origin"><title>' + _e(title) + ' · PRISM Beta</title>'
            '<style>' + _CSS + '</style></head><body><header><div class="top">'
            '<a class="brand" href="/">PRISM<small>RACING INTELLIGENCE JOURNAL</small></a>'
            '<div class="top-note"><span class="beta">LOCAL BETA</span>保存済みデータの閲覧<br>正式運用・実購入の認定はありません</div>'
            '</div></header><main>' + body + '<footer class="footer">PRISM Beta · 保存原本を読むローカル画面。'
            '既存記録の閲覧は、新しい予想・実開・署名・学習の実績に加算されません。</footer></main></body></html>')


def _capacity(status):
    free = status.get('free_bytes')
    required = status.get('required_free_bytes', 40_000_000)
    admitted = status.get('storage_admitted') is True
    free_text = f'{free / 1_000_000:.2f} MB' if type(free) is int else '確認できません'
    required_text = f'{required / 1_000_000:g} MB' if type(required) is int else _e(required)
    return ('<div class="notice ' + ('good' if admitted else 'warning') + '"><strong>'
            + ('新規予想の容量判定を通過' if admitted else '新規予想に必要な空き容量がありません') + '</strong>'
            '<p>空き ' + free_text + ' ／ 新規予想の判定基準 ' + required_text
            + '。既存の予想・座談会・新聞は引き続き閲覧できます。</p>'
            '<p class="meta">10進 MB。容量判定は見積もりで、保存成功を保証しません。</p></div>')


def _job(status):
    job = _dict(status.get('job'))
    if not job:
        return ''
    labels = {'RUNNING': '処理中', 'DEFERRED_INSUFFICIENT_STORAGE': '容量不足で保留',
              'INCOMPLETE': '未完了', 'EXECUTED': '処理終了', 'FAILED': '処理失敗', 'BUSY': '別の処理を実行中'}
    parts = ['<section class="panel job"><h2>実行状況</h2><p>' + _badge(labels.get(job.get('status'), job.get('status', '状態不明')))
             + ' ' + _e(job.get('date')) + ' / ' + _e(_label(job.get('mode'))) + '</p>']
    parts.append('<p class="meta">この実行状況は起動中の画面に一時保存されます。サーバーの再起動後には引き継がれません。</p>')
    summary = job.get('summary')
    if isinstance(summary, str):
        parts.append('<p class="text-block">' + _e(summary) + '</p>')
    elif isinstance(summary, dict):
        for key, label in [('preflight', '起動確認'), ('forecast_execution', '実行結果'),
                           ('storage_deferred_count', '容量保留件数'), ('returncode', '終了コード')]:
            if key in summary:
                parts.append('<p>' + label + '：' + _e(_label(summary[key])) + '</p>')
    if job.get('error'):
        parts.append('<p class="bad-text text-block">' + _e(job['error']) + '</p>')
    if job.get('id'):
        parts.append('<a class="button secondary" href="/job?' + _e(urlencode({'id': job['id']})) + '">状況を更新</a>')
    return ''.join(parts) + '</section>'


def render_index(status, races, query='', date=''):
    """Render an archive search and explicit, CSRF-bound runtime controls."""
    status = _dict(status)
    result = races if isinstance(races, dict) else {'races': _list(races)}
    rows = _list(result.get('races'))
    total = result.get('total', len(rows))
    body = ('<div class="hero"><div><p class="eyebrow">YOUR SAVED RACE DESK</p>'
            '<h1>レースの記録を、ひとつの場所で。</h1><p class="lede">保存済みの全頭診断、19担当の予想、'
            '座談会、発行済み新聞と仮想精算を確認できます。</p></div><div class="hero-side">'
            + _e(status.get('date')) + '<br>' + _badge('Beta ' + str(status.get('beta_version', '0.1')))
            + '<br><a class="button secondary" href="#run">日次処理へ</a></div></div>')
    body += '<div class="metrics"><div class="metric"><span>検索対象の保存レース</span><strong>' + _e(total) + '</strong></div>'
    body += '<div class="metric"><span>原本アクセス・起動確認</span><strong>' + _e(_label(status.get('preflight', '未確認'))) + '</strong></div>'
    body += '<div class="metric"><span>利用モード</span><strong>' + ('閲覧・日次実行' if status.get('allow_run') is True else '保存記録の閲覧') + '</strong></div></div>' + _capacity(status) + _job(status)
    body += ('<section class="panel"><div class="panel-heading"><h2>レースを探す</h2>' + _badge(str(total) + ' 件')
             + '</div><form class="filters" method="get" action="/"><label class="grow">レース名・ID・競馬場'
             '<input type="search" name="q" placeholder="チャンピオンズカップ、CHUKYO…" value="' + _e(query) + '"></label>'
             '<label>開催日<input type="date" name="date" value="' + _e(date) + '"></label><button type="submit">検索</button>'
             '<a class="button secondary" href="/">すべて表示</a></form>')
    if rows:
        body += '<div class="table-wrap"><table><thead><tr><th>レース</th><th>開催日・発走</th><th>保存版</th><th>保存状態</th></tr></thead><tbody>'
        for race in rows:
            race = _dict(race)
            link = '/race?' + urlencode({'id': race.get('race_id', '')})
            versions = _list(race.get('versions'))
            body += ('<tr><td><a class="race-name" href="' + _e(link) + '">' + _e(race.get('race_name') or race.get('race_id'))
                     + '</a><small>' + _e(race.get('race_id')) + '</small></td><td>' + _e(race.get('date'))
                     + '<small>' + _time(race.get('off_at')) + '</small></td><td>' + _e(len(versions)) + ' 版'
                     + '<small>' + _e(race.get('forecaster_count', 0)) + ' 担当</small></td><td>'
                     + _badge(race.get('status') or '保存済み', 'neutral') + '</td></tr>')
        body += '</tbody></table></div><p class="meta">表示 ' + str(len(rows)) + ' 件 / 該当 ' + _e(total) + ' 件。保存状態は記録の記載です。</p>'
        limit, offset = result.get('limit', 200), result.get('offset', 0)
        if type(limit) is int and type(offset) is int and type(total) is int and offset + limit < total:
            body += '<a class="button secondary" href="/?' + _e(urlencode({'q': query, 'date': date, 'offset': offset + limit})) + '">次のレース</a>'
    else:
        body += _empty('条件に一致する保存レースはありません。日付や検索語を変更してください。')
    body += '</section><section id="run" class="panel"><h2>日次処理を実行</h2><p class="muted">選んだ日の公式取得・予想または精算を、既存の運用入口で実行します。'
    body += '既存成果を閲覧するだけなら、この操作は不要です。</p><form class="run-form" method="post" action="/run">'
    body += '<input type="hidden" name="csrf" value="' + _e(status.get('csrf', '')) + '">'
    body += '<label>対象日<input type="date" required name="date" value="' + _e(status.get('date', date)) + '"></label>'
    body += '<label>処理<select name="mode"><option value="forecast">予想を作成・更新</option><option value="all">予想更新と結果反映</option><option value="settle">結果・振り返りを反映</option></select></label>'
    body += '<button type="submit"' + ('' if status.get('allow_run') is True else ' disabled') + '>実行する</button></form>'
    body += '<p class="meta">「予想更新と結果反映」は、予想が容量不足で保留でも結果反映へ進みます。結果反映にも保存容量が必要なため、処理ごとに保留になる場合があります。</p>'
    if status.get('allow_run') is not True:
        body += '<p class="meta">この画面は閲覧モードで起動しています。処理の実行には、サーバーを実行操作を許可した設定で起動する必要があります。</p>'
    body += '</section>'
    if result.get('errors'):
        body += '<div class="notice warning"><p>一部の保存記録を読み取れませんでした。表示済みの記録と分けて扱っています。</p></div>'
    return _page('レース一覧', body)


def _forecasts(forecast):
    forecast = _dict(forecast)
    records = _list(forecast.get('records'))
    if not records:
        return _empty('この版に表示できる保存予想はありません。')
    out = ['<p class="muted">保存済み ' + str(len(records)) + ' 担当。担当を開くと、全頭診断と買い目を確認できます。'
           'ローカル計算の予想性能・確率校正は未検証です。</p>']
    ticket_names = {'WIN': '単勝', 'PLACE': '複勝', 'QUINELLA': '馬連', 'EXACTA': '馬単', 'WIDE': 'ワイド',
                    'TRIO': '3連複', 'TRIFECTA': '3連単', 'FRAME': '枠連', 'FRAME_QUINELLA': '枠連'}
    for index, record in enumerate(records):
        record = _dict(record)
        name = record.get('display_name') or record.get('name') or record.get('forecaster_id') or '担当名未記録'
        out.append('<details class="forecast"' + (' open' if index == 0 else '') + '><summary>' + _e(name)
                   + '<span class="meta">' + _e(record.get('specialty')) + '</span></summary><div class="forecast-body">')
        picks = _list(record.get('picks'))
        if picks:
            out.append('<div class="picks">')
            for pick in picks:
                pick = _dict(pick)
                out.append('<span class="pick"><b>' + _e(pick.get('mark')) + '</b>' + _e(pick.get('horse_no')) + ' ' + _e(pick.get('horse_name')) + '</span>')
            out.append('</div>')
        if record.get('review_reason'):
            out.append('<p class="text-block">' + _e(record['review_reason']) + '</p>')
        out.append('<div class="tickets"><strong>仮想買い目</strong> <span class="meta">実購入は行いません</span>')
        tickets = _list(record.get('tickets'))
        if tickets:
            out.append('<ul>')
            for ticket in tickets:
                ticket = _dict(ticket)
                ticket_type = ticket.get('type', '券種未記録')
                if ticket_type in ('FRAME', 'FRAME_QUINELLA'):
                    frames = ticket.get('frame_nos')
                    selection = '枠番 ' + ('－'.join(str(x) for x in frames)
                                         if isinstance(frames, list) and frames else '未記録')
                else:
                    horses = ticket.get('horse_nos', ticket.get('selection', []))
                    selection = '－'.join(str(x) for x in horses) if isinstance(horses, list) else str(horses)
                label = ticket_names.get(ticket_type, ticket_type) if isinstance(ticket_type, str) else ticket_type
                out.append('<li>' + _e(label) + ' ' + _e(selection)
                           + ' <strong>' + _money(ticket.get('stake_yen')) + '</strong></li>')
            out.append('</ul>')
        else:
            out.append('<p>' + _e(record.get('skip_reason') or 'この版に買い目の記録はありません。') + '</p>')
        out.append('</div>')
        diagnoses = _list(record.get('diagnoses'))
        if diagnoses:
            out.append('<div class="table-wrap"><table class="diagnoses"><thead><tr><th>馬番・馬名</th><th>印 / 評価</th><th>保存診断</th></tr></thead><tbody>')
            for diagnosis in diagnoses:
                diagnosis = _dict(diagnosis)
                out.append('<tr><td>' + _e(diagnosis.get('horse_no')) + ' ' + _e(diagnosis.get('horse_name'))
                           + '</td><td>' + _e(diagnosis.get('mark') or '無印') + '<small>' + _e(diagnosis.get('score'))
                           + '</small></td><td class="text-block">' + _e(diagnosis.get('reason', diagnosis.get('text', ''))) + '</td></tr>')
            out.append('</tbody></table></div>')
        else:
            out.append(_empty('全頭診断の保存記録はありません。'))
        probabilities = _dict(record.get('win_probabilities'))
        if probabilities:
            out.append('<details class="provenance"><summary>参考勝率（未校正）</summary><p>')
            out.append(' ／ '.join(_e(k) + '番 ' + _probability(v) for k, v in probabilities.items()))
            out.append('</p></details>')
        out.append('</div></details>')
    return ''.join(out)


_MISSING_PROVENANCE = object()
_NULL_PROVENANCE_PARENT = object()
_INVALID_PROVENANCE_PARENT = object()


def _saved_provenance_value(value, *, types=(str,)):
    """Render only the expected saved scalar; never stringify containers."""
    if value is _MISSING_PROVENANCE:
        return '未記録（項目なし）'
    if value is _NULL_PROVENANCE_PARENT:
        return '未記録（親項目がnull）'
    if value is _INVALID_PROVENANCE_PARENT:
        return '型が不正（親項目がobjectではありません）'
    if value is None:
        return '未記録（null）'
    if type(value) not in types:
        return '型が不正（保存値は表示しません）'
    if value == '':
        return '空文字（保存値）'
    return _e(value)


def _saved_provenance_field(turn, *path):
    value = turn
    for name in path:
        if value is _MISSING_PROVENANCE:
            return value
        if value is None:
            return _NULL_PROVENANCE_PARENT
        if not isinstance(value, dict):
            return _INVALID_PROVENANCE_PARENT
        value = value.get(name, _MISSING_PROVENANCE)
    return value


def _saved_id_set(value):
    if value is None or value is _MISSING_PROVENANCE or value is _NULL_PROVENANCE_PARENT or value is _INVALID_PROVENANCE_PARENT:
        return _saved_provenance_value(value)
    if not isinstance(value, list):
        return '型が不正（一覧ではありません）'
    if not value:
        return '空の一覧（保存値）'
    return '<ul>' + ''.join('<li>' + _saved_provenance_value(item) + '</li>' for item in value) + '</ul>'


def _turn_provenance(turn):
    """Disclose this turn's saved fields without registry lookups or inference."""
    out = ['<details class="turn-provenance"><summary>発言の保存出典</summary>'
           '<p class="provenance-note">当時の保存値です。現在のNotion設定、新しい取得・検証、学習や採用を示しません。'
           '欠落したID・時刻・出典は補完していません。URLも保存文字列として表示します。</p><dl>']

    def row(label, *path, types=(str,)):
        out.append('<dt>' + _e(label) + '</dt><dd>'
                   + _saved_provenance_value(_saved_provenance_field(turn, *path), types=types) + '</dd>')

    row('発言ID', 'turn_id', types=(str, int))
    row('発言者ID', 'speaker_id')
    row('人物ID', 'character_id')
    row('発言の生成方式', 'generation_mode')
    row('発言に保存された実行ID', 'execution_id')
    out.append('</dl><h4>人物設定の保存出典</h4><dl>')
    row('登録ページURL（保存文字列）', 'character_provenance', 'canonical_page_url')
    row('設定版', 'character_provenance', 'settings_version', types=(str, int))
    row('プロフィール状態', 'character_provenance', 'profile_status')
    row('口調設定の確認状態（保存値）', 'character_provenance', 'voice_status')
    row('プロフィール出典確認時刻', 'character_provenance', 'profile_snapshot', 'source_checked_at')
    row('役割情報の取得時刻', 'character_provenance', 'role_snapshot', 'captured_at')
    row('運用契約版', 'character_provenance', 'operational_contract', 'version', types=(str, int))
    row('出典へのアクセス方式', 'character_provenance', 'source_access', 'mode')
    row('ライブ取得状態（保存値）', 'character_provenance', 'source_access', 'live_status')
    row('アクセス状態の観測時刻', 'character_provenance', 'source_access', 'observed_at')
    out.append('</dl><h4>一次予想との保存関係</h4><dl>')
    row('根拠の種別', 'evidence_basis', 'kind')
    row('一次予想SHA256', 'evidence_basis', 'initial_sha256')
    row('一次予想の保存時刻', 'evidence_basis', 'initial_saved_at')
    row('直接参照の一次予想実行ID', 'evidence_basis', 'initial_execution_id')
    row('出典範囲（保存値）', 'evidence_basis', 'source_scope')
    out.append('<dt>記録された一次予想ID集合（保存値）</dt><dd>'
               + _saved_id_set(_saved_provenance_field(turn, 'evidence_basis', 'source_initial_execution_ids'))
               + '</dd></dl>')
    source_scope = _saved_provenance_field(turn, 'evidence_basis', 'source_scope')
    if isinstance(source_scope, str) and source_scope == 'INITIAL_PANEL_CONTEXT':
        out.append('<p class="provenance-note">INITIAL_PANEL_CONTEXTのID集合は文脈の入力集合です。'
                   'この発言の直接参照IDや予想の採用を示しません。</p>')
    out.append('<p class="provenance-note">ID集合と直接参照IDは別の保存項目です。'
               '直接参照IDがnull・欠落の場合に、一覧からIDを割り当てません。</p></details>')
    return ''.join(out)


def _discussion(roundtable):
    roundtable = _dict(roundtable)
    topics = _list(roundtable.get('topics'))
    if not topics:
        return _empty('このレースの座談会は保存されていません。')
    mode = roundtable.get('mode')
    mode_label = _LABELS.get(mode, '保存座談会（生成方式は記録の詳細を参照）') if isinstance(mode, str) else '生成方式の記録なし'
    out = ['<p class="muted">保存原文を全文表示します。' + _e(mode_label)
           + '。保存記録の閲覧から、独立した新しい対話の実行は認定しません。</p>']
    for topic in topics:
        topic = _dict(topic)
        turns = _list(topic.get('turns'))
        out.append('<details class="topic" open><summary>' + _e(topic.get('title') or topic.get('id'))
                   + ' <span class="meta">' + str(len(turns)) + ' 発言</span></summary>')
        for turn in turns:
            turn = _dict(turn)
            out.append('<div class="turn"><div class="speaker">' + _e(turn.get('name') or turn.get('speaker_id'))
                       + '</div><div class="turn-content"><p class="speech">' + _e(turn.get('text')) + '</p>'
                       + _turn_provenance(turn) + '</div></div>')
        out.append('</details>')
    if mode:
        out.append('<details class="provenance"><summary>生成方式の保存記録</summary><p>' + _e(mode) + '</p></details>')
    return ''.join(out)


def _papers(papers):
    papers = _list(papers)
    if not papers:
        return _empty('保存済み新聞はありません。未発行を発行済みとして扱いません。')
    phase_labels = {'INITIAL': '一次予想', 'PRELIMINARY': '一次予想', 'FINAL': '最終予想',
                    'UPDATE': '更新予想', 'DECLARATIONS_PREVIEW': '出走登録段階のプレビュー'}
    out = ['<p class="muted">発行状態・版・刊行時刻をそれぞれ確認してください。PDF / PNG は保存済み原本を開きます。</p><div class="papers">']
    for index, paper in enumerate(papers):
        paper = _dict(paper)
        phase = paper.get('forecast_phase')
        phase_text = phase_labels.get(phase, '未確認') if isinstance(phase, str) else '未確認'
        version = paper.get('forecast_version', paper.get('version'))
        if type(version) is int and version > 0:
            version_text = 'v' + str(version)
        elif version is None and phase == 'DECLARATIONS_PREVIEW':
            version_text = '番号付き予想版なし（出走登録段階）'
        else:
            version_text = '未確認'
        out.append('<article class="paper"><h3>新聞 ' + str(index + 1) + ' <span class="meta">'
                   + _e(paper.get('pages', '—')) + ' 面</span></h3>' + _badge(paper.get('status', '状態未記録')))
        out.append('<p class="meta">刊行版：' + _e(paper.get('edition') or '未記録')
                   + '<br>保存予想版：' + _e(version_text) + '<br>予想段階：' + _e(phase_text)
                   + '<br>刊行：' + _time(paper.get('published_at') or '未刊行') + '<br>予想保存：' + _time(paper.get('forecast_saved_at'))
                   + '<br>刊行区分：' + _e(_label(paper.get('newspaper_window') or '未記録')) + '</p><div class="asset-links">')
        for artifact in _list(paper.get('artifacts')):
            artifact = _dict(artifact)
            token, kind = artifact.get('token'), str(artifact.get('kind', '')).lower()
            if not isinstance(token, str) or not token or kind not in {'pdf', 'png', '.pdf', '.png'}:
                continue
            is_pdf = 'pdf' in kind
            label = 'PDFを開く' if is_pdf else 'PNG ' + str(artifact.get('page') or str(artifact.get('relative_path', '')).rsplit('/', 1)[-1].removesuffix('.png').rsplit('_', 1)[-1])
            out.append('<a' + (' class="pdf"' if is_pdf else '') + ' href="/asset?'
                       + _e(urlencode({'token': token})) + '">' + _e(label) + '</a>')
        out.append('</div></article>')
    return ''.join(out) + '</div>'


def _postrace_name(record, person, fields):
    """Use names saved in this record or bound to its own forecast edition."""
    for field in fields:
        value = person.get(field)
        if isinstance(value, str) and value:
            return value
    identifier = person.get('forecaster_id')
    if isinstance(identifier, str) and identifier:
        if record.get('forecast_name_binding') == 'MATCHED_SAVED_FORECAST_METADATA':
            value = _dict(record.get('forecast_display_names')).get(identifier)
            if isinstance(value, str) and value:
                return value
        return identifier
    return '担当名未記録'


def _settlements(settlements):
    settlements = _list(settlements)
    if not settlements:
        return _empty('このレースの精算は保存されていません。結果や払戻を推定しません。')
    out = ['<p class="muted">100円単位の仮想買い目の保存精算です。版別・対象範囲別に表示し、複数版をまとめた実績にはしません。'
           '掲載値は保存記録の値で、ベータ画面での新しい公式再検証は行っていません。</p>']
    for settlement in settlements:
        settlement = _dict(settlement)
        out.append('<div class="scope"><h3>予想版 ' + _e(settlement.get('forecast_version', settlement.get('edition', '未記録')))
                   + '</h3><p class="result-scope">範囲：' + _e(settlement.get('scope', '保存版ごとの仮想精算'))
                   + ' ／ 精算記録：' + _e(settlement.get('settled_at')) + '</p>')
        summary = settlement.get('summary')
        if isinstance(summary, dict):
            summary = [dict(v, forecaster_id=k) for k, v in summary.items() if isinstance(v, dict)]
        summary = _list(summary)
        if summary:
            out.append('<div class="table-wrap"><table><thead><tr><th>担当</th><th>仮想投資</th><th>払戻</th><th>収支</th></tr></thead><tbody>')
            for row in summary:
                row = _dict(row)
                profit = row.get('profit_yen')
                tone = 'good-text' if type(profit) in (int, float) and profit >= 0 else 'bad-text'
                out.append('<tr><td>' + _e(_postrace_name(settlement, row, ('display_name', 'name'))) + '</td><td>'
                           + _money(row.get('stake_yen')) + '</td><td>' + _money(row.get('payout_yen'))
                           + '</td><td class="' + tone + '">' + _money(profit) + '</td></tr>')
            out.append('</tbody></table></div>')
        else:
            out.append(_empty('担当別の精算一覧は記録されていません。'))
        out.append('</div>')
    return ''.join(out)


def _reviews(reviews):
    reviews = _list(reviews)
    if not reviews:
        return _empty('このレースの振り返りは保存されていません。結果や学習内容を補完しません。')
    out = ['<p class="muted">予想版ごとの保存済み振り返りです。本命の結果と勝ち馬への予想時評価を確認できます。'
           'この画面で新しく精算・学習・規則の採用を行っていません。公式結果の再取得・再検証も行いません。</p>']
    for review in reviews:
        review = _dict(review)
        out.append('<article class="scope"><h3>予想版 ' + _e(review.get('forecast_version') or '未記録')
                   + ' の振り返り</h3><p class="meta">保存日時：' + _time(review.get('reviewed_at')) + '</p>')
        people = _list(review.get('forecasters'))
        if not people:
            out.append(_empty('担当別の振り返りは記録されていません。'))
        for person in people:
            person = _dict(person)
            identifier = person.get('forecaster_id')
            name = _postrace_name(review, person, ('name', 'display_name'))
            out.append('<details class="forecast review"><summary>' + _e(name)
                       + '<span class="meta">仮想収支 ' + _money(person.get('profit_yen'))
                       + '</span></summary><div class="forecast-body">')
            out.append('<p>仮想投資 ' + _money(person.get('stake_yen')) + ' ／ 払戻 '
                       + _money(person.get('payout_yen')) + ' ／ 収支 ' + _money(person.get('profit_yen')) + '</p>')
            top = _dict(person.get('top_pick_result'))
            if top:
                out.append('<p><strong>本命の結果（保存値）</strong><br>' + _e(top.get('horse_no')) + ' '
                           + _e(top.get('horse_name')) + ' ／ 着順：' + _e(top.get('finish') or '未記録')
                           + ' ／ 状態：' + _e(top.get('status') or '未記録') + '</p>')
            else:
                out.append(_empty('本命の結果は記録されていません。見送りや着順を推定しません。'))
            winners = _list(person.get('winners'))
            if winners:
                out.append('<p><strong>勝ち馬への予想時評価（保存値）</strong></p><ul>')
                for winner in winners:
                    winner = _dict(winner)
                    score = winner.get('score')
                    out.append('<li>' + _e(winner.get('horse_no')) + ' ' + _e(winner.get('horse_name'))
                               + ' ／ 印：' + _e(winner.get('mark') or '印の記録なし') + ' ／ 評価：'
                               + _e(score if score is not None else '未記録') + '</li>')
                out.append('</ul>')
            else:
                out.append(_empty('勝ち馬への予想時評価は記録されていません。'))
            if person.get('skip_reason'):
                out.append('<p><strong>予想時の見送り理由</strong></p><p class="text-block">'
                           + _e(person['skip_reason']) + '</p>')
            out.append('<details class="provenance"><summary>根拠予想の保存記録</summary><p class="overflow">担当ID：'
                       + _e(identifier or '未記録') + '<br>実行ID：' + _e(person.get('execution_id') or '未記録')
                       + '</p></details></div></details>')
        out.append('<details class="provenance"><summary>この振り返りの保存出典</summary>')
        for key, label in [('forecast_sha256', '予想SHA256'), ('result_source_sha256', '結果原文SHA256'),
                           ('result_normalization_version', '結果正規化版')]:
            out.append('<p class="overflow">' + label + '：' + _e(review.get(key) or '未記録') + '</p>')
        out.append('<p>保存された出典の記載です。この閲覧で出典の再照合や候補の採用は行いません。</p></details></article>')
    return ''.join(out)


def _card_value(record, key, *, types=(str,), unit='', labels=None):
    value = record.get(key, _MISSING_PROVENANCE)
    text = _saved_provenance_value(value, types=types)
    if type(value) in types and value != '':
        return _e(labels.get(value, value) if labels else value) + unit
    return text


def _racecard(card, selected):
    if not isinstance(card, dict) or card.get('binding') != 'MATCHED_SAVED_SOURCE_METADATA':
        return _empty('選択版に対応する保存馬柱を確認できません。別の版や予想から補完しません。')
    out = ['<p class="muted">予想版 v' + _e(selected)
           + ' に対応する保存馬柱です。保存値の表示で、現在の馬場・オッズ・取消情報の確認ではありません。</p>']
    course = card.get('course', _MISSING_PROVENANCE)
    if isinstance(course, dict):
        out.append('<p><strong>コース</strong>：' + _card_value(course, 'surface', labels={
            'TURF': '芝', 'DIRT': 'ダート', 'JUMP': '障害', 'BANEI': 'ばんえい'}) + ' ／ '
            + _card_value(course, 'distance_m', types=(int, float), unit='m') + ' ／ '
            + _card_value(course, 'direction', labels={'LEFT': '左回り', 'RIGHT': '右回り', 'STRAIGHT': '直線'}) + '</p>')
    else:
        out.append('<p><strong>コース</strong>：' + _saved_provenance_value(course, types=(dict,)) + '</p>')
    out.append('<p><strong>馬場状態（保存値）</strong>：' + _card_value(card, 'track_condition') + '</p>')
    runners = _list(card.get('runners'))
    if runners:
        out.append('<p class="meta">保存馬柱 ' + str(len(runners)) + ' 頭。取消・除外も保存状態のまま表示します。表は横にスクロールできます。</p>'
                   '<div class="table-wrap"><table class="saved-runners"><thead><tr>')
        fields = [('frame_no', '枠番', (int,), ''), ('horse_no', '馬番', (int,), ''),
                  ('horse_name', '馬名', (str,), ''), ('jockey_name', '騎手', (str,), ''),
                  ('trainer_name', '調教師', (str,), ''), ('carried_weight', '斤量', (int, float), 'kg'),
                  ('body_weight', '馬体重', (int, float), 'kg'), ('win_odds', '単勝オッズ', (int, float), '倍'),
                  ('status', '出走状態（保存値）', (str,), '')]
        out.extend('<th>' + label + '</th>' for _, label, _, _ in fields)
        out.append('</tr></thead><tbody>')
        for runner in runners:
            runner = _dict(runner)
            out.append('<tr>')
            out.extend('<td>' + _card_value(runner, key, types=types, unit=unit) + '</td>'
                       for key, _, types, unit in fields)
            out.append('</tr>')
        out.append('</tbody></table></div>')
    else:
        out.append(_empty('この保存馬柱に出走馬の記録はありません。予想の馬名や数値から補完しません。'))
    out.append('<details class="provenance"><summary>馬柱の保存出典</summary>')
    for key, label in [('captured_at', '原文取得の保存時刻'), ('source_sha256', '保存sourceSHA256'),
                       ('official_url', '保存元URL')]:
        out.append('<p class="overflow">' + label + '：' + _card_value(card, key) + '</p>')
    return ''.join(out) + '<p>選択版の保存metadataとの対応です。公式原文の再取得・最新性の検証ではありません。</p></details>'


def render_race(detail):
    """Render only archive-provided content; preserve explicit selected versions."""
    detail = _dict(detail)
    race_id = detail.get('race_id', '')
    forecast = _dict(detail.get('forecast'))
    card = _dict(detail.get('card'))
    body = '<div class="toolbar"><a class="back" href="/">← レース一覧</a><form class="version-form" method="get" action="/race">'
    body += '<input type="hidden" name="id" value="' + _e(race_id) + '"><label for="version">保存予想版</label><select id="version" name="version">'
    selected = detail.get('selected_version', forecast.get('version'))
    for version in _list(detail.get('versions')):
        version = version if isinstance(version, dict) else {'version': version}
        value = version.get('version')
        body += '<option value="' + _e(value) + '"' + (' selected' if str(value) == str(selected) else '') + '>v' + _e(value) + ' ' + _e(_label(version.get('phase', ''))) + '</option>'
    body += '</select><button type="submit">この版を表示</button></form></div>'
    body += '<div class="hero"><div><p class="eyebrow">SAVED RACE ARCHIVE</p><h1>' + _e(detail.get('race_name') or race_id) + '</h1>'
    body += '<p class="lede">' + _e(detail.get('date')) + ' · ' + _e(card.get('venue')) + ' · 発走 ' + _time(detail.get('off_at', card.get('off_at'))) + '</p>'
    body += '<p class="meta overflow">' + _e(race_id) + '</p></div><div class="hero-side">' + _badge('表示版 v' + str(selected), 'dark') + '<br>保存 ' + _time(forecast.get('saved_at')) + '</div></div>'
    body += '<div class="notice"><strong>保存原本のレビュー</strong><p>現在表示している予想版と、新聞・精算に使われた版は個別に確認できます。'
    body += '公式情報の最新性・独立対話・予想性能の検証状態を、保存記録の存在から認定しません。</p></div>'
    verification = _dict(detail.get('verification'))
    contract = verification.get('saved_contract', 'NOT_CHECKED')
    body += '<details class="provenance"><summary>保存記録の確認範囲</summary><p>一次・座談会・最終予想：' + _e(_label(contract)) + '</p>'
    body += '<p>整合確認の対象は保存済みの一次予想・座談会・v2 FINALです。現在選択中の版が更新予想でも、更新版の確認済みを意味しません。</p>'
    body += '<p>公式原文の最新性：保存記録の記載のみ。この閲覧で公式原文の再取得・再検証は行いません。</p></details>'
    body += '<nav class="tabs" aria-label="レース詳細"><a href="#racecard">保存馬柱</a><a href="#forecasts">予想・全頭診断</a><a href="#roundtable">座談会全文</a><a href="#papers">新聞</a><a href="#settlements">仮想精算</a><a href="#reviews">振り返り</a></nav>'
    body += '<section id="racecard" class="panel"><h2>選択版の保存馬柱</h2>' + _racecard(detail.get('card'), selected) + '</section>'
    body += '<section id="forecasts" class="panel"><h2>担当別予想と全頭診断</h2>' + _forecasts(forecast) + '</section>'
    body += '<section id="roundtable" class="panel"><h2>編集座談会</h2>' + _discussion(detail.get('roundtable')) + '</section>'
    body += '<section id="papers" class="panel"><h2>保存済み新聞</h2>' + _papers(detail.get('papers')) + '</section>'
    body += '<section id="settlements" class="panel"><h2>仮想精算</h2>' + _settlements(detail.get('settlements')) + '</section>'
    body += '<section id="reviews" class="panel"><h2>保存済み振り返り</h2>' + _reviews(detail.get('reviews')) + '</section>'
    if detail.get('errors'):
        body += '<div class="notice warning"><strong>一部の保存記録を確認できませんでした</strong><p>表示できない記録は補完せず、未確認のまま保持しています。</p></div>'
    return _page(detail.get('race_name') or race_id or 'レース詳細', body)


def render_error(message, status=400):
    return _page('確認が必要です', '<section class="panel"><p class="eyebrow">' + _e(status)
                 + '</p><h1>ページを表示できません</h1><p class="text-block">' + _e(message)
                 + '</p><a class="button secondary" href="/">レース一覧へ戻る</a></section>')
