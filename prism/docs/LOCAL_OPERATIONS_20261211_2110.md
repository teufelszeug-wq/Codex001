# PRISM 実運用・21:10 JST継続（2026年12月11日）

実測は[夜のJSON](../reports/local-operations-20261211T2110.json)、朝・15時台は[旧snapshot](LOCAL_OPERATIONS_20261211.md)。性能UNVALIDATED、規則採用0、実購入0、正式PRODUCTION未認定を保持する。

翌12日の高知12R「ファイナルレースＣ３－６記者選抜」12頭と佐賀12R「ＳＡＧＡリベＦＥＶＥＲ１４Ｃ２－６組」14頭を公式raw保存後に実行。各19一次→5議題→19最終、21:13:30.920/21:13:59.991 JST保存で新2R・4版・76ID（各担当4）。全76の保存入力からscores/decisionsを独立再計算一致、raw再parse、capture→一次→会話→最終→発走の順序、人物cache来歴197件、28確率vectorと48未取得理由を照合した。再計算を新実績へ加算しない。

新会話はPROGRAM_ASSEMBLEDの10議題197発言・生本文8,979字。独立LLM実対話/重複除外済訓練とはしない。全発言に人物来歴はあるが、52編集接続発言の単一実行IDが原文ではnullだった。145直接参照と区別し、元会話/最終を変更せず、21:19台に実一次19ID集合へのINPUT_SET_ONLY補注を別保存した。ADDED_POST_FINAL / NOT_ADOPTED_BY_EXISTING_FINALであり、当初から全ID完備だったとはしない。発言者本人のモデル実行も作らない。

この不足を新生成会議で防ぐため、来歴schema v2で全turnのsource_initial_execution_idsを必須化。直接再話は当該一次ID、司会/質問はINITIAL_PANEL_CONTEXTの実一次ID集合を保存する。finalID借用、空/重複/欠落、不完全markerを拒否し、旧4会議370発言は無変更で検証した。回帰はPython1,211件・Node175件、失敗/skip0。旧CI失敗を含む[実証](../reports/ci-verification-20261211.json)は保持。修正38ae8bcのpush/PR全6CI成功、運用統合はPython1,211通常件＋252 native subtestsを別計上、Node175件、失敗/skip0を[新CI実応答](../reports/ci-verification-20261211T2110.json)で確認した。

新新聞2紙14面・PDF2本＋PNG14枚8,474,020 bytesを実生成・全PNG実表示・全文/RTL/全馬名/枠馬番/全19結論/100円券/座談会全文QA後にPRE_DAY発行。高知21:15:49.830991、佐賀21:20:43.563663 JST。高知署名後に来歴不足が判明したため既刊を変えず別訂正receipt、佐賀は補注付き署名を保存した。本文/印/券変更や再描画は0。本紙全頭診断26頭・最終18点×100円/理由付き見送り20件を掲載し、全19の全頭診断494件は台帳保持。朝のメイン2紙を合わせ12/12通常NARは4/24R・152ID・4紙28面、残20Rは未実行。ばんえい12Rは通常モデルへ投入していない。

21:10台の12/6公式結果再取得17Rは全件未提供Pending、エラー0、追加精算/反省0。旧6R7版133反省を取り消さず、77R1,463反省/各担当77件と新Dec6由来114件を今回の入力で確認した。v2/最新一版/全版比較は旧snapshotの別集計を維持する。

21:11台のメイン11R2件のfresh取得は朝のrawSHAと一致し、UPDATE/増刊0。JRA12/12・13の公式indexは再度403で候補0・新予想0、取得不能を差分なしにはしない。Notion計画/人物DBは再認証待ち、進捗draft未送信。篠宮律/りお等のcache確認済み範囲だけ使う。

旧8,890ファイルと学習DB SHAは不変。新167原本を含む14,018,363 bytesの私的forward evidence ZIPを保存し、RAM復元で全167SHA・共有gzip context2件を照合した。DB/全program catalog本体を含まないため全体復旧とはしない。外部添付0。空きは約37.7MBへ減少し、残20Rへ無制限に広げない。M-LOCAL0〜9/PhaseA〜F/R1〜R8、旧中山12の前日締切Critical、JC最新v3原本gate、映像未確認、2026全履歴、7/30日実運用の未達は閉じない。
