# PRISM 12/16 09:30新聞・座談会継続

[実測JSON](../reports/local-operations-20261216T0930.json) / [CI証拠の区分](../reports/ci-verification-20261216T0930.json) / [記事引継ぎ仕様](ROUNDTABLE_ARTICLE_HANDOFF.md)。実開始09:32:41 JST、記録作成2026-12-16T09:44:01.879824+09:00。共通config実symlink/Python/gitroot/開始HEAD143d/既存lockと実JST日付`--date 2026-12-16`を照合し起動READY、日次予想の反復実行はしていない。

補完対象は補助Markdown記事`render_roundtable.mjs`であり、新聞HTML/PDF/PNGではない。以前はv2のhash/previous/会議digestだけを照合し、`post_roundtable`が欠ければ最終節を省略し、不整合な保存比較もそのまま表示できた。一次/最終の通常ledger contract、current rosterの全19 ID/name・非空unique実行ID、v1→会議→v2のhashと時刻を出力前に確認するよう修正した。会議と最終の同時刻は許容し、validな別snapshotへ過剰なoff/runner同一制限を追加していない。

保存済比較は実final.recordsからの`compareFinalForecasts`とJSON意味で完全一致を必須化する。undefined任意項目の保存時省略やobject key順は互換を保ち、配列順や値は保つ。不一致・欠落はordinary errorで止め、再計算値や後時刻candidateを原本へ追記/採用しない。宣言previewは別branchとしてv2必須化しない。

新`--stdout-article`は`--out`と排他で、旧記事と同じUTF8 bytesをファイル/Python/config/容量probe無しで返す。通常成功のsilent出力とordinary stderr/終了1を保持。直接Markdown `--out`のwx容量guardは未完として明示し、143dの新聞入力JSON guardは無変更。これをHTML/全adapterの容量対応済みとはしない。

保存4Rのv1/会議/v2 FINALを既存lock下で実CLI stdout照合し、各19・計76比較行、各5議題が旧formatterとexact bytes一致した。15,875/16,727/17,327/19,796B、計69,725 UTF8 bytes。12原本のSHA/bytesが前後一致し、参照152ID・旧20議題/370turnを新実績へ加算しない。KOCHI11 v3 UPDATEと後final候補は別scopeのまま。不正PYTHON/環境configにも依存せずNode新出力file0、新会話/訓練/紙面/実開/署名0。公式馬柱fresh確認は0Rで、保存ledger検証を新raw照合へ付替えない。

重点Node33件成功、欠落/改変比較、duplicate/missing/unknown担当・実行ID、診断/券/時刻/chain異常、JSON互換、宣言、排他、既存wx不変を検証した。凍結全回帰Python1466通常/Node279、失敗error skip0、source364files SHA `f8bf9bfda94a1569336de00f6e3571cc58a63e9beb23a889383130c81d942c01`。33件はsubsetで、前回18Python/23Nodeや既存stdout7を新件数へ再加算しない。native別件数はローカル0、開始143d CIの283はその実時刻で保持する。新sourceのCIは公開後の実応答を別保存。初回1521刊行CI2失敗と143dまでの修正履歴は保持する。

実free19,410,944Bは新聞startup22M/モデル40Mを下回り、policy reserve20Mを下げていない。09:10の通常NAR47容量保留/errors0、JRA12/16–17リンク0/error0、当日47前日紙未達は前回実観測であり、当回再取得・予想再実行・Critical再加算0。旧各日のCriticalと他成功を保持し、12/15未観測運用を再構成しない。後刊行は実RACE_DAY_PRE/POST、PRE_DAYへ遡及しない。

9250正本path/bytes、DB227852288B/SHAed708、lock inode不変を再照合した。全9250SHA新照合ではない。context78R1482各78は09:18のreadonly確認をその時刻で保持し、採用/モデル投入0。既刊5紙35面・保存35open記録、171ID、未署名KOCHI11attempt01除外、残DB4版76反省57最新候補・95原本を保持する。新予想/ID/UPDATE/DB/精算/反省原本/紙面/実開/署名/会話/訓練/生成API/実購入は各0。

旧raw17UNVERIFIED、旧17Pending12/13 21:09観測と旧16Pending+1未取得、旧Dec2/5/6/JRA72R/旧157・167ZIPを保持し、再取得/再作成/外部添付0。原本/DB/ZIP/baseline/失敗ログ/uniqueGit object削除0。既存容量回復調査を今回成功や同量回収へ変えない。Notionは接続実応答UNAUTHORIZED、cache元日時/未確認属性を保ちdraft未送信。篠宮律=編集長司会、りお=新人記者、未確認人格/映像創作0。M-LOCAL0～9/PhaseA～F/R1～8全体、v4/JCv3原本gate・全DB/catalog/forward/NodeHTML復旧、性能改善/採用、正式PRODUCTION/実7・30日は未認定。
