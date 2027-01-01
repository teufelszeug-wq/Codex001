# PRISM v0.7候補14：JRA出馬表の段階別入口
## 運用順
2027年1月4日は中山・京都各12R、公式番組表では平地23R・障害1R。現時点の予定表を番号・出走馬未確認のまま固定。JRA公式案内では1月2日12:00すぎに馬・枠番号なし出馬表、1月3日10:00すぎに馬・枠番号あり出馬表を公開予定。時刻到達だけで公開とは判定しない。出走予定・注目馬紹介・特別登録だけから確定カードを生成しない。
- 公式出馬表で実際に観測した日時・当該accessD URL・ヘッダー・全行の可視文字列・馬リンク・各行をcapture JSONに保持。日時・レース・コース・番号/枠実セル・馬名・騎手・斤量・履歴の整合を検査。これは可視記録の転記証跡であり、公式配信原文の暗号学的真正性やAIの観測実行を保証するものではない。
- 番号なし確定出走馬はREGISTRATION_UNNUMBERED、枠・馬番は空欄。専用資料原本、予想・券は禁止。番号付き確定は新規保存。公式馬IDが両方で正しく一致しても今回の履歴を上書きせず、参照対応のみ記録。名前だけの一致、ID欠損・矛盾、取消、予定条件変更は区別。番号付きの独立した事実が揃えば、番号なし原本の欠損や同一性不確実を理由に紙面全体を止めない。
- 開催当日の結果・オッズの後付け、未来/重複履歴、非公式URL、別レース、公開予定以前のカードを拒否。取止め・取消は明示された可視行のみ。全頭分の近走がなければ未確認と記録、補完しない。部分血統は公式カードの可視根拠のある項目だけ載せ、欠損は未確認。
- 中央は現行の比較モデル未接続。出馬表確定後に候補10の資料版へ連携し校閲候補を生成する。予想や仮想券、正式発行を作らない。旧原本・NAR処理・精算を変更しない。

## 実行例
環境の同階層に v070_meeting,v069_daily,v068_integration,v068_ingest,v067_specialists,v066_roundtable,PRISM_BETA_v0.6.5 を置き、PYTHONPATHに指定する。現在の実番組計画は jan4_jra_programme_visible.json（Notion候補ZIPに保存）。
```sh
# 予定公開待ち・全24R不足の確認。データ取得は行わない。
python jra_precard_gate_v070.py --plan plan.json --inventory --unnumbered-dir captured_u --numbered-dir captured_n
# 実観測前の空のテンプレート（UNOBSERVED_TEMPLATEのままなら拒否）
python jra_precard_gate_v070.py --plan plan.json --template-race 20270104-JRA-NAKAYAMA-11 --template-stage CONFIRMED_UNNUMBERED
# 実際に公式出馬表が公開されてから可視記録を入力：
python jra_precard_gate_v070.py --plan plan.json --capture source_unnumbered.json --output NEW_GATE_U
# 番号付き公開後。過去の番号なしキャプチャがある場合は追加。
python jra_precard_gate_v070.py --plan plan.json --capture source_numbered.json --stage-capture source_unnumbered.json --output NEW_GATE_N --fact-output NEW_FACT --config /path/to/mpaper_editorial_20261230.json --roster /path/to/roster.json
```
入出力は別ディレクトリ。raw captureはschema prism.jra_visible_precard/v1、capture_kind OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION（公式ページ実観測時だけ）、stage CONFIRMED_UNNUMBERED または NUMBERED_CONFIRMED。source_urlは当該JRA accessD URL、observed_atは実時刻、visible_headingは日付・場・R・時刻・競走名・距離・芝ダートの原観測文字列、visible_table_textは全頭可視文字列を含む記録。observed_countは全観測行数、complete_table_observed/result_fields_excludedは実確認後のみtrue。horsesの各rowにname/status（DECLARED/CANCELLED）/number/frame/jockey/weight/visible_row_text、番号付きはvisible_draw_cells={frame:"1",number:"1"} の実セル記録。公式馬IDが見える時だけofficial_horse_id="JRA:10桁ID"と実際のofficial_horse_urlとvisible_horse_linksの馬名対応。同名だけでは結合しない。近走はpast_runs（date,venue,race,surface,distance,field_size,finish等とvisible_history_text）で可視行に完全対応、最大5走。分からない内容は空欄またはhistory_capture_note（理由）で保存。資料版の生成時も必須項目を確認し、読みやすさ・校閲は別工程。ローカル事実版は原本の報告に限定する。

## 検証
合成13項目＋部分血統2項目＋既存資料版4項目の19試験合格。合成キャプチャはライブ接続不可、実観測済に擬装したモックは外部生成を呼ばず契約だけ試験。旧有馬記念の登録原本21頭→番号付き保存16頭（5除外名）を実比較。ただし旧登録は原文捕捉SHAなしのメタデータで、新ゲートのライブ認証ではない。16頭・近走64、A3 CMYK300dpi 2ページ事実版を既存原本から再現、659文字領域に重なりなし、目視済。原本と予想・券は不変、再発行しない。1/4番組24Rの実予定表を確認したが出走馬は未公開なので0件、未来の番号を作っていない。
