"""Synthetic product rendering checks; no private archive is changed."""
from html.parser import HTMLParser
import unittest

from prism_beta.ui import render_error, render_index, render_race


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.items = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.items.append((tag, dict(attrs)))


class BetaUITest(unittest.TestCase):
    def status(self, **changes):
        return dict(date='2026-12-17', beta_version='0.1.0b3', preflight='READY',
                    free_bytes=15_000_000, required_free_bytes=40_000_000,
                    storage_admitted=False, allow_run=False, csrf='session-secret', job=None, **changes)

    def detail(self):
        return {'race_id': '20261206-JRA-CHUKYO-11', 'race_name': '保存レース',
                'date': '2026-12-06', 'off_at': '2026-12-06T15:40:00+09:00', 'card': {'venue': '中京'},
                'selected_version': 2, 'versions': [{'version': 1, 'phase': 'PRELIMINARY'}, {'version': 2, 'phase': 'FINAL'}],
                'forecast': {'version': 2, 'saved_at': '2026-12-05T03:00:00+09:00', 'records': [
                    {'forecaster_id': f'AGENT-{n}', 'display_name': f'担当{n}', 'specialty': '保存担当分野',
                     'picks': [{'horse_no': 1, 'horse_name': '保存馬', 'mark': '◎'}],
                     'diagnoses': [{'horse_no': horse, 'horse_name': f'保存馬{horse}', 'reason': f'診断{n}/{horse}', 'score': 75}
                                   for horse in range(1, 4)],
                     'tickets': [{'type': 'WIN', 'horse_nos': [1], 'stake_yen': 100}]}
                    for n in range(1, 20)]},
                'roundtable': {'mode': 'PROGRAM_ASSEMBLED', 'topics': [{'title': '全頭診断', 'turns': [
                    {'name': '保存発言者', 'text': '先頭の原文\n二行目'}, {'name': '本紙', 'text': '末尾の原文'}]}]},
                'papers': [{'edition': '20261205T030000Z', 'status': 'PUBLISHED', 'pages': 2,
                            'forecast_version': 2, 'forecast_saved_at': '2026-12-05T03:00:00+09:00',
                            'published_at': '2026-12-05T04:00:00+09:00', 'newspaper_window': 'PRE_DAY',
                            'artifacts': [{'kind': 'pdf', 'token': 'safe-token', 'relative_path': 'paper/report.pdf'},
                                          {'kind': 'png', 'token': 'page-token', 'relative_path': 'paper/report_01.png'}]}],
                'settlements': [{'forecast_version': 1, 'settled_at': '2026-12-06', 'summary': [
                    {'forecaster_id': '担当1', 'stake_yen': 100, 'payout_yen': 0, 'profit_yen': -100}]},
                    {'forecast_version': 2, 'settled_at': '2026-12-06', 'summary': [
                        {'forecaster_id': '担当1', 'stake_yen': 200, 'payout_yen': 300, 'profit_yen': 100}]}]}

    def test_search_date_and_runtime_form_preserve_explicit_inputs(self):
        page = render_index(self.status(), {'races': [{'race_id': 'RID', 'race_name': '保存レース', 'versions': [{'version': 2}],
                          'forecaster_count': 19}], 'total': 1}, query='名"<検索>', date='2026-12-06')
        parsed = Tags(page)
        inputs = [attrs for tag, attrs in parsed.items if tag == 'input']
        self.assertIn({'type': 'search', 'name': 'q', 'placeholder': 'チャンピオンズカップ、CHUKYO…', 'value': '名"<検索>'}, inputs)
        self.assertTrue(any(row.get('name') == 'csrf' and row.get('value') == 'session-secret' for row in inputs))
        forms = [attrs for tag, attrs in parsed.items if tag == 'form']
        self.assertIn({'class': 'run-form', 'method': 'post', 'action': '/run'}, forms)
        self.assertTrue(any(tag == 'button' and 'disabled' in attrs for tag, attrs in parsed.items))
        self.assertIn('15.00 MB', page)
        self.assertIn('40 MB', page)
        self.assertIn('既存の予想・座談会・新聞は引き続き閲覧できます', page)
        self.assertIn('予想が容量不足で保留でも結果反映へ進みます', page)
        self.assertIn('結果反映にも保存容量が必要', page)

    def test_all_19_forecasters_all_diagnoses_and_full_turns_are_retained(self):
        page = render_race(self.detail())
        for number in range(1, 20):
            self.assertIn(f'担当{number}', page)
            for horse in range(1, 4):
                self.assertIn(f'診断{number}/{horse}', page)
        self.assertIn('先頭の原文\n二行目', page)
        self.assertIn('末尾の原文', page)
        self.assertEqual(page.count('class="forecast"'), 19)
        self.assertIn('単勝', page)
        self.assertIn('100円', page)

    def test_forecast_selection_and_each_settlement_version_remain_separate(self):
        page = render_race(self.detail())
        options = [attrs for tag, attrs in Tags(page).items if tag == 'option']
        self.assertTrue(any(row.get('value') == '2' and 'selected' in row for row in options))
        self.assertIn('予想版 1', page)
        self.assertIn('予想版 2', page)
        self.assertIn('複数版をまとめた実績にはしません', page)
        self.assertIn('-100円', page)
        self.assertIn('300円', page)
        self.assertNotIn('合計利益', page)

    def test_saved_reviews_keep_all_people_versions_and_original_attribution(self):
        detail = self.detail()
        detail['reviews'] = [
            {'forecast_version': version, 'reviewed_at': '2026-12-06T06:00:00+00:00',
             'forecast_sha256': str(version) * 64, 'result_source_sha256': 'a' * 64,
             'result_normalization_version': 'synthetic-v1',
             'forecasters': [{'forecaster_id': f'AGENT-{number}', 'name': f'保存担当{number}',
                 'execution_id': f'SYNTHETIC-v{version}-{number}', 'stake_yen': 100,
                 'payout_yen': 0, 'profit_yen': -100,
                 'top_pick_result': {'horse_no': 1, 'horse_name': '本命馬', 'finish': 3, 'status': 'FINISHED'},
                 'winners': [{'horse_no': 2, 'horse_name': '勝ち馬', 'mark': '△', 'score': 0}],
                 'skip_reason': '予想保存時の原文'} for number in range(1, 20)]}
            for version in (2, 3)]
        page = render_race(detail)
        self.assertIn('href="#reviews"', page)
        self.assertIn('id="reviews"', page)
        self.assertIn('予想版 2 の振り返り', page)
        self.assertIn('予想版 3 の振り返り', page)
        self.assertEqual(page.count('class="forecast review"'), 38)
        for version in (2, 3):
            for number in range(1, 20):
                self.assertIn(f'SYNTHETIC-v{version}-{number}', page)
        self.assertIn('着順：3', page)
        self.assertIn('印：△ ／ 評価：0', page)
        self.assertIn('予想時の見送り理由', page)
        self.assertIn('予想保存時の原文', page)
        self.assertIn('a' * 64, page)
        self.assertIn('synthetic-v1', page)
        self.assertIn('この画面で新しく精算・学習・規則の採用を行っていません', page)
        self.assertNotIn('採用済み', page)
        self.assertNotIn('学習済み', page)

    def test_missing_review_results_do_not_infer_skip_winner_or_learning(self):
        detail = self.detail()
        detail['reviews'] = [{'forecast_version': 2, 'forecasters': [
            {'forecaster_id': 'AGENT-1', 'top_pick_result': None, 'winners': None,
             'skip_reason': None, 'stake_yen': 0, 'payout_yen': 0, 'profit_yen': 0}]}]
        page = render_race(detail)
        self.assertIn('本命の結果は記録されていません', page)
        self.assertIn('勝ち馬への予想時評価は記録されていません', page)
        self.assertIn('予想SHA256：未記録', page)
        self.assertNotIn('<strong>予想時の見送り理由</strong>', page)
        self.assertNotIn('採用済み', page)

    def test_untrusted_text_and_tokens_cannot_create_markup_or_external_urls(self):
        detail = self.detail()
        attack = '<script src="https://bad.example/x"></script><img src=x onerror=alert(1)>'
        detail['race_name'] = attack
        detail['forecast']['records'][0]['diagnoses'][0]['reason'] = attack
        detail['roundtable']['topics'][0]['turns'][0]['text'] = attack
        detail['reviews'] = [{'forecast_version': attack, 'forecast_sha256': attack,
            'result_source_sha256': attack, 'forecasters': [{'name': attack,
            'forecaster_id': attack, 'execution_id': attack, 'skip_reason': attack,
            'top_pick_result': {'horse_name': attack, 'finish': attack, 'status': attack},
            'winners': [{'horse_name': attack, 'mark': attack, 'score': attack}]}]}]
        detail['papers'][0]['artifacts'][0]['token'] = '" onmouseover="alert(1)&x=1'
        page = render_race(detail)
        parsed = Tags(page)
        self.assertFalse(any(tag in {'script', 'img', 'iframe'} for tag, _ in parsed.items))
        for tag, attrs in parsed.items:
            self.assertFalse(any(key.startswith('on') for key in attrs))
            for key in ('href', 'src', 'action'):
                if key in attrs:
                    self.assertTrue(attrs[key].startswith(('/', '#')), (tag, attrs))
        self.assertIn('&lt;script', page)
        self.assertIn('token=%22+onmouseover%3D%22alert%281%29%26x%3D1', page)

    def test_empty_record_does_not_invent_a_forecast_paper_or_settlement(self):
        page = render_race({'race_id': 'R', 'selected_version': None})
        self.assertIn('保存予想はありません', page)
        self.assertIn('座談会は保存されていません', page)
        self.assertIn('保存済み新聞はありません', page)
        self.assertIn('精算は保存されていません', page)
        self.assertIn('振り返りは保存されていません', page)
        self.assertNotIn('100円</', page)

    def test_error_and_session_job_display_are_safe(self):
        self.assertIn('&lt;script&gt;', render_error('<script>'))
        state = self.status()
        state['job'] = {'id': 'session-job', 'status': 'DEFERRED_INSUFFICIENT_STORAGE', 'date': '2026-12-17',
                        'mode': 'forecast', 'summary': {'forecast_execution': 'NOT_STARTED'}, 'error': None}
        page = render_index(state, [])
        self.assertIn('容量不足で保留', page)
        self.assertIn('サーバーの再起動後には引き継がれません', page)
        self.assertIn('/job?id=session-job', page)

    def test_jst_labels_and_running_controls_have_visible_navigation(self):
        state = self.status()
        state['allow_run'] = True
        page = render_index(state, [])
        self.assertIn('href="#run"', page)
        self.assertIn('id="run"', page)
        self.assertIn('閲覧・日次実行', page)
        self.assertNotIn('新規予想は容量不足で保留', page)
        detail = self.detail()
        detail['forecast']['saved_at'] = '2026-12-04T19:00:00+00:00'
        page = render_race(detail)
        self.assertIn('2026/12/05 04:00 JST', page)
        self.assertIn('v2 最終予想', page)

    def test_contract_scope_does_not_promote_selected_update_or_fresh_source(self):
        detail = self.detail()
        detail['selected_version'] = 3
        detail['versions'].append({'version': 3, 'phase': 'UPDATE'})
        detail['verification'] = {'saved_contract': 'VERIFIED_SAVED_HANDOFF_CONTRACT'}
        page = render_race(detail)
        self.assertIn('表示版 v3', page)
        self.assertIn('保存済み一次・座談会・FINALの整合確認', page)
        self.assertIn('更新版の確認済みを意味しません', page)
        self.assertIn('公式原文の再取得・再検証は行いません', page)


if __name__ == '__main__':
    unittest.main()
