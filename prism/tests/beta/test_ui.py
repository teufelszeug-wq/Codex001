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


class TurnSources(HTMLParser):
    """Read the visible saved-field rows independently of their HTML layout."""
    def __init__(self, text):
        super().__init__()
        self.disclosures = []
        self.speeches = []
        self.current = None
        self.collect = None
        self.buffer = []
        self.key = None
        self.speech = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'details' and attrs.get('class') == 'turn-provenance':
            self.current = {'rows': {}, 'open': 'open' in attrs}
        elif self.current is not None and tag in {'dt', 'dd'}:
            self.collect, self.buffer = tag, []
        if tag == 'p' and attrs.get('class') == 'speech':
            self.speech = []

    def handle_data(self, text):
        if self.collect:
            self.buffer.append(text)
        if self.speech is not None:
            self.speech.append(text)

    def handle_endtag(self, tag):
        if tag == self.collect:
            value = ''.join(self.buffer)
            if tag == 'dt':
                self.key = value
            else:
                self.current['rows'][self.key] = value
            self.collect = None
        if tag == 'details' and self.current is not None:
            self.disclosures.append(self.current)
            self.current = None
        if tag == 'p' and self.speech is not None:
            self.speeches.append(''.join(self.speech))
            self.speech = None


class BetaUITest(unittest.TestCase):
    def test_saved_index_timezone_overflow_preserves_raw_time_and_other_content(self):
        for stamp in ('9999-12-31T23:59:59-12:00', '0001-01-01T00:00:00+14:00'):
            with self.subTest(stamp=stamp):
                page = render_index(self.status(), {'races': [{
                    'race_id': '20301115-NAR-TEST-01', 'race_name': '保存一覧の本文',
                    'off_at': stamp, 'versions': [{'version': 2}], 'forecaster_count': 19}], 'total': 1})
                self.assertIn('<time>' + stamp + '</time>', page)
                self.assertIn('保存一覧の本文', page)
                self.assertIn('href="/race?id=20301115-NAR-TEST-01"', page)

    def test_saved_detail_timezone_overflow_preserves_raw_times_and_saved_products(self):
        for stamp in ('9999-12-31T23:59:59-12:00', '0001-01-01T00:00:00+14:00'):
            with self.subTest(stamp=stamp):
                detail = self.detail()
                detail['off_at'] = stamp
                detail['forecast']['saved_at'] = stamp
                detail['papers'][0].update(published_at=stamp, forecast_saved_at=stamp)
                detail['reviews'] = [{'forecast_version': 2, 'reviewed_at': stamp, 'forecasters': []}]
                page = render_race(detail)
                self.assertIn('<time>' + stamp + '</time>', page)
                for section in ('papers', 'reviews'):
                    content = page.split('<section id="' + section + '"', 1)[1].split('</section>', 1)[0]
                    self.assertIn('<time>' + stamp + '</time>', content)
                self.assertIn('末尾の原文', page)
                self.assertIn('診断19/3', page)
                self.assertIn('PDFを開く', page)
                self.assertIn('300円', page)

    def test_saved_large_integer_money_keeps_exact_values_and_other_saved_content(self):
        for value in (10 ** 400, -(10 ** 400), 9_007_199_254_740_993):
            with self.subTest(value=value):
                detail = self.detail()
                detail['forecast']['records'][0]['tickets'][0]['stake_yen'] = value
                detail['settlements'][0]['summary'][0].update(stake_yen=value, payout_yen=value, profit_yen=value)
                detail['reviews'] = [{'forecast_version': 2, 'forecasters': [
                    {'forecaster_id': 'AGENT-1', 'name': '保存反省担当',
                     'stake_yen': value, 'payout_yen': value, 'profit_yen': value}]}]
                before = repr(detail)
                page = render_race(detail)
                for section in ('forecasts', 'settlements', 'reviews'):
                    content = page.split('<section id="' + section + '"', 1)[1].split('</section>', 1)[0]
                    self.assertIn(f'{value:,}円', content)
                self.assertIn('診断19/3', page)
                self.assertIn('末尾の原文', page)
                self.assertIn('PDFを開く', page)
                self.assertIn('300円', page)
                self.assertEqual(repr(detail), before)

    def test_saved_integer_probability_overflow_keeps_raw_value_without_inventing_percent(self):
        detail = self.detail()
        value, attack = 10 ** 400, '<script>SYNTHETIC_PROBABILITY</script>'
        detail['forecast']['records'][0]['win_probabilities'] = {
            '1': value, '2': 0.25, '3': None, '4': attack, '5': True}
        before = repr(detail)
        page = render_race(detail)
        content = page.split('<summary>参考勝率（未校正）</summary>', 1)[1].split('</details>', 1)[0]
        self.assertIn('参考勝率の表示範囲外・未確認（保存値：' + str(value) + '）', content)
        self.assertNotIn(str(value) + '%', content)
        self.assertIn('2番 25.00%', content)
        self.assertIn('3番  ／', content)
        self.assertIn('5番 True', content)
        self.assertIn('&lt;script&gt;SYNTHETIC_PROBABILITY&lt;/script&gt;', content)
        self.assertNotIn(attack, page)
        self.assertIn('診断19/3', page)
        self.assertIn('末尾の原文', page)
        self.assertIn('PDFを開く', page)
        self.assertEqual(repr(detail), before)

    def status(self, **changes):
        return dict(date='2026-12-17', beta_version='0.1.0b9', preflight='READY',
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

    def test_saved_card_renders_all_rows_and_keeps_frame_separate_from_horse_number(self):
        detail = self.detail()
        detail['card'] = {'binding': 'MATCHED_SAVED_SOURCE_METADATA', 'venue': '保存競馬場',
            'course': {'surface': 'DIRT', 'distance_m': 1400, 'direction': 'RIGHT'},
            'track_condition': '稍重', 'captured_at': '2030-11-14T08:00:00Z',
            'source_sha256': 'a' * 64, 'official_url': 'https://example.invalid/saved',
            'runners': [{'frame_no': 3, 'horse_no': 9, 'horse_name': '選択版の馬',
                'jockey_name': '保存騎手', 'trainer_name': '保存調教師', 'carried_weight': 56.5,
                'body_weight': 478, 'win_odds': 12.3, 'status': 'ACTIVE'},
                {'frame_no': 4, 'horse_no': 10, 'horse_name': '取消馬', 'status': 'SCRATCHED'},
                {'frame_no': 5, 'horse_no': 11, 'horse_name': '除外馬', 'status': 'EXCLUDED'}]}
        page = render_race(detail)
        card = page.split('<section id="racecard"', 1)[1].split('</section>', 1)[0]
        self.assertIn('href="#racecard"', page)
        self.assertIn('予想版 v2 に対応する保存馬柱', card)
        self.assertIn('ダート ／ 1400m ／ 右回り', card)
        self.assertIn('稍重', card)
        self.assertIn('<th>枠番</th><th>馬番</th>', card)
        self.assertIn('<tr><td>3</td><td>9</td><td>選択版の馬</td>', card)
        for value in ('保存騎手', '保存調教師', '56.5kg', '478kg', '12.3倍', 'SCRATCHED', 'EXCLUDED',
                      '取消馬', '除外馬', 'a' * 64, '2030-11-14T08:00:00Z'):
            self.assertIn(value, card)
        self.assertIn('保存馬柱 3 頭', card)
        self.assertIn('現在の馬場・オッズ・取消情報の確認ではありません', card)
        self.assertFalse(any(tag == 'a' for tag, _ in Tags(card).items))

    def test_unmatched_or_missing_card_does_not_fall_back_to_another_version(self):
        detail = self.detail()
        detail['forecast']['runners'] = [{'horse_name': 'FORECAST_FALLBACK_FORBIDDEN'}]
        detail['latest_forecast'] = {'runners': [{'horse_name': 'LATEST_FALLBACK_FORBIDDEN'}]}
        for value in (None, {}, {'binding': 'UNVERIFIED', 'runners': [{'horse_name': 'UNBOUND_FORBIDDEN'}]}):
            detail['card'] = value
            card = render_race(detail).split('<section id="racecard"', 1)[1].split('</section>', 1)[0]
            self.assertIn('選択版に対応する保存馬柱を確認できません', card)
            self.assertNotIn('FORBIDDEN', card)
            self.assertNotIn('<table', card)

    def test_saved_card_missing_null_and_invalid_fields_are_distinct_and_text_is_escaped(self):
        detail = self.detail()
        attack = '<img src="https://bad.example/x" onerror="alert(1)">'
        detail['selected_version'] = 3
        detail['card'] = {'binding': 'MATCHED_SAVED_SOURCE_METADATA',
            'course': {'surface': 'UNKNOWN_SURFACE', 'distance_m': True, 'direction': None},
            'track_condition': None, 'official_url': attack,
            'runners': [{'frame_no': None, 'horse_no': 0, 'horse_name': attack,
                         'jockey_name': {'private': 'NOT_A_SCALAR'}, 'carried_weight': None,
                         'body_weight': [], 'win_odds': False, 'status': 'UNKNOWN_STATUS'}]}
        card = render_race(detail).split('<section id="racecard"', 1)[1].split('</section>', 1)[0]
        self.assertIn('予想版 v3 に対応する保存馬柱', card)
        for text in ('未記録（項目なし）', '未記録（null）', '型が不正', 'UNKNOWN_SURFACE', 'UNKNOWN_STATUS',
                     '<td>0</td>', '&lt;img'):
            self.assertIn(text, card)
        self.assertNotIn('NOT_A_SCALAR', card)
        self.assertNotIn('0kg', card)
        self.assertNotIn('False倍', card)
        self.assertFalse(any(tag in {'img', 'script', 'iframe'} for tag, _ in Tags(card).items))
        for course, expected in ((None, '未記録（null）'), ([], '型が不正')):
            detail['card']['course'] = course
            card = render_race(detail).split('<section id="racecard"', 1)[1].split('</section>', 1)[0]
            self.assertIn('<strong>コース</strong>：' + expected, card)

    def test_search_date_and_runtime_form_preserve_explicit_inputs(self):
        page = render_index(self.status(), {'races': [{'race_id': 'RID', 'race_name': '保存レース', 'versions': [{'version': 2}],
                          'forecaster_count': 19}], 'total': 1}, query='名"<検索>', date='2026-12-06')
        parsed = Tags(page)
        self.assertIn({'name': 'referrer', 'content': 'same-origin'},
                      [attrs for tag, attrs in parsed.items if tag == 'meta'])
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

    def test_postrace_names_stay_bound_to_their_own_saved_forecast_version(self):
        detail = self.detail()
        detail['versions'].append({'version': 3, 'phase': 'UPDATE'})
        detail['settlements'] = [
            {'forecast_version': version, 'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA',
             'forecast_display_names': {'AGENT-1': f'同版担当v{version}'},
             'summary': [{'forecaster_id': 'AGENT-1', 'display_name': None, 'stake_yen': 100,
                          'payout_yen': 0, 'profit_yen': -100}]}
            for version in (2, 3)]
        detail['reviews'] = [
            {'forecast_version': version, 'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA',
             'forecast_display_names': {'AGENT-1': f'同版担当v{version}'},
             'forecasters': [{'forecaster_id': 'AGENT-1', 'name': None, 'stake_yen': 100,
                              'payout_yen': 0, 'profit_yen': -100}]}
            for version in (2, 3)]
        before = None
        for selected in (2, 3):
            detail['selected_version'] = selected
            detail['forecast'] = {'version': selected, 'records': [
                {'forecaster_id': 'AGENT-1', 'display_name': f'選択版担当v{selected}'}]}
            page = render_race(detail)
            sections = []
            for key in ('settlements', 'reviews'):
                section = page.split(f'<section id="{key}"', 1)[1].split('</section>', 1)[0]
                self.assertIn('同版担当v2', section)
                self.assertIn('同版担当v3', section)
                self.assertNotIn('選択版担当', section)
                sections.append(section)
            if before is not None:
                self.assertEqual(sections, before)
            before = sections

    def test_unbound_or_malformed_postrace_names_keep_the_saved_id(self):
        detail = self.detail()
        cases = [({}, {'AGENT-1': '未結合名'}),
                 ({'forecast_name_binding': None}, {'AGENT-1': '未結合名'}),
                 ({'forecast_name_binding': 'UNVERIFIED'}, {'AGENT-1': '未結合名'}),
                 ({'forecast_name_binding': []}, {'AGENT-1': '未結合名'}),
                 ({'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA'}, None),
                 ({'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA'}, ['未結合名']),
                 ({'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA'}, {'AGENT-1': {'name': '未結合名'}})]
        for binding, names in cases:
            with self.subTest(binding=binding, names=names):
                common = {'forecast_version': 2, 'forecast_display_names': names, **binding}
                detail['settlements'] = [{**common, 'summary': [
                    {'forecaster_id': 'AGENT-1', 'display_name': None, 'name': []}]}]
                detail['reviews'] = [{**common, 'forecasters': [
                    {'forecaster_id': 'AGENT-1', 'name': None, 'display_name': {}}]}]
                page = render_race(detail)
                for key in ('settlements', 'reviews'):
                    section = page.split(f'<section id="{key}"', 1)[1].split('</section>', 1)[0]
                    self.assertIn('AGENT-1', section)
                    self.assertNotIn('未結合名', section)
                    self.assertNotIn('担当1', section)

    def test_postrace_record_names_take_priority_over_bound_forecast_names(self):
        detail = self.detail()
        common = {'forecast_version': 2, 'forecast_name_binding': 'MATCHED_SAVED_FORECAST_METADATA',
                  'forecast_display_names': {'AGENT-1': '補完候補名'}}
        for name_key in ('name', 'display_name'):
            detail['settlements'] = [{**common, 'summary': [
                {'forecaster_id': 'AGENT-1', name_key: '精算自身の保存名'}]}]
            detail['reviews'] = [{**common, 'forecasters': [
                {'forecaster_id': 'AGENT-1', name_key: '反省自身の保存名'}]}]
            page = render_race(detail)
            settlement = page.split('<section id="settlements"', 1)[1].split('</section>', 1)[0]
            review = page.split('<section id="reviews"', 1)[1].split('</section>', 1)[0]
            self.assertIn('精算自身の保存名', settlement)
            self.assertIn('反省自身の保存名', review)
            self.assertNotIn('補完候補名', settlement + review)
            self.assertNotIn('担当1', settlement + review)

    def test_frame_tickets_show_saved_frame_numbers_without_changing_horse_tickets(self):
        detail = self.detail()
        detail['forecast']['records'] = [{'forecaster_id': 'AGENT-1', 'tickets': [
            {'type': 'FRAME', 'frame_nos': [1, 2], 'stake_yen': 100},
            {'type': 'FRAME_QUINELLA', 'frame_nos': [3, 3], 'stake_yen': 200},
            {'type': 'WIN', 'horse_nos': [9], 'stake_yen': 100},
            {'type': 'QUINELLA', 'horse_nos': [9, 12], 'stake_yen': 100}]}]
        page = render_race(detail)
        tickets = page.split('<div class="tickets">', 1)[1].split('</div>', 1)[0]
        self.assertIn('<li>枠連 枠番 1－2 <strong>100円</strong></li>', tickets)
        self.assertIn('<li>枠連 枠番 3－3 <strong>200円</strong></li>', tickets)
        self.assertIn('<li>単勝 9 <strong>100円</strong></li>', tickets)
        self.assertIn('<li>馬連 9－12 <strong>100円</strong></li>', tickets)

    def test_missing_frame_selection_does_not_borrow_horse_numbers(self):
        detail = self.detail()
        for missing in ({}, {'frame_nos': None}, {'frame_nos': []}):
            with self.subTest(missing=missing):
                detail['forecast']['records'] = [{'forecaster_id': 'AGENT-1', 'tickets': [
                    {'type': 'FRAME', 'horse_nos': [7, 8], 'selection': [5, 6],
                     'stake_yen': 100, **missing}]}]
                page = render_race(detail)
                tickets = page.split('<div class="tickets">', 1)[1].split('</div>', 1)[0]
                self.assertIn('枠連 枠番 未記録', tickets)
                self.assertNotIn('7－8', tickets)
                self.assertNotIn('5－6', tickets)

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

    def test_declaration_preview_paper_explains_unnumbered_saved_stage(self):
        detail = self.detail()
        detail['papers'][0].update(status='PROVISIONAL_PUBLISHED', forecast_version=None,
                                   forecast_phase='DECLARATIONS_PREVIEW')
        page = render_race(detail)
        paper = page.split('<section id="papers"', 1)[1].split('</section>', 1)[0]
        self.assertIn('保存予想版：番号付き予想版なし（出走登録段階）', paper)
        self.assertIn('予想段階：出走登録段階のプレビュー', paper)
        self.assertIn('暫定版を発行済み', paper)
        self.assertNotIn('保存予想版：v2', paper)
        self.assertNotIn('最終予想', paper)
        self.assertEqual([attrs['href'] for tag, attrs in Tags(paper).items if tag == 'a'],
                         ['/asset?token=safe-token', '/asset?token=page-token'])
        self.assertIsNone(detail['papers'][0]['forecast_version'])

    def test_paper_unknown_fields_stay_explicit_and_numbered_stages_use_saved_values(self):
        detail = self.detail()
        base = dict(detail['papers'][0])
        base.pop('forecast_version')
        unknown = ({}, {'forecast_version': None, 'forecast_phase': None},
                   {'forecast_version': [2], 'forecast_phase': {'phase': 'FINAL'}},
                   {'forecast_version': True, 'forecast_phase': 'FUTURE_FINAL'},
                   {'forecast_version': 0, 'forecast_phase': []})
        for fields in unknown:
            detail['papers'] = [dict(base, **fields)]
            paper = render_race(detail).split('<section id="papers"', 1)[1].split('</section>', 1)[0]
            self.assertIn('保存予想版：未確認', paper)
            self.assertIn('予想段階：未確認', paper)
            self.assertNotIn('番号付き予想版なし', paper)
            self.assertNotIn('最終予想', paper)
        for version, phase, label in ((1, 'INITIAL', '一次予想'), (2, 'FINAL', '最終予想'),
                                      (3, 'UPDATE', '更新予想')):
            detail['papers'] = [dict(base, forecast_version=version, forecast_phase=phase)]
            paper = render_race(detail).split('<section id="papers"', 1)[1].split('</section>', 1)[0]
            self.assertIn('保存予想版：v' + str(version), paper)
            self.assertIn('予想段階：' + label, paper)
        detail['papers'] = [dict(base, forecast_version=2, forecast_phase=None)]
        paper = render_race(detail).split('<section id="papers"', 1)[1].split('</section>', 1)[0]
        self.assertIn('保存予想版：v2', paper)
        self.assertIn('予想段階：未確認', paper)
        self.assertNotIn('最終予想', paper)
        detail['papers'] = [dict(base, version=4, forecast_phase='UPDATE')]
        paper = render_race(detail).split('<section id="papers"', 1)[1].split('</section>', 1)[0]
        self.assertIn('保存予想版：v4', paper)
        self.assertIn('予想段階：更新予想', paper)
        detail['papers'] = [dict(base, version=4, forecast_version=None, forecast_phase='<img src=x>')]
        paper = render_race(detail).split('<section id="papers"', 1)[1].split('</section>', 1)[0]
        self.assertIn('保存予想版：未確認', paper)
        self.assertIn('予想段階：未確認', paper)
        self.assertNotIn('<img', paper)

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
        error_page = render_error('<script>', 404)
        self.assertIn('&lt;script&gt;', error_page)
        self.assertNotIn('<script>', error_page)
        self.assertIn('/', [attrs.get('href') for tag, attrs in Tags(error_page).items if tag == 'a'])
        self.assertIn('レース一覧へ戻る', error_page)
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

    def source_detail(self, turn):
        detail = self.detail()
        detail['roundtable'] = {'mode': 'PROGRAM_ASSEMBLED', 'topics': [{'title': '保存議題', 'turns': [turn]}]}
        return detail

    def test_legacy_turn_keeps_direct_ids_cache_times_and_original_speech_separate(self):
        text = ' 保存原文の先頭\n二行目  末尾 '
        turn = {'turn_id': 7, 'name': '保存発言者', 'speaker_id': 'SPEAKER-OLD',
                'character_id': 'CHARACTER-OLD', 'generation_mode': 'PROGRAM_ASSEMBLED',
                'execution_id': 'legacy-turn-execution', 'text': text,
                'character_provenance': {'canonical_page_url': 'https://www.notion.so/saved-page',
                    'settings_version': 'settings-old', 'profile_status': 'SAVED_PROFILE', 'voice_status': 'UNVERIFIED',
                    'profile_snapshot': {'source_checked_at': '2026-11-22T16:23:33.395Z'},
                    'role_snapshot': {'captured_at': '2026-11-22T16:24:00+00:00'},
                    'operational_contract': {'version': 'contract-old'},
                    'source_access': {'mode': 'CACHE', 'live_status': 'UNAUTHORIZED', 'observed_at': None}},
                'evidence_basis': {'kind': 'INITIAL_FORECAST', 'initial_sha256': 'a' * 64,
                    'initial_saved_at': '2026-12-11T03:00:00+09:00', 'initial_execution_id': 'legacy-initial-direct'}}
        page = render_race(self.source_detail(turn))
        parsed = TurnSources(page)
        self.assertEqual(parsed.speeches, [text])
        self.assertEqual(len(parsed.disclosures), 1)
        self.assertFalse(parsed.disclosures[0]['open'])
        rows = parsed.disclosures[0]['rows']
        self.assertEqual(rows['発言に保存された実行ID'], 'legacy-turn-execution')
        self.assertEqual(rows['直接参照の一次予想実行ID'], 'legacy-initial-direct')
        self.assertEqual(rows['プロフィール出典確認時刻'], '2026-11-22T16:23:33.395Z')
        self.assertEqual(rows['役割情報の取得時刻'], '2026-11-22T16:24:00+00:00')
        self.assertEqual(rows['アクセス状態の観測時刻'], '未記録（null）')
        self.assertEqual(rows['登録ページURL（保存文字列）'], 'https://www.notion.so/saved-page')
        self.assertEqual(rows['発言の生成方式'], 'PROGRAM_ASSEMBLED')
        self.assertIn('プログラムが構成した座談会', page)
        self.assertIn('現在のNotion設定、新しい取得・検証、学習や採用を示しません', page)
        self.assertFalse(any(attrs.get('href', '').startswith('https:') for tag, attrs in Tags(page).items))

    def test_legacy_null_direct_id_and_absent_context_are_not_backfilled(self):
        turn = {'turn_id': 8, 'name': '編集発言', 'text': '編集原文を維持。',
                'generation_mode': 'PROGRAM_ASSEMBLED',
                'character_provenance': {'source_access': {'mode': 'CACHE', 'live_status': 'UNAUTHORIZED', 'observed_at': None}},
                'evidence_basis': {'kind': 'EDITORIAL', 'initial_execution_id': None}}
        page = render_race(self.source_detail(turn))
        parsed = TurnSources(page)
        rows = parsed.disclosures[0]['rows']
        self.assertEqual(parsed.speeches, ['編集原文を維持。'])
        self.assertEqual(rows['発言に保存された実行ID'], '未記録（項目なし）')
        self.assertEqual(rows['直接参照の一次予想実行ID'], '未記録（null）')
        self.assertEqual(rows['出典範囲（保存値）'], '未記録（項目なし）')
        self.assertEqual(rows['記録された一次予想ID集合（保存値）'], '未記録（項目なし）')
        self.assertEqual(rows['プロフィール出典確認時刻'], '未記録（項目なし）')
        self.assertEqual(rows['アクセス状態の観測時刻'], '未記録（null）')
        self.assertNotIn('INITIAL_PANEL_CONTEXT', page)
        self.assertNotIn('legacy-turn-execution', page)

    def test_modern_panel_context_does_not_become_a_direct_id_or_adoption(self):
        turn = {'turn_id': 'turn-modern', 'name': '文脈参照の発言者', 'text': '保存された文脈発言。',
                'generation_mode': 'INDEPENDENT_LLM', 'execution_id': 'modern-turn-execution',
                'evidence_basis': {'kind': 'INITIAL_PANEL', 'initial_execution_id': None,
                    'source_scope': 'INITIAL_PANEL_CONTEXT',
                    'source_initial_execution_ids': ['context-initial-A', 'context-initial-B']}}
        page = render_race(self.source_detail(turn))
        parsed = TurnSources(page)
        rows = parsed.disclosures[0]['rows']
        self.assertEqual(parsed.speeches, ['保存された文脈発言。'])
        self.assertEqual(rows['発言の生成方式'], 'INDEPENDENT_LLM')
        self.assertEqual(rows['発言に保存された実行ID'], 'modern-turn-execution')
        self.assertEqual(rows['直接参照の一次予想実行ID'], '未記録（null）')
        self.assertEqual(rows['出典範囲（保存値）'], 'INITIAL_PANEL_CONTEXT')
        self.assertIn('context-initial-A', rows['記録された一次予想ID集合（保存値）'])
        self.assertIn('context-initial-B', rows['記録された一次予想ID集合（保存値）'])
        self.assertIn('この発言の直接参照IDや予想の採用を示しません', page)
        self.assertIn('一覧からIDを割り当てません', page)
        turn['evidence_basis'].update(source_scope='SPEAKER_FORECAST', initial_execution_id='saved-direct-A',
                                     source_initial_execution_ids=['saved-direct-A'])
        direct_page = render_race(self.source_detail(turn))
        direct_rows = TurnSources(direct_page).disclosures[0]['rows']
        self.assertEqual(direct_rows['直接参照の一次予想実行ID'], 'saved-direct-A')
        self.assertEqual(direct_rows['出典範囲（保存値）'], 'SPEAKER_FORECAST')
        self.assertEqual(direct_rows['記録された一次予想ID集合（保存値）'], 'saved-direct-A')
        self.assertNotIn('文脈の入力集合です', direct_page)

    def test_turn_provenance_rejects_malformed_containers_and_escapes_scalar_urls(self):
        attack = '<script src="https://bad.example/x"></script><img src=x onerror=alert(1)>'
        turn = {'name': '保存名', 'text': '本文は変更しません。', 'turn_id': {'hidden': 'DO_NOT_SHOW_TURN_OBJECT'},
                'speaker_id': ['DO_NOT_SHOW_SPEAKER_LIST'], 'character_id': attack,
                'generation_mode': True, 'execution_id': ['DO_NOT_SHOW_TURN_ID'],
                'character_provenance': {'canonical_page_url': 'https://bad.example/' + attack,
                    'settings_version': {'private': 'DO_NOT_SHOW_VERSION'}, 'profile_status': attack,
                    'voice_status': False, 'profile_snapshot': ['DO_NOT_SHOW_PROFILE'], 'role_snapshot': None,
                    'operational_contract': False, 'unknown_field': 'DO_NOT_SHOW_UNKNOWN',
                    'source_access': {'mode': attack, 'live_status': ['DO_NOT_SHOW_LIVE'], 'observed_at': attack}},
                'evidence_basis': {'kind': ['DO_NOT_SHOW_KIND'], 'initial_sha256': {'x': 'DO_NOT_SHOW_SHA'},
                    'initial_saved_at': attack, 'initial_execution_id': {'x': 'DO_NOT_SHOW_DIRECT'},
                    'source_scope': 'INITIAL_PANEL_CONTEXT',
                    'source_initial_execution_ids': [attack, {'x': 'DO_NOT_SHOW_CONTEXT'}, None, True]}}
        page = render_race(self.source_detail(turn))
        rows = TurnSources(page).disclosures[0]['rows']
        self.assertEqual(rows['発言ID'], '型が不正（保存値は表示しません）')
        self.assertEqual(rows['発言の生成方式'], '型が不正（保存値は表示しません）')
        self.assertEqual(rows['プロフィール出典確認時刻'], '型が不正（親項目がobjectではありません）')
        self.assertEqual(rows['役割情報の取得時刻'], '未記録（親項目がnull）')
        self.assertEqual(rows['直接参照の一次予想実行ID'], '型が不正（保存値は表示しません）')
        self.assertEqual(rows['登録ページURL（保存文字列）'], 'https://bad.example/' + attack)
        self.assertIn('未記録（null）', rows['記録された一次予想ID集合（保存値）'])
        self.assertNotIn('DO_NOT_SHOW_', page)
        self.assertIn('&lt;script', page)
        for tag, attrs in Tags(page).items:
            self.assertNotIn(tag, {'script', 'img', 'iframe'})
            self.assertFalse(any(key.startswith('on') for key in attrs))
            for key in ('href', 'src', 'action'):
                if key in attrs:
                    self.assertTrue(attrs[key].startswith(('/', '#')), (tag, attrs))


if __name__ == '__main__':
    unittest.main()
