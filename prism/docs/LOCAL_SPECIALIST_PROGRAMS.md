# API不要の担当別予測プログラム

19担当は `local_specialist_programs.mjs` の別々の評価関数と入力投影を実行する。
共通の完成スコアを名前だけ変えて配布する処理ではない。
確率校正・予測精度・長期収益性の検証が完成したとは扱わない。

## 実行と区分

`forecastSpecialist({ agent, card, evidence, now, phase, localProgram: true })` で明示選択する。
外部モデルとの同時選択は拒否する。APIキー・HTTP呼出し・モデルのダウンロードは不要。
既存の `local_rules` と任意の `openai` 実行は互換経路として保持する。

新しい経路の記録には次を残す。

- `mode=independent_specialist_program`、`independent_execution=true`、`provider=local_program`
- `execution_id`、開始・終了時刻、専門method、`program_id`、`program_version`
- 実装ソースと担当関数・入力仕様から算出した `implementation_sha256`
- 専門入力の投影・モデル版・実行段階から算出した `input_sha256`
- 入力出典 `input_sources`、全頭の診断原本、印・100円買い目または見送り理由
- `validation.level=STRUCTURAL_REGRESSION`、`predictive_performance=UNVALIDATED`

この区分は独立した専門プログラムの実行を意味する。独立したLLMの人格・自由発話や、
学習済みモデルの性能認定とは区別する。資料不足による見送りもプログラム実行だが、
有効な専門採点や本命提示の件数とは分ける。
API応答IDはこの経路では作らず、要求しない。

## 担当別に異なる入力と判断

| method | 主な入力 | 実装した判断・限界 |
| --- | --- | --- |
| editorial | 公式評価・近3走・距離実績 | 本紙の総合参考式。校正済み勝率ではない |
| reporter | 前走・近距離実績・公式評価 | 前走を重く見る比較。実取材の代用ではない |
| statistics | 同馬場の過去レーティング2件以上 | 平均からばらつきを控除する安定性比較 |
| ability | 公式評価・同馬場の最高レーティング | 現在評価と到達実績を比較。馬体は未観察 |
| course | 同場・同馬場・距離差200m以内の成績 | 同場実績を優先。形状効果の因果推定ではない |
| jockey | 同じ馬と騎手の同馬場実績 | 組合せ実績を比較。騎手全体評価ではない |
| pace | 全馬の先頭歴・序盤順位・当該馬近走 | 先頭歴3頭以上で序盤位置の有利不利を反転。通過順位60%未満は見送り |
| position | 当該馬の最初の通過順位 | 頭数で正規化した序盤位置。ゲート反応計測とは区別 |
| sectional | 同馬場・近距離の上がり3F | 平均上がりの比較。馬場・展開補正は未実施 |
| state | 前走日・前走着順 | 35日を中心とする間隔の参考式。調整過程の実測ではない |
| value | 全頭の本紙参考評価・単勝オッズ | softmax参考確率と試算払戻倍率。未校正と表示 |
| longshot | 単勝10倍以上・近距離成績・近走・評価 | 人気薄だけを対象に条件実績を比較 |
| pedigree | 父名・同父の別出走馬の近距離実績 | 当該馬を除く比較が2件未満なら見送り。産駒全体の推定ではない |
| video | 確認区間・発馬・進路・反応の観察評価 | 個別観察を2:3:5で比較。URL発見や一般scoreだけでは採点しない |
| stable | 状態・発言の具体性・信頼性 | コメント状態評価を具体性と信頼性で調整 |
| track_bias | 内外適合・脚質適合・標本信頼性 | 開催別適合を信頼性に応じて中立へ縮小 |
| weather | 湿潤適性・予報湿潤度・予報信頼性 | 予報との一致度を比較。ばんえいは別の軽馬場適性を必須とする |
| workout | 時計・動き・負荷の評価 | 条件を揃えた各観察を4:4:2で比較 |
| learning | 検証済み改善規則・時系列成績・適用量 | BrierとLog Lossが共に改善した過去規則だけ最大5点を適用 |

## 専門資料の構造

既存の `method`、`horse_no`、`score`、`reason`、`source_url`、`available_at` を保持し、
この経路では担当ごとの `components` を追加する。各要素は実際の資料から評価した
0〜100の比較値で、未観察の値を補完しない。学習の `adjustment` は増減量で最大±5点に制限する。
比較条件と算出方法は出典側に保存する。

| method | componentsの必須要素 |
| --- | --- |
| video | `start`, `trip`, `response` |
| stable | `condition`, `specificity`, `reliability` |
| track_bias | `lane_fit`, `style_fit`, `sample_reliability` |
| weather | `wet_fit`, `forecast_wetness`, `forecast_reliability`。ばんえいはさらに `light_track_fit` |
| workout | `clock`, `movement`, `load` |
| learning | `base`, `adjustment` |

映像はさらに `observation_status` が `PARTIAL_CONFIRMED` / `FULL_CONFIRMED` /
`PARTIAL_VIEWED` / `FULL_VIEWED` のいずれかで、
`video_interval={start_seconds,end_seconds}` の実確認区間が必要。
`PAGE_ONLY` は採点不可。

学習は `learning_validation` に `status=HOLDOUT_VALIDATED`、競走数 `races`、
`brier_improvement`、`log_loss_improvement`、`validated_at`、`last_race_date` を要求する。
両指標の改善が揃わない候補や当該レース以降の検証は採用しない。
このプログラムは値を宣言しただけで検証済みに昇格させる仕組みではない。
実際の検証原本・学習履歴を別途照合する必要がある。

## 時系列・買い目・試験

取得時点より未来のカード、対象レース当日以降の過去走、未来に利用可能となる補足資料、
当該レース以降を含む学習検証を拒否する。現在カードが持つ公式の過去走履歴は利用できるが、
過去開催時点の公開状況を証明した厳密な時点再現データとは別である。

正式な馬番・枠番号を持つ番号付きカードは、正規化処理が `entry_stage` を省略しても
買い目を保存できる。明示的な `DRAW_CONFIRMED` も従来どおり認める。
`DECLARATIONS`・`UNKNOWN`、枠馬番を確認できない入力は買い目を保留する。

専用Node試験12件が成功。各担当の異なる実装識別、APIを禁止した19担当実行、
上がり・オッズ・展開条件の専門別反応、構造化資料不足、映像の確認区間、
リーク・未来資料拒否、ばんえい別入力、番号付きカードと未枠カード、実装識別改変を検証した。
既存の枠順別買い目試験8件も成功。予測精度や実開催の正式完走を、この件数から認定しない。
