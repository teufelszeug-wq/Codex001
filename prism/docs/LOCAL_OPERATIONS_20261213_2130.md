# PRISM 12/13 21:30新聞制作継続

[実測JSON](../reports/local-operations-20261213T2130.json)。実開始21:29:47 JST、共通configの実symlink/Python/gitroot/開始HEADa78a4ceと実JST日付`--date 2026-12-13`を照合。開始HEAD全6CI成功と新HEADのCI応答は別の証拠として保存する。

新聞入力のNode出力とpublisherのJSON保存に実サイズ判定を追加した。入力は通常validatorを通した`--stdout-payload`をRAMで受け、identity/schemaを確認したexact UTF8 bytesを保存前に判定する。commandsにはstdout bytes/SHAのみを記録し、payload全文を重複保存しない。通常JSONは一度直列化し、全temp bytes各4096丸め＋metadata概算8192＋共通reserve20Mでtemp open前に確認。既存stateを空きとして差し引かず、unique exclusive tempと新規exclusive link、未公開stateだけatomic replaceを用いる。ENOSPC partialを保持する。

実保存済み佐賀11v2のcard/sourceSHA/capture/発走前保存を照合し、通常Node検証で19担当/5議題・803,449BをRAM出力。実free20,234,240B＜必要20,815,104Bで実保存APIがtyped容量保留となった。安全write fenceは未到達、新temp/file/dir/model/render/view/signature0、DB不変。これは既存入力の再照合とguardの実試験で、新実行ID・予想・紙面・学習量ではない。未取得の当日入力は解析済みにしない。

署名stateにも小JSON実サイズ判定を使う。既刊PUBLISHED拒否とartifact検証が先で、read-only QAをstartup22Mで一律停止しない。保存拒否時は旧PENDINGを保ち、未保存signature/published_atを成功として返さない。secondary JSON保留はprimary decisionを保持し、通常障害が併発すればordinary_errorsを示し終了2、容量だけはINCOMPLETE/終了1。direct Node legacy `--out`は互換維持でPython guardの対象外。収集/モデル/復元/fallbackの別境界、モデル40M/共通reserve20Mは変更していない。

既存canonical9,250file・4,875,946,587Bのpath/bytes/SHAが前後一致、DB SHAed708/context78R1482・各78/quick_checkokを確認。既刊5紙35面/40artifact19,699,775Bと64保存参照が不変。4PRE_DAY28＋RACE_DAY_PRE7、未署名attempt01除外・保存35open記録を保持する。新視覚QA/実開/署名/発行0。旧157/167ZIPも不変で、全DB/catalog backupや欠落archive復旧の証拠ではない。

全4,384Git object ID/refs/reflogs/index/status/dirty SHAを保ったfull repackとfsck成功で221,184Bを回収。物理packは再構成したため旧pack bytes不変とはしていない。原本DB/ZIP/baseline/失敗ログ/unique object削除0。回収の反復で同量が空く保証ではない。

凍結ローカル全回帰Python1448件・Node223件、失敗skip0。ローカルJUnitはnative subtestsの別件数を出さず、開始HEADの統合CIでは283件を通常1431件と別に記録している。新Python17/Node7、重点試験はsubsetで重複加算しない。全試験はソフト検証で新モデル・紙面・学習量に加算0。過去CI/fixture失敗を保持する。

今回公式取得0。15:41navigation JRA36/通常NAR32/別ばんえい12、21:09旧結果17Pending/error0の実観測は前回保存分として保持し、21:30fresh観測へ再計上しない。旧raw17UNVERIFIEDへ後取得を付替えず、旧09時16Pending＋1未取得も保持。68通常の前日新聞未達と旧Critical/他成功を再加算や遡及変更しない。

新予想/ID/UPDATE/DB/精算/反省原本/紙面/実開/署名/会話/訓練/API/実購入は全0。既存171ID/95反省原本/残DB4版76反省57最新候補/370turnの272直接ID98編集nullと後時刻補注を保持。規則採用0/性能UNVALIDATED、NotionはUNAUTHORIZED再認証待ち・cache元日時/未確認属性を保ちdraft未送信。旧v4五版/JCv3gate・専用ばんえい・全体復旧・未確認人物映像・正式PRODUCTION/実7・30日を閉じない。

公開後21:54台の専用CI確認では初回HEAD1521c159の刊行専用push/PRがModuleNotFoundErrorで失敗した。統合CIは1448通常＋native283別/223Node成功、他CIも成功だが全6成功とはしない。原因はAST fixtureの新helper importに自身のsrc/scripts探索pathが無かったこと。fixture1fileだけを修正し、PYTHONPATH無しのCI同一unittest入口4件とpython -S入口の同じ4件が成功。productionコードと試験件数は不変、旧失敗を消さず、修正版HEADの全6実CIは公開後に別確認する。ローカル全回帰のSHAは初回snapshotの証拠として保持する。
