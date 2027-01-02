# PRISM 12/26 単独公式結果CLIの保存前容量判定

[集計](../reports/local-operations-20261226T1505.json) / [CI開始snapshot](../reports/ci-verification-20261226T1505.json)。1505は窓名で、実試験・公開・保存の時刻を戻さない。ベータb12の保存閲覧の受入と12:39のPNG証拠補完は既存の当時scopeを保持し、今回再実行しない。

`ENGINE_RUNBOOK`に載っている単独の結果取得CLIは、`fetch()`がrawを保存してから結果JSONを排他的に作成していた。容量が不足していても、その前に取得・raw保存へ進む入口が残っていた。CLIの`--url`処理で共通storage policyを1回読み、結果JSONの親と任意のraw保存先を、どちらも取得前に判定するよう修正した。共通設定の優先順と任意の`--config`を使用する。

現行の3MB原文上限と共通reserve20MBでは、既存の精算用見積を再利用した27MBが各保存先の保守的な目安となる。新規予想の40MBを流用せず、どちらかの保存先が不足すれば、構造化した`OFFICIAL_RESULT_NOT_STARTED_DEFERRED_STORAGE`とexit1で停止する。既存結果ファイル・symlinkも取得前に拒否する。容量予約や保存成功保証ではない。`--verify-result`は読み取り専用のまま、低水準の`fetch()`、observer自身の容量判定、旧`prism_ops`、共通`settle_one`のguard/lockは変更しない。

新7件＋既存結果14件・bounded source10件・精算容量19件の重点50件が成功した。新7は50の内数、旧ベータ66/119等と合算しない。両保存先の独立した不足、取得・mkdir・write前の停止、27MB境界/40MB未満の入口通過、共通reserveの再利用、既存出力の保護、readonly検証の判定省略、実scriptのexit1をRAM・fakeで確認した。修正前の合成失敗と、pytest形式の既存試験を最初にunittestで収集した0件診断を保持し、実日次障害へ付替えない。独立のsource/testレビューは指摘なし。

実15:12:06 JST、既存lock下で修正後CLIの`main()`を実際の共通設定・実容量に通した。既存fixtureの11/8公式形式URLを入力しただけで、identityや原文の再検証ではない。free6,864,896＜27,000,000で取得前の容量保留、fetch/snapshot/parse呼出0、write/network/child/mkdir event0、出力・raw directory作成0、DBstat不変。profile/audit hookは観測のみで、関数や容量決定を置換していない。正常取得・精算・公式情報鮮度の実証へ拡張しない。

別の日次実運用は修正前のb12 cleanで、実15:06:44–53 JSTに共通runtimeへ`--date 2026-12-26 --date 2026-12-27 --mode all --execute`を1回明示した。READY/設定原本4件アクセスVERIFIED→return1/INCOMPLETE、通常navigation117＝当日60＋翌日57は全prepareでfree6,881,280＜40MBの容量保留。通常・探索・forecast errors0/model backend空、raw馬柱保存・全馬柱確認0R、モデル・新予想ID/UPDATE・DB・精算・反省原本・会話・訓練・新聞・実開receipt・署名・生成API・購入・新race dir0。別モデルtarget0は明示2日のnavigation範囲だけで、全開催の有無を推定しない。

15:08:31に同117IDの保存版/PUBLISHED0を既存lock下で照合し、朝09:22と両日のID集合・版・刊行状態が一致した。当日未達60を保持、朝対比Critical追加/解消0。翌日57は27日00:00期限が未超過の未達リスクで、Critical117にしない。朝以前の累計加算差分UNVERIFIEDと他日の既存Criticalを保持し、ID一致を馬柱差分なし・全発走前へ昇格しない。標準7日＋明示2日の保存race directory0/精算行0で、旧Dec12残76反省は範囲外・未処理。

DB227,852,288B stat/既存lock inode266147を保持。新DBSHA・SQL・全9250SHAは0。40MB/20MB/22MB低減・保護削除0、容量回復ではない。凍結source391件と開始HEAD/実UTCJSTは集計を参照。公開集計・CI欄は公開前snapshotで、最終HEAD・新CI・実ログ・保存証拠はPR12とprivate `PRISM-20261226-1505-result-cli-admission-final-sync.json.gz`を優先する。

Notionは再認証待ち、元cache日時と未送信draftを保持する。M-LOCAL/Phase/R全体、正式PRODUCTION・実7/30日・性能・学習採用を閉じない。新規処理は実時計のJST日付、共通設定・正規validator・既存lock・実容量判定から再開する。
