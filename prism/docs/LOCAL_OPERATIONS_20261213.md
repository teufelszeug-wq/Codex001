# PRISM 12/13 03:10予想・学習継続

[実測JSON](../reports/local-operations-20261213.json)。実開始03:07:35 JST。Cloud実機running/connected、共通設定symlink先・cwd/git root・設定Python・HEADを照合し、古いconfig日付を使わず`--date 2026-12-13`を明示した。開始5db3d47の全6CI成功を実応答で確認。[12/12最終記録](LOCAL_OPERATIONS_20261212_2140.md)は保持する。

空き約19.9MBのため保護対象を削除せず容量を実回収した。`git repack -a -d --keep-unreachable`前後で全4,306 object ID・refs・reflog・index・dirtyファイルSHAが一致。Git重複表現圧縮で3,121,152B、再生成可能fontconfig cache29件整理と合わせ4,280,320B増えた。font本体とCACHEDIR.TAG、原本/DB/ZIP/旧restore baseline/失敗ログは保持。回収量は213,255Bの私的証拠保存前の実free差であり、全量を学習余裕としない。曖昧な旧fixture/verification等は削除しなかった。

この容量で通常guardを通せる佐賀11v2だけを03:16台に実DB取込した。既存card/sourceSHA/capture・結果・100円精算・反省原本を再利用し、通常入力/確率来歴検証を省略していない。新feedback1・agent反省19・entity行342・input original1をappend。旧DB全行の内容SHAが保持され、quick_check=ok、journal DELETE/synchronous2不変。DBは226,435,072→227,852,288Bへ正当に増え、DBファイルSHAは変更された。原本不変とDB byte不変を混同しない。旧292fileと既存14結果/精算/反省原本は不変、新規3fileはportable raw/metadataの同一SHAコピー2件と実learning receipt1件で、新source取得ではない。

再取込は`created=false`。読出し可能な次回contextは78R・1,482反省・各担当78件で19件増えたが、本日の予想へ実投入したモデルは0。規則採用0、性能UNVALIDATED。残り4版76反省原本、latest race-agent57候補は未取込で、必要free概算24,063,808〜24,813,376Bに届かず保留。95反省原本の再生成・精算の二重加算・未保存確率の補完は0。

03:12:16〜03:12:26 JSTの公式navigationはJRA36・通常NAR32（高知12/佐賀11/金沢9）・ばんえい12、error0。全馬柱解析は0で、リンク閲覧を診断/予想/映像解析にしない。共通正本の各raceを確認したところ68通常対象の一次/最終/PUBLISHEDはいずれも0。前日境界12/13 00:00 JSTを過ぎたJRA36・通常NAR32の前日新聞未達を該当項目だけCRITICAL_CONFIRMED_ITEMとした。旧12/12 JRA36/NAR20・旧中山12Criticalと他成功を消さず、後実行は実時刻のRACE_DAY_PRE/POSTとする。

実batchでは80入力を68通常容量保留＋12別モデル対象へ分離。通常対象は40M判定で停止し、raw取得/モデルsubprocess試行0・新race directory0、errors0、終了1/INCOMPLETE。共通reserve20M・モデル20M+20Mを下げていない。全馬柱や実差分は未確認のためUNVERIFIEDで、取得不能/差分なし/モデル失敗へ変えない。

ばんえいを通常予想へ流せたPython/Node経路を修正した。Python scheduler/batch/prepare/stored panel/refreshは取得・通常モデル前に分離し、Node中央APIも推論/API/cache/output前に`BANEI_SEPARATE_MODEL_REQUIRED`で拒否。重複URLで対象件数を水増ししない。既存parser/ledger・独立した汎用精算を保持し、専用ばんえいモデルを実装/実行したとはしない。[境界仕様](BANEI_MODEL_BOUNDARY.md)を保存した。

旧12/6の17結果は03:22:05〜03:22:17 JSTに強制1M上限・21.6M観測予算で実再取得し、全17Pending/error0/未取得0。旧予想rawの現在pathは17件ともUNVERIFIEDのまま、後取得原文で付け替えず追加精算/反省0。12/12の結果4R・5版精算・95反省原本と別scopeに保つ。

最終全回帰はPython1,358通常件・Node216件、失敗/skip0。追加はPython17・Node8、重点は既存込み65/56成功。合成試験・再照合・Git再packを新モデルID/学習量へ加算しない。開始コミットの[CI証拠](../reports/ci-verification-20261213.json)と、新HEAD公開後の実CIは別保存する。

既存4R9予想版171ID・5刊35面（4前日刊28＋当日差分7）、旧370turn/272直接ID/98編集null/後時刻補注を保持。新予想/モデルID/UPDATE/精算/反省原本/新聞/実開/会話/訓練/生成AI API/実購入0。Notion人物DBは再認証待ち、計画前回状態/cache元日時/未確認属性を保持しdraft未送信。新私的索引も完全DB/catalog backupではない。残DB容量・68通常対象・ばんえい専用モデル・旧原本gate・自動全体復旧・映像/性能・実7/30日・正式PRODUCTIONは未完。
