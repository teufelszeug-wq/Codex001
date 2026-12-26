# 実験Core Engineの実行

Python 3.10以降、標準ライブラリのみ。B0の過去資料解析だけは旧runbookのlxml/Linux条件を参照。

```bash
cd prism
python3 scripts/verify_phase_b.py --out /path/to/new/audit
python3 scripts/run_core_engine.py --raw observations.json --market market.json --calibration calibration.json --locked-at 2026-01-01T09:55:00+09:00 --out /path/to/new/run
```

入力の最小例を作る正本は `tests/engine/fixture.py` の `observations_fixture()`、
`calibration_fixture()`、`market_fixture(lock)`。いずれも架空入力と明示している。
例の年月日は外部データ取得時刻ではない。

RAW JSONは `prism.engine.observations/v1`、正規化済みは `prism.engine.raw/v1`。
入力sourceはsource_id、available_at、payloadのSHA256を持つ。
`source.content_hash`はsource以外をsort_keys/UTF8/compact JSON化したhash。
sourceの真正性の外部保証は別。全ての日時はUTC offset必須。
horse_id、horse_no、frame_no、barrier_noは別値で、当初のbarrier_countをraceに保持する。

履歴のfinish_positionは過去走のみ。対象raceのresults/win_payouts/odds等は入力契約で拒否。
historyの発生と利用可能時刻、各workout/condition/jockey等の利用可能時刻は固定時刻より前が必要。
SYNTHETIC/歴史再構成/利用可能データという区分を省略しない。

Market JSONは予測lock_hashを参照し、opened_atは固定後、observed_atはopened_at以前。
券種ごとにlegsと下限/上限オッズを指定する。PLACEの着内数はauthorityに基づき明示する。
WINだけの逆オッズ正規化値は市場proxyであって真の確率ではない。
同一券の重複と枠連の馬ID混同は拒否する。

出力はbundle.json。prediction、確率、モジュール欠損、N-Value照合、市場値、買い目候補、
任意の精算を含む。再実行は同一内容だけ許容し、改訂は別ディレクトリに保存する。
結果JSONは完全な券種一覧と予想hashを含む必要があり、不足を外れとして黙って処理しない。

固定100円以外の実投票は行わない。SYNTHETIC bundleからの収益性評価も行わない。

## 各AIの発走前予想

Python 3.10以降、Node.js 22以降。リポジトリのルートで実行する。
公式出馬表のURLを渡し、JRAとNARのどちらかの取得コマンドを使う。

```bash
python3 -m pip install './prism[research]'

python3 prism/scripts/fetch_jra_racecard.py --for-forecast --allow-unframed \
  --url "$PRISM_OFFICIAL_URL" --out ./racecard.json
# NARの場合
python3 prism/scripts/fetch_nar_racecard.py \
  --url "$PRISM_OFFICIAL_URL" --out ./racecard.json

node prism/scripts/run_forecast_panel.mjs --card ./racecard.json --out ./forecasts
```

- 発走前に取得した公式ページで、URLと開催日・場・競走番号を照合する。
  枠番・馬番・馬名は別々に記録する。取消・除外馬は買い目から外す。
- 本紙・りお・専門AI17名がそれぞれの担当分野で実行する。全出走馬の根拠と印を残し、
  買い目は仮想100円単位の単勝。資料が不足する場合は担当者ごとに見送り理由を残す。
  採点は公式出馬表からの簡易モデルで、既存のPhase B実験Core Engineの勝率や校正済み勝率とは別系統。
- JRAの馬番公表前は、公式馬IDで全頭を評価し、`declarations-v1.json` と
  `declarations-roundtable-v1.json` を保存する。この段階の枠番・馬番は空欄で、買い目は保留。
  公表後の出馬表を同じ出力先で処理すると、馬番付き一次版に公表前履歴のハッシュが入る。
- 馬番付きの `v1.json` を保存してから、篠宮律が司会、りおが質問を担当する五議題を
  `roundtable-v1.json` に保存する。全頭診断、本命への反論・回答、各担当の一次買い目を収録する。
  その後の `v2.json` に最終予想、座談会ハッシュ、各担当の一次→最終の差分と理由を保存する。
  座談会の発言は担当別計算の根拠を会話形式に編集したもの。
