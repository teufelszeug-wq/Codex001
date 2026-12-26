# PRISM 12/12 21:40統合監査・DB再開経路修正

[実測JSON](../reports/local-operations-20261212T2140.json)。実開始21:44:46 JST。共通設定symlink先・cwd/git root・設定Python・HEADを照合し、`--date 2026-12-12`のreport-only preflightで設定原本4件を確認した。開始7eed8f4の全6CI成功も実応答で確認。[21:10実処理](LOCAL_OPERATIONS_20261212_2110.md)の4R5版精算・95反省原本は再作成しない。

欠落していたfeedback取込の書込開始前容量判定を実装した。従来は既存取込の照合でも書込接続を開き、mkdir/schema初期化が先に走った。新処理は読取専用でexact既存IDとinput hashを確認し、一致時は容量probe・書込接続・DDLなしで`created=false`を返す。不一致は原本競合のまま、無関係DBや破損DBを空DBへ置換しない。

新規取込だけ、実際のUTF-8 SQL文字列を一度serializeして再利用し、reserve＋2倍payloadの4096B丸め＋working/journal概算1Mを判定してから書込接続へ進む。これは正確なSQLite増分・容量予約・書込成功保証ではない。standalone API既定reserve20M、精算/復元/feedback CLIは共通設定のreserveを渡し、明示configを旧envより優先。モデル20M+20Mは変更0。[仕様と限界](FEEDBACK_STORAGE.md)を保存した。

予算内判定後のSQLite FULLもtransaction rollback/connection close後に型付き保留として返し、journal/synchronousやpartialを変更・削除しない。DB symlinkは実targetのfilesystemを調べる。context/entity読取は一律停止せず、精算の結果/精算/反省原本は保持して偽のlearning成功receiptを作らない。容量保留だけなら終了1・runtime INCOMPLETE、取得/入力/モデル等の通常エラーがある場合は容量保留へ置き換えない。前段のsource/ZIP展開やcalibration候補書込は別の既存処理であり、このguardの対象をfeedback取込以上へ広げない。

保存済み5FINAL/UPDATE版を、通常の入力・100円券・確率来歴検証を省略せず実照合した。最終probeは21:56台、読取接続5・書込試行0、全5件が容量保留。実SQL payloadは1,315,012〜1,905,232B、必要free概算23,633,728〜24,813,376Bで、共通reserve20Mを維持した実freeに届かない。監査安全用に書込接続をinterceptしたが、到達試行0であり、入力/確率validator・実free判定はbypassしていない。モデル再計算の再照合を新ID/学習量に加算しない。DB SHAと既存14結果/精算/反省原本は不変。

最終凍結sourceの全回帰はPython1,341通常件・Node208件、失敗/skip0。追加はcore28件・入口15件の43件。core重点は既存14件込み42成功、入口と既存運用の結合重点45成功。実SQLiteに人工的なmax_page_countを設定する試験で、予算内判定後のFULLとrollback・旧feedback/context保持を確認した。これは正本DBの障害や新学習実績ではない。途中の全回帰1,340/208成功はreview中に2修正が入ったため別証拠とし、最終sourceの再実行で確定した。エラー文とsymlink試験の修正前ログも圧縮保存。[開始コミットCI](../reports/ci-verification-20261212T2140.json)と公開後の新HEAD実CIを混同しない。

新予想/ID/UPDATE/精算/反省/DB取込/次入力/新聞/実開/会話/訓練/公式取得は各0。現4R9予想版171ID・既刊5紙35面、保存済み95反省原本・未取込76最新候補を保持し、実次入力は77R1,463反省・各77件のまま。旧17Pendingは今回再取得0、新JRA確認0R。旧370turn/98編集null補注、旧v4/JCv3原本gate、NAR20/当日JRA36前日未達・翌日JRA36期限前未実行・旧中山12Criticalと他成功を保持する。

Notion人物DBは今回もUNAUTHORIZED・再認証待ち。計画前回状態/cache版・元確認日時/未確認属性を保持しdraft未送信。旧原本/DB/ZIP/baseline/失敗ログ削除0、旧ZIP再作成/外部添付/API/実購入/規則採用0、性能UNVALIDATED。十分な実DB容量後にguardを通して既存原本を冪等取込し、latest race-agent重複除外と次入力を実確認する。正式PRODUCTION・実7/30日・自動/全DB復旧等の未完は閉じない。
