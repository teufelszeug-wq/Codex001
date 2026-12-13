# PRISM 12/13 09:10予想・学習継続

[実測JSON](../reports/local-operations-20261213T0910.json)。実開始09:09:36 JST。共通設定symlink/Python/git root/開始HEAD410fd499を照合し、実日付`--date 2026-12-13`と既存lockを使用した。開始HEAD全6CIの実応答を再確認。[03時の実DB取込](LOCAL_OPERATIONS_20261213.md)は別実績として保持する。

公開準備時の実時計は15時台へ進行。15:14:40〜15:14:49 JSTにもnavigationを再取得しJRA36/通常NAR32/ばんえい12・error0を確認、RAMでstageしたreceiptを実gzipサイズ判定後に別保存した。09時観測と区別し、午後の全馬柱/予想/紙面は0。公開・署名時刻を09時へ戻さない。

09:10:40〜09:10:47 JSTの公式navigationはJRA36・通常NAR32・ばんえい12、error0/馬柱解析0。68通常対象は40M判定で保留、raw/model試行0・新race directory0・errors0、終了1/INCOMPLETE。前日新聞未達68項目は03時確認分の継続で再加算しない。未確認馬柱/差分を変更なしへ変えず、後実行は実RACE_DAY_PRE/POSTとする。

09:11:35〜09:11:43 JSTの旧12/6結果再観測は強制HTTP250,000B上限。reserve20M＋raw250k＋gzip100k＋receipt500k＝20,850,000Bを毎取得前に確認し、16実取得で16Pending/error0。最後の旧佐賀11はfree20,848,640Bで未取得。fresh17Pendingやfetch失敗1とは数えず、未取得1件は前回状態を保持。旧予想raw現在path17UNVERIFIEDは付替えず、追加精算/反省0。

保存済FINAL/UPDATE5版を通常入力/100円券/確率来歴検証に通し、佐賀11v2はcreatedFalseで再利用、残4版は容量保留。validator/writer bypass0、書込接続0、DBは03時取込後のSHAのまま。次回読出し可能context78R1482・各担当78、残76版別反省/57最新race-agent候補は未取込。95反省原本の再生成0、新モデル投入0・規則採用0・性能UNVALIDATED。

監査だけで終えず、[校正候補とZIP展開の容量制御](CALIBRATION_AND_RESTORE_STORAGE.md)を実装した。新校正候補は実UTF8 SQL値を一度serializeし、書込接続/DDL/mkdir前に判定。既存候補は容量照会なしで読取専用再利用する。WAL/journal sidecarは接続前の通常エラーで拒否し、immutable/空DBで代用しない。対応はquiescent rollback-journal/DELETE。既存DBはidentity再照合＋mode=rw、SQLiteFULL/ENOSPCだけ型付き保留とし、他エラーや未検証partialを保持する。

ZIPは全選択原文/依存blob/競合を検証後、missing targetだけを実filesystem単位で判定。既存同一抽出は一時書込を省略し、復元中の公式結果再検証を読取専用にして予算外portableコピーを生成しない。ENOSPCでは実部分ファイルを保持し依存工程を停止。明示configをDB再構築・新聞の通常予想・resumeまで伝播し、容量未完は終了1/INCOMPLETEとする。

09:25:03〜09:25:14 JSTの実入力試験は19担当の実DB候補が必要free21,004,096〜21,049,152Bに届かず全19保留、書込接続/候補作成/採用0。既存167原本ZIPは`prism.forward_evidence_bundle/v2`で、汎用checkpoint APIは通常schema errorで拒否し、容量失敗へ置換しなかった。別途167原本（manifest込み168member）の名前/CRC/SHA/bytes/競合を検証した計画へ共有guardを適用。payload29,070,922B・書込概算30,285,824B＋reserve20M＝必要50,285,824Bに対しfree20,598,784Bで保留、新directory/抽出0。これは実計画の容量判定で、forward形式の全復元APIや全DB/catalog復旧の完成ではない。旧ZIP再作成0。

凍結source全回帰はPython1409通常件・Node216件、失敗/skip0。追加51件は校正27・復元24。重点69/92と最後のCLI状態1件は重複加算しない。初回90成功/2fixture不整合は修正し、失敗summary/tool原文を保持。開始410の[CI証拠](../reports/ci-verification-20261213T0910.json)と新HEAD実CIは別保存。試験はRAM上、確認済み再生成bytecodeのみ2件＋再生成分18件を整理。原本/DB/ZIP/baseline/失敗ログ削除0、Git再pack反復0。

今回の新予想/ID/UPDATE/精算/反省原本/DB/次入力追加/新聞/実開/会話/訓練/生成API/実購入は各0。既存4R9版171ID・5刊35面（4PRE_DAY28＋当日差分7）と旧370turn/272直接ID/98編集null/後時刻補注/候補未採用を保持。新聞・監査は同じ台帳を参照。Notion人物DBはUNAUTHORIZEDで、計画前回状態/cache元日時/未確認属性を保ちdraft未送信。旧v4/JCv3gate、ばんえい専用モデル、未確認人物/映像、正式PRODUCTION・実7/30日・性能改善は未認定。