- `PRE_DAY` はレース日前の予想保存を示す。M-PAPERの発行状況は新聞側で確認する。
  公式払戻は発走後に下記のコマンドで取得・精算する。予測精度は別途評価する。

座談会のMarkdownを出力する。馬番公表前の原稿では `--declarations` を追加する。

```bash
node prism/scripts/render_roundtable.mjs --history ./forecasts \
  --race "$PRISM_RACE_ID" --out ./roundtable.md
```

当日差分は当日に再取得した公式出馬表を用いる。たとえば最終版が `v2.json` なら次の通り。

```bash
node prism/scripts/run_forecast_panel.mjs --card ./racecard-day.json \
  --out ./forecasts --update-from 2
```

`v3.json` に取消・騎手・取得できた単勝オッズ・本命の差分と再計算した買い目を保存する。
`v2.json` と当初の座談会は読み出して参照する。馬場等は採点済み資料を `--evidence` で渡す。
同一の入力で再開する場合は、最初の出馬表JSONを使う。

複数競走の定期処理では、公式出馬表のURLを `--url` で繰り返し渡す。
取得した入力と各版を同じ出力先に保存し、発走時刻順に実行する。次回も同じ出力先を使う。
馬番公表前の保存が完了した競走は、次回に公式出馬表を取り直し、馬番付きになった時点で続きを実行する。
一部の競走が失敗しても他の競走を実行し、最後に成功・保留・エラーをJSONで返す。

```bash
python3 prism/scripts/run_forecast_batch.py --out ./forecasts \\
  --url "$PRISM_FIRST_OFFICIAL_URL" --url "$PRISM_SECOND_OFFICIAL_URL"
```

公式結果と払戻の掲載後に、対象の最終版または当日差分版を指定して精算する。
券種ごとに公式の払戻表を確認し、馬番の並びを区別する券種と区別しない券種を扱う。
結果の取消・除外馬を含む買い目は返還。結果ページに明示された馬番の券種を対象にする。

```bash
python3 prism/scripts/fetch_official_result.py --url "$PRISM_OFFICIAL_RESULT_URL" --out ./result.json --raw-dir ./result-sources
node prism/scripts/settle_forecast.mjs --forecast "./forecasts/$PRISM_RACE_ID/v2.json" --result ./result.json --out ./settlement.json
```

単独の結果取得CLIは、取得前に結果JSONと任意のraw保存先の両方について共通storage policyを確認する。
設定選択は `--config > PRISM_OPERATIONS_CONFIG > XDG/home標準設定`、標準設定がない単独利用は既定reserveを使う。
現行3MB原文上限では共通reserve20MB＋raw/保存用コピー見積6MB＋JSON/一時用1MBで27MBが保守的な目安となる。
不足時は `OFFICIAL_RESULT_NOT_STARTED_DEFERRED_STORAGE` を出力してexit1となり、HTTP取得・rawディレクトリ作成・結果保存を始めない。
既存の結果ファイルやsymlinkも取得前に拒否する。容量は予約されず、後の保存成功を保証しない。
判定する保存先はCLIのcwdから絶対化し、writerが使う同じ場所を調べる。`~/...`を引用して渡した場合のリテラルな保存先も保持する。
`--verify-result` の保存原文検証は読み取り専用のまま、容量判定を行わない。
日次運用は引き続き共通runtimeと既存lockを使用する。このCLIの修正を、低水準の `fetch()` や旧 `prism_ops` 経路の容量保護へ拡張しない。

精算には予想版と保存時刻、取得したページのSHA-256、担当別の100円損益が入る。
結果の時刻は取得時に掲載を観測した時刻。資料側に掲載開始時刻がある場合の代用証明にはしない。

追加の評価資料は `--evidence` で渡せる。JSON配列の各行に `method`、`horse_no`、
`score`（0〜100）、`reason`、`source_url`（HTTPS）、`available_at`（タイムゾーン付き）を記録する。
`method` は `video`、`stable`、`pedigree`、`track_bias`、`weather`、`workout`、`learning`。
提供時点と対象馬を確認し、評価スコアの採点基準を理由に残す。

