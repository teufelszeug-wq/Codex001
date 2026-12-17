# PRISM 12/12 15:40統合監査・欠落工程補完

[実測JSON](../reports/local-operations-20261212T1540.json)。開始15:38 JST、正本設定のsymlink先・cwd/git root・Python・HEADを実照合し、実時計から`--date 2026-12-12`を明示した。[15:10観測](LOCAL_OPERATIONS_20261212_1510.md)の原記録を保持する。

前回予算不足で未取得だった12/6佐賀9・10・11Rの結果観測を補完した。[観測入口](OFFICIAL_OBSERVATIONS.md)に結果専用の厳しい読取上限を追加し、今回は`--result-max-source-bytes 1000000`を明示。HTTPは上限+1だけ読み、超過をraw保存・decode・parse前に拒否する。無効値は通信前に拒否し、既定3Mと既存JRA呼出の互換性を保持。実際に強制する上限に合わせ観測予算を21.6Mとし、共通reserve20M・モデル20M+20Mは変更していない。予算は容量予約や成功保証ではない。

実取得は15:53:01〜15:53:05 JSTの3件、各原文8,039B。3件とも公式「ご指定のレース成績の情報がありません」をraw・capture時刻・SHA・URL付きで保存し検証した。取得/解析error0、未取得0。前回14件を再取得せず、15:20台の14件と今回3件で17対象のPending観測がそろった。前回時点をfresh17Pendingへ遡及修正せず、同時刻の17件取得とも書かない。追加精算・反省0。旧予想rawの現在pathは今回3件もUNVERIFIEDのまま、保存card/sourceSHA/capture/URLの対応と結果提供観測を分離し、後取得原文で旧入力を付け替えていない。

現行4Rをrace/version別に読取照合した。一次4版・5議題ずつの編集会議・最終4版・更新1版、計9版171固有ID、19固有program1.0.1・各9実行。全171記録に馬番一致の全頭診断と根拠、100円券または理由付き見送りがあり、sourceSHA/captureに合うcardとraw、取得→各モデル実行→発走前保存の時系列が一致。4会議はすべて最終保存より前のPROGRAM_ASSEMBLEDで、独立LLM実対話とはしない。再照合を新予想・新学習量に加算しない。既刊5紙35面のartifact bytes/SHAと既存全頁実開receiptを照合し、今回の再描画・実開・署名発行は0件。

既存292fileとDB SHAは不変。4前日紙28面＋09時当日差分7面、旧370turnの272直接ID/98編集nullと後時刻INPUT_SET_ONLY補注を保持し、既存finalへの採用0。前回取得した4Rの実差分は40Mモデル判定に届かず引き続き保留。今回はJRA/NAR navigation・馬柱の新取得0、新JRA確認0R/新予想0/更新0件。JRA72・通常NAR24/ばんえい12のリンク数は15:20台の既存観測で、全馬柱解析や今回実績へ加算しない。NAR20/当日JRA36の締切未達、翌日JRA36の期限前未実行、旧中山12Criticalと他成功を保持する。

全回帰はPython1,298通常件・Node208件、失敗/skip0。追加17件は取得境界10件と観測7件。結合重点試験48件も成功。非設定Pythonでpytest未導入だった起動2件と、存在しない試験pathを指定した起動1件は収集前失敗としてログを保持し、設定済みPythonの成功で消さない。補助重複20検査は通常件数へ足さない。[コミット別CI](../reports/ci-verification-20261212T1540.json)は開始64122f4の全6成功を確認した記録で、新HEADの実応答は公開後の最終receipt/PRへ別保存する。旧CI依存導入順の失敗も保持する。

Notion人物DBは今回もUNAUTHORIZED・再認証待ち。計画前回状態、cache版/元確認日時/未確認属性を保持し、進捗draftは未送信。原本/DB/ZIP/旧baseline/失敗ログ削除0、旧ZIP再作成0、外部添付0。空き約22MB、API/実購入/規則採用0、性能UNVALIDATED。自動runtime移設・Node HTML再parse・全DB/catalog復旧、旧v4/JCv3原本gate、映像/全履歴・正式PRODUCTION・実7/30日は未完のまま。

次通常21:10は実時計・容量・lock・発走時刻を確認する。未発走だけ新しい実差分を別版へ進め、発走後は実提供された公式結果を保存版に合うcard/sourceSHAで扱う。17Pendingを推測で精算せず、未保存確率も補完しない。
