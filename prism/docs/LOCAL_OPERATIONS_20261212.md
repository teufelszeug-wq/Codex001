# PRISM 12/12 03時継続・統合監査

[実測JSON](../reports/local-operations-20261212.json)。直前は[12/11夜の記録](LOCAL_OPERATIONS_20261211_2110.md)。実時計が12/12 03:16 JSTへ進んだため`--date 2026-12-12`へ切替。中断理由自体は未確認で、古いconfig日付に固定していない。

共通正本の12/12高知/佐賀11・12Rは4R・8版・152ID、19固有program1.0.1、4確定紙28面16,080,172 bytesを保持。236原本とDB SHAは不変。今回の新予想/新会話/新紙面/新実開/新反省は0で、再照合を実績へ加算しない。34点×100円と42見送り、全19の診断1,748件は保存済み範囲の値。性能UNVALIDATED、規則採用0、実購入0。

03:22の公式通常NARは24R、ばんえい12Rは別モデル。共通history/papersで残20Rの一次/最終/刊行receiptが存在せず、前日締切が過ぎていることを確認し、当該20項目だけCRITICAL_CONFIRMED_ITEMへ記録した。4Rの前日成功と旧中山12のCriticalを消さず、JRAアクセス不能や他scopeへ失敗を拡大しない。後から実行/発行しても当日窓と実時刻を使い、PRE_DAYへ遡及しない。

4Rの公式rawは取得成功しSHAが全件変化したが、取得・parseできたモデル入力の実差分は0。旧予想のsourceSHA/原文を新rawへ付け替えず、別namespaceに保存した。UPDATE/増刊0。JRA12/12・13indexは再度403、候補0・新予想0。次通常09:10でfresh可否を再確認する。

容量制御の欠落を修正。新規raw/cardの取得・mkdir前とモデル書込前に、既定20,000,000＋20,000,000 bytesの概算を確認する。設定優先順位と明示configの子への継承を保持。既存番号確定card/完了版の再読・fresh観測・精算専用modeは一律停止しない。ENOSPC後は残候補を保留し、原本/partialを消さない。UPDATEを保留した場合も新sourceとstaged cardを残す。保留はerrorsと別のDEFERRED、子の終了1を共通入口のINCOMPLETEとして保持する。実機で既存1再利用＋新規1保留、次に未実行20候補全保留を確認。新規source取得/モデル呼出/新race dirは0、元4R/DB不変。出版renderer自体の容量予約や成功保証まで実装したものではない。[設定と限界](OPERATIONS_RUNTIME.md)。

12/6結果17Rの初回heavy helperはローカル40MiB判定で取得0・容量error17だった記録を保持。source取得とDB精算を分けた軽量処理で実17取得/未提供Pending17/error0を再確認し、追加精算/反省0。旧6R7版133反省、次入力77R1,463反省は別scopeで維持する。

全4会話370発言の272直接参照と98編集接続nullを区別。夜の52補注に加え、朝の46件も03:26台のINPUT_SET_ONLY補注を別保存した。原会話/最終/既刊と前日発行時刻は不変、後時刻補注は最終再採用・新会話・新訓練ではない。今後のv2来歴schemaを過去原本へ書き戻さない。

復旧は、167ファイルのZIPだけから2R・4版のraw/metadata/馬柱/保存sourceSHA/時系列を再照合し、元原文のcontent読取0を実証。ただし元absolute pathを利用不能にすると現production APIは2Rとも拒否する。manifest resolverと全DB/catalog復元を実装済みとはしない。旧v4五版の原文欠落を新sourcefix試験で補完したことにはしない。

最終全回帰はPython1,230件・Node175件、失敗/skip0。任意APIの保存版は要求した`openai:<model>`と完全一致した時だけ再利用する。新しいCLI試験fixtureの必要項目欠落1件は修正し、失敗ログを保持して最終全群を再実行した。補助20検査は重複で加算しない。容量制御本体0e61e51はGitHub push/PRの全6CI成功、統合Python1,229通常件＋252 native subtests別計上・Node175件を実ログで確認した。[コミット別CI証拠](../reports/ci-verification-20261212.json)はこの検証済み本体を指し、追加1試験を含む最新HEADの実応答はPRと最終receiptへ別保存する。

Notion計画/人物DBは今回も再認証待ち、cache版/元確認時刻/未確認属性を保持し進捗draftを保存。private history/DB/PDF/ZIP外部添付0。M-LOCAL0〜9/PhaseA〜F/R1〜R8はJSONのscope別stage、7日/30日連続実運用と正式PRODUCTIONは未認定。空き約32MBのため残20Rを無制限に実行しない。