OpenAI Responses APIを使う場合は、実行環境のシークレットに `OPENAI_API_KEY` を、
環境変数に構造化出力対応モデルの `PRISM_OPENAI_MODEL` を設定し、コマンドに
`--model openai` を追加する。一次版は担当ごとの独立したリクエストで実行する。
最終版には各担当の一次予想と五議題の比較を渡す。各版にレスポンスIDを保存する。

### 公式開催一覧から日次処理する

同じ履歴先を指定すると、公式開催一覧を読み、未確定競走の初回予想、当日差分、
公式払戻による精算、担当別振り返りを順に処理する。

```bash
python3 prism/scripts/run_race_day.py --out ./forecasts --archive ./prism-history-run.zip
```

- 対象期間の基準は日本時間。地方競馬は翌日分まで、中央競馬は木・金曜に日曜分まで確認する。
- JRAの開催選択ページに接続できない場合は、対象開催の公式出馬表を1件
  `--jra-card-seed` で渡す。公式ナビゲーションのリンクから開催場とレース番号を集める。
  レース結果のナビゲーションを読む起点は `--jra-result-seed` で指定できる。
- 当日は枠・馬番と馬名を照合し、取消、騎手、単勝オッズ、馬体重、馬場、発走時刻に
  差分がある競走に限って追記する。既存の最終予想と座談会はそのまま参照する。
- 発走済みの競走は保存済みの最新版を精算し、`post-race-review.json` に
  各担当の本命の着順・勝ち馬の評価・100円単位の損益を保存する。
- 保存済み履歴の復元には `--restore ./previous-run.zip` を使う。同じファイルがあれば
  バイト列を比較する。異なる版で上書きしない。完走前に失敗があった場合も実行結果と
  保存済み履歴をZIPに書き、エラーを返す。対象日を絞るには `--date YYYY-MM-DD`、
  精算だけ実行するには `--mode settle` を指定する。

### 各AIによる全頭評価

API実行の設定状態は次のコマンドで確認する。キーの内容は表示しない。

```bash
node prism/scripts/run_forecast_panel.mjs --check-runtime
```

実行環境の秘密情報として `OPENAI_API_KEY` と `PRISM_OPENAI_MODEL` を設定し、
番号付き公式出馬表から次のコマンドで実行する。

```bash
node prism/scripts/run_forecast_panel.mjs --card ./racecard.json --out ./forecasts --model openai
python3 prism/scripts/run_race_day.py --out ./forecasts --model openai --archive ./next-run.zip
```

- 本紙・りお・専門AI17担当を個別のリクエストで実行する。各担当には公式出馬表の
  過去走、血統、騎手、距離・馬場とその担当に渡された追加資料を提供する。
- APIは全頭の評価点、理由、参照した出典、上位5頭までの印、見送り理由を返す。
  0〜100の担当別評価点を保存する。期待値担当は既存の市場比較も通し、買い目は1点100円。
- 追加資料を使う場合は単体コマンドに `--evidence FILE.json` を渡す。一括・日次処理は
  レース履歴フォルダーの `specialist-evidence.json` を読み込む。上記「外部専門資料」の
  契約に従い、馬番・担当分野・評価・根拠・出典・利用可能日時を付ける。
  映像、取材、馬場バイアス、気象、調教、成長評価は対応する資料がある馬だけ評価する。
  この処理に追加資料の自動収集機能は含まれない。
- 全頭の馬番・馬名、担当資料にある出典、取消・除外、発走前の保存時刻を検証する。
  API拒否、不完全応答、401などは担当別エラーとして返す。一時的な通信障害、429、5xxは
  Retry-Afterと締切を考慮して最大3回試行する。
- 成功した担当は `executions/入力キー/担当ID.json` に保存する。中断後は同じ入力と
  同じ出力先で再実行すると未完了の担当を処理する。ZIPへの保存・復元にも対応する。
  全担当がそろった段階で一次版、五議題の自動編集座談会、最終版を作る。
- 出力には `api_records` と `local_records`、各担当の応答ID・モデル・試行数・トークン数を
  記録する。実APIへの接続と予測精度は、使用する実行環境で確認する。
