# API不要の公式精算・反省・次回学習

`prism_learning.local_feedback` は既存の公式結果取得器、Node精算器、
`prism_records` の原本保持・時点分離方針を再利用する学習接続部分。
SQLiteの `lf_` 接頭辞の表へ追記し、既存の競走馬・騎手表は変更しない。
ネットワーク・生成AI API・APIキー・追加Python依存は不要。

## 取込

```sh
python prism/scripts/run_local_feedback.py --db /private/prism-feedback.sqlite ingest \
  --forecast /history/RACE/v2.json --result /history/RACE/official-result.json \
  --settlement /history/RACE/settlement-v2.json --card /history/RACE/racecard.json \
  --recorded-at '2026-11-29T17:00:00+09:00'
```

入力は既存の検証済み `prism.forecast_history/v1`、
`prism.official_result/v1`、`prism.official_settlement/v1`。
Nodeの `settle_forecast.mjs` 出力には原本forecast hashとofficial result source hashがある。
この結合と公式URL形式、時刻、馬番・省略しない馬名、担当全件、
単勝の勝馬・払戻、各票100円を再確認する。実HTTP原本の認証を代行するものではない。
渡された予想・結果・精算・出馬表の全JSONも内容hashとともに不変保存する。

同じ予想hash・結果hashは二重計上しない。同じ識別子で内容が変われば拒否する。
公式訂正は新しいsource hashとして追記し、旧版は残す。
as-of照会は各race・担当につき、その時点で知り得た最終予想・最新訂正を1件だけ集計する。
結果公開時刻が不明な資料は保持するが、次回予想への学習入力には出さない。
取込時刻も利用可能時刻の境界に含め、後日取込を過去の利用実績へ遡らせない。

## 指標・馬と騎手の記録

- 固定100円の投資・払戻・損益・回収率・有効票の的中率、開催・馬場・距離別の成績。
- 保存原本の `records[].win_probabilities` が全頭分明示されている場合だけ、
  multiclass Brier、Log Loss、10区分の確率校正を算出する。
  同着は勝馬へ等分のラベル質量、Log Lossの数値床は `1e-15`。
- 評価スコアを後から勝率に変換しない。確率未記録は指標nullと理由。
  取消等で予測対象が変わった場合も確率指標を保留する。
- 各馬に、担当の印・理由・評価・実着順を追記する。公式馬IDがあればauthority付きで参照し、
  なければrace-entry IDとする。馬名だけでは同一馬にまとめない。
- 騎手は公式騎手IDがある場合だけID単位の記録を作る。
  「騎乗馬の結果に関する評価」であり、そのまま騎手の能力評価へ置換しない。

## 次回への読込

```sh
python prism/scripts/run_local_feedback.py --db /private/prism-feedback.sqlite context \
  --as-of '2026-12-05T12:00:00+09:00' --race NEXT-RACE --forecaster RIO-DATA-01
```

現在レース自身、as-ofより後に判明・取込された履歴、時刻不明の履歴を除外する。
返された理由・条件別結果は反省資料であり、無条件な重み変更ではない。

馬・騎手の個別照会は `entity --kind HORSE --id official:JRA:公式馬ID --as-of 時刻`。
`--kind JOCKEY` も利用でき、同じas-of・現在レース除外・担当指定を適用する。
名前だけでは履歴を結合しない。

## ローカル確率校正

```sh
python prism/scripts/run_local_feedback.py --db /private/prism-feedback.sqlite calibrate \
  --forecaster RIO-DATA-01 --as-of '2026-12-05T10:00:00+09:00' \
  --created-at '2026-12-05T10:01:00+09:00'
```

標準では明示勝率を持つ20レース以上の学習群と、その後の未使用10レース以上を必要とする。
各学習結果の利用可能時刻が検証群の最初の予想保存前であることも必須。
温度0.75/1/1.25/1.5/2から学習群のLog Lossだけで1値を選び、後続群で1回検証する。
Log Lossが改善し、Brierが悪化しない場合だけ `VALIDATED_LOCAL_CALIBRATION`。
不足・時点不明・改善なしは未採用候補として記録する。同じ入力の再実行は同じ候補を返す。

`apply_calibration` は採用候補の内容hash、作成時刻、未使用レースを検査して次回確率へ反映する。
単一レースでは採用しない。合成試験の校正成功を本番学習件数へ加えない。

## 既存1月資産

`ENTITY_DATABASE_IMPORT_20261018.json` の過去実績は2,952 races、33,158 entries、
うちJanuary 15,376 entries。Library原本 `prism_entities_verified_20261018.sqlite`
（ID `libfile_4892fa5a9d64819197e37f68ea5b79cf`）の所在を今回確認した。
この作業で再取込・新規学習済みとは扱わない。既存receiptはPRE-certified observations=0。
過去の研究比較コード・残差モデルは保持し、今回の将来利用可能な反省履歴と分ける。

今回の専用試験9件は冪等性、訂正とas-of、時刻不明の隔離、100円・原本結合、
欠けた確率、同着、学習/検証分離、後日取込の隔離、CLIを確認する。
