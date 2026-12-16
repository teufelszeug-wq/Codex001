# PRISM 12/16 15:30座談会・訓練入力計測

[実測JSON](../reports/local-operations-20261216T1530.json) / [計測仕様](ROUNDTABLE_CORPUS_MEASUREMENT.md) / [CI証拠区分](../reports/ci-verification-20261216T1530.json)。実開始15:16:53 JST、記録作成2026-12-16T15:36:36.211613+09:00。共通config実symlink/Python/gitroot/開始HEAD560/既存lockと実日付`--date 2026-12-16`を照合、起動READY。最新予想主担当の実処理は15:06:39–42で、この訓練入力処理では反復していない。

既存operations座談会について、再利用可能な原本検証付き発言単位集計が無かったため`measure_roundtable_corpus.mjs`を実装した。明示manifestの非空baseline/targetsを全件検証してからstdoutだけへ報告する。通常初版ledger/宣言別contract、current19 roster ID/name/unique executionIDs、Node roundtable validator、UTF8/Unicodeを確認する。欠けた参照を空baselineへ置換せずordinary終了2で止める。ファイル/Python/ネット/DB/モデル書込経路は無い。

原本path/bytes/SHAと元saved/meeting時刻、実測時刻を分けて保持。コピーは検証済initial contentSHA＋canonical meetingJSONで各side内除外し、initial ledger sealは迂回しない。要求raw量とdistinct source量を別記し、完全発言一致だけをbaseline一致優先→対象内重複→最初の未一致へ分割する。Unicode codepoint/UTF8 text bytesの和がrawと一致し、JSONfile bytesとは区別する。NFKC/空白除去/部分再利用/意味的新規性の判定はしない。参照一致は歴史的コピーの証明やcutoff前訓練適格性ではない。

実処理は既存朝2R(KOCHI11/SAGA11)を参照、既存夜2R(KOCHI12/SAGA12)を対象とする限定scope。対象197発言/8,979 codepoints/25,905 UTF8 bytesを、参照一致85発言/3,033字/8,995B、対象内重複6発言/137字/345B、完全一致未検出106発言/5,809字/16,565Bに分け、独立Python再計算と一致した。normal validatorを通した原本8fileのbytes/SHA前後一致、Node出力file0。不正PYTHON/環境configへ依存しない。これは旧測定の参照scopeの8,979/3,396/92/5,491字を置換する再測定ではなく、参照集合を明示した別scopeである。

対象145発言は記録済直接一次ID、52は旧編集null。参照側は127/46で、合わせて旧370turn272直接/98nullを保持する。対象の記録済v2panel ID集合は0で、欠けたID集合を推定・後補完しない。後時刻INPUT_SET_ONLYやpostfinal candidateは読み込まず採用0。人物ID/URL/設定版/元確認時刻等の記録metadataとtextSHAを返し、発言本文をexportしない。新会議/独立対話/モデル更新/訓練量の実績加算は各0。

新Node29件の重点試験成功。UTF8/絵文字/codepoints、空白・正規化しない一致、baseline優先、sourcecopy排除、完全分割、全参照failclosed、legacy null/v2context、宣言、原本文字列のエラーecho抑止を検証した。初回27/28は途中版で最終29へ加算しない。凍結全回帰Python1466通常/Node308、失敗error skip0、source367files SHA `b0fa5bf0b24eb54077ffcde77b70bb7d372ff069f91a7c692850051b578116ce`。29件はsubset、旧18/23/33等を新件数へ再加算しない。nativeはローカル0、開始560 CIの283は旧実証として保持。新HEADの全CIは公開後の実応答を別確認し、1521の刊行CI2失敗も保持する。

このreportはMEASURED_EXACT_TEXT_ONLYで、意味的新規量/部分再利用/訓練適格性/独立対話は未検証、検証済訓練文字数・モデル投入・パラメータ変更・採用0。旧M-DISC DailyGateのwhole-session重複判定と旧qa_roundtable adapterは変更しておらず、100k gateやsamplerへ接続済みとはしない。既存会議をM-DISC move-chainへ合成変換して品質達成へ変えない。

9250正本path/bytes、DB227852288B/SHAed708、lock inode保持を照合し、全9250SHA新検証とはしない。既存171ID/5紙35面/35保存open、未署名KOCHI11attempt01除外、context78R1482各78の09:18readonly確認/採用0/モデル投入0、残4版76反省57候補・95原本を保持。実free18,968,576B、reserve20M/model40M/startup22Mは不変。新予想/ID/UPDATE/DB/精算/反省原本/紙面/実開/署名/会話/訓練/生成API/実購入は各0。

15:06のfresh通常NAR47 prepare容量保留/errors0、JRA12/16–17リンク0/error0はその時刻で保持。47ID一致を馬柱差分なし/全発走前とせず、09:10の当日Critical47と他旧日のCritical/成功を保持し新加算0。旧17rawUNVERIFIEDや旧17Pending12/13 21:09観測、旧Dec2/5/6/JRA72R/157・167ZIPの後取得付替え/再作成/外部添付0。原本/DB/ZIP/baseline/失敗ログ/uniqueGit object削除0。

Notion接続は今回もUNAUTHORIZED、cache元日時2026-11-22T16:23:33.395Z/未確認属性を保持しdraft未送信。篠宮律=編集長司会、りお=新人記者、未確認人格/映像創作0。143d JSONguard/560記事handoffは無変更で、directMarkdownwx/NodeHTML/全adapter/fullDBcatalog/forward復旧は未完。M-LOCAL0～9/PhaseA～F/R1～8全体、旧v4/JCv3 gate・性能改善/採用・正式PRODUCTION/実7・30日を閉じない。
