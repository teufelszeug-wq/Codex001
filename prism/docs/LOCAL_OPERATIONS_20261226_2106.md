# PRISM 12/26 夜：単独結果CLIの容量判定先を実保存先に一致

[集計](../reports/local-operations-20261226T2106.json) / [CI開始snapshot](../reports/ci-verification-20261226T2106.json)。2106は窓名で実時刻を戻さない。15時の単独CLI入口guardとベータb12の受入・PNG補足は、それぞれの旧scopeを保持する。

先頭の`~`を引用して`--out`や`--raw-dir`へ渡した場合、writerは`cwd/~/...`へ保存する一方、共通helperの`expanduser()`だけが判定先をホームへ変える欠落をRAMで再現した。別保存先の空き容量で許可される可能性があるため、単独CLIが判定へ渡す保存先をcwdから絶対化し、writerと同じ場所を調べるよう修正した。writer引数・リテラルな`~`の従来の意味、共通helper・設定優先順・reserve・27M見積・readonly検証は保持する。

新2件を含む重点52件が実21:10:53 JSTに成功。CLI9件（旧7＋新2）と既存結果14・bounded source10・精算容量19を含む。旧50やベータ66等と合算しない。RAMのcwd・ホーム役ディレクトリ・モック容量を分け、quoted-tildeの出力先とraw先の両方で実保存先を判定し、取得・mkdir・write前に保留することを確認した。修正前の新2failedと初期draftの合成診断は保持し、実日次の障害へ付替えない。

実21:11:28 JST、既存lock下で修正後CLIのmainを実共通設定・実容量に通した。RAM側の結果出力先は通過し、quoted-tildeのraw先は実writerのworkspaceを調べ、free6,586,368＜27,000,000で容量保留となった。profile/audit hookは観測のみで、関数や容量決定の置換0。両保存先の判定を記録し、fetch/snapshot/parse0、write/network/child/mkdir event0、出力/raw directory作成0、DBstat不変。入力は旧11/8公式形式fixture URLに限り、identity・原文・鮮度や当日レースの結果取得を検証したものではない。正常取得・精算・学習の成功へ拡張しない。

別の日次処理は修正前のHEAD8702052 cleanで、実21:07:01–09 JSTに共通runtimeへ`--date 2026-12-26 --date 2026-12-27 --mode all --execute`を1回明示した。共通設定symlink・設定Python・gitroot・既存lockと実日付を照合し、READY/原本4件アクセスVERIFIED→return1/INCOMPLETE。通常navigation117＝当日60＋翌日57は全prepareでfree6,590,464＜40M容量保留、通常・探索・forecast errors0/model backend空、raw馬柱保存/全馬柱確認0R・モデル/新予想ID/UPDATE/DB/精算/反省原本/会話/訓練/新聞/実開receipt/署名/生成API/購入/新race dir0。別モデルtarget0は今回明示2日のnavigation範囲だけ。

実21:09:03、既存lock下の同117IDは午後15:08のID集合・保存版/PUBLISHED0と一致した。当日未達60を保持し、午後対比Critical追加/解消0。翌日57は27日00:00期限が未超過の未達リスクで、Critical117にしない。朝以前の累計差分UNVERIFIEDと他日の旧Criticalを保持し、ID一致を馬柱差分なし・全発走前へ昇格しない。標準7日＋明示2日の保存race directory0/精算行0、旧Dec12残76反省は範囲外・未処理。

DB227,852,288B stat/lock inode266147を保持、新DBSHA・SQL・全9250SHA0。40M/20M/22M低減・保護削除0。app/UI/archive/security・共通runtime/settle_one/observer/低水準fetch/旧prism_opsは変更しない。新UI全検証・新刊行・実開・署名・容量回復を認定しない。

公開docs/reports/CI欄は公開前snapshot。最終HEAD・新CI実応答/実ログ・保存証拠はPR12とprivate `PRISM-20261226-2106-result-destination-final-sync.json.gz`を優先する。Notionは再認証待ちでcache元日時・未送信draftを保持する。M-LOCAL/Phase/R全体・正式PRODUCTION・実7/30日・性能・学習採用は閉じない。再開時も実JST日付・共通設定・正規validator・既存lockと実容量判定を使う。
