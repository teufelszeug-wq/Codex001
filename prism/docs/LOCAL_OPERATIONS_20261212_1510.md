# PRISM 12/12 15:10通常回（実開始15:06 JST）

[実測JSON](../reports/local-operations-20261212T1510.json)。[09時snapshot](LOCAL_OPERATIONS_20261212_0910.md)は保持する。実時計から`--date 2026-12-12`を明示、設定symlink/cwd/git root/Python/正本4件を実照合。開始53cfa65のpush/PR全6CI成功を再確認した。

観測helperが常に初版racecardを比較する欠落を修正し、[public observer](OFFICIAL_OBSERVATIONS.md)を追加。共通config/preflightと既存lockを使い、最新保存版のsourceSHA/captureに合うcardを基準にする。未実行stagedを基準へ昇格しない。原文取得とモデル/DB書込を分離し、sourceごとの予算、gzip上限、取得後の実サイズ、raw先保存、ENOSPC後保留、コンパクトstdoutを検査する。モデル用20M+20Mは変更していない。

実観測は15:20:48〜15:21:12 JST。4Rのオッズ46頭を新取得し、高知12の未公表→重、佐賀11/12の未公表→稍重も確認した。高知11の比較基準は実行済v3で馬場重は既に反映済み、今回の新差分はオッズ11頭だけ。初版との比較で同じ馬場更新を重複実行しない。高知12は未実行v3を使わずv2を基準とする。4件とも40Mモデル判定に届かず新raw/gzip観測を保持し保留。新UPDATE/新ID/新紙面/新実開/新会話/新訓練/規則採用/実購入0。

公式navigationはJRA12/12–13の72リンク・通常NAR24/ばんえい12、error0。今回新しく全馬柱を解析した意味ではなく、JRAの新full card/予想0。09時の阪神11・18頭は旧保存分を保持する。既存のNAR20・当日JRA36の締切未達、翌日JRA36期限前未実行、旧中山12Criticalと他成功の判定を変えない。

結果対象17Rのうち14Rを実再取得し、公式未提供Pendingをraw/時刻/SHAで再確認。残3Rは必要23.6Mの観測予算に届かず未取得であり、fresh17Pendingとも取得失敗3とも書かない。17の旧予想は現在pathのrawを確認できずUNVERIFIEDだが、保存card/sourceSHA/captureと公式URLの対応は読める。これは予想未実行の判定ではなく、原文を後取得で付け替えない。独立した結果提供観測は進め、追加精算/反省0。既存77R1463反省・各77件、v2/最新/全版比較は別scopeを維持する。

Nodeにも明示pinned原文resolverを実装。`runForecastPanel({sourceResolver})`は原文/capture検証をモデル・出力作成前に実施し、未指定時の既存動作は維持。ZIP-only167entry/2R/4版76recordを現Node APIで照合し、元pathのread/stat試行0、card変更0、model/output write0。NodeのHTML再parse、自動CLI/runtime移設、全DB/catalog復旧は未完。旧Python検証を新予想実績へ加算しない。

最終全回帰はPython1,281通常件・Node208件、失敗/skip0。観測15caseとNode33caseを追加。途中の観測予算fixtureは旧固定値で1失敗14成功となったため、実際の定数から必要量−1を求める形へ修正し、nofetch/no dirの検査を維持した。初回失敗記録を保持。補助20重複検査と再照合を新実績に加算しない。[コミット別CI](../reports/ci-verification-20261212T1510.json)と公開後の新HEAD実応答は別保存する。

既存292fileとDB SHAは不変。現在4R・9版・171ID・各担当9、PUBLISHED5紙35面（4前日紙28面＋当日差分7面）。旧157/167ZIP再作成0、外部添付0、API0。Notion人物DBは今回もUNAUTHORIZED、計画前回状態/cache版/元日時/未確認属性を保持しdraft未送信。空き約23MB、性能UNVALIDATED、正式PRODUCTION・実7/30日未認定。次通常21:10は実時計・容量・発走/公式結果を確認し、未発走だけ実差分、発走後は提供された公式結果だけを扱う。
