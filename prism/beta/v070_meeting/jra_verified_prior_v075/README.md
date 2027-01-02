# PRISM v0.7 候補31：確認済み過去走の番号付き入口連携
候補27・29の資料を、保存公式原本から再検証し、各馬の独立した根拠資料として一回だけ作成。対象48R722頭の事前番号なしカードは変更しない。2026平地の1,789厳密一致＋29短秒一致、2025の27事実（年間再検証なし）、障害10・中止2・地方33・過去年未確認41を分離。厳密同条件31・芝設定不明限定8・低標本1779。数値評価や順位付けはまだ行わず、比較標本の根拠/時刻を保持する。
 
## 再現
候補24/25/27/28/29/30および両rawをc24,c25,c27,c28,c29,c30,raw4,raw5へ展開、全manifestを確認。候補28 source_mapの7騎手差分から11HTML＋capture、candidate28の10新原本はhistoricalへ展開。既保存2026 3462公式結果を候補27 parse_library.pyで解析、SHA 2844c8f26cfe875cc1a86ef97c72a1f2591b54f6a62aee8eb21c8fa30eafba9b。c25,c28,c29,c30,v070_meeting,PRISM_BETA_v0.6.5をPYTHONPATHへ設定。
```
python build_verified_catalog_v075.py ROOT FIXED_LIBRARY_JSON NEW_CATALOG '2027-01-02T19:35:00+09:00'
```
全48資料をcatalog/coverage.jsonとSHA照合、候補31の保存資料と独立比較可能。2026固定結果の生原本と日時・ID・条件・頭数・着・時計・リンク確認、2025/障害/中止は候補28の実公式リンク生原本58件のみ閉じた集合として検証。芝使用コースの既存28原本検証済みreceiptを再利用（再取得しない）。
 
## 番号付き原文が実際に公開された後
候補30入口で公式カード原文とmetadata、番号公開plan、旧番号なし原本を検証。次に：
```
python bind_verified_priors_v075.py HTML META PLAN OLD_CARD CATALOG_RACE_JSON CATALOG_COVERAGE NEW_OUT --as-of ISO_NOW
```
過去走資料は馬の公式ID、名前、同一の可視過去走セルSHA、リンク、日・距離・馬場・頭数・着順・時計・元公式出典SHA・取得日時が一致する場合だけ連携。取消は当該馬の資料結合対象外。新規ID・変更/欠損、資料期限超過、発走後LIVE、矛盾・重複をHOLD/拒否。歴史上の条件標本は当該過去走より以前のみ。31厳密参考、8限定、1779はHOLDのまま。2025結果は参考の事実のみ、障害/中止は平地比較不可。番号付きカード・歴史資料原本上書きなし。出力は根拠資料のみ、買い目・予想・発行なし。
 
試験上は明示的合成DOM48R722頭、既存原本の過去欄を保持し、変わった欄を再利用しない。実番号付き0、合成現在番号は成果に保存されない。全1,818平地事実、27旧年、10障害、2中止、31厳密、8限定、1779低標本を別区分で連携する試験。1/3実カードで初検証する。再現: PRISM_CANDIDATE30_ROOT=ROOT PRISM_CANDIDATE31_CATALOG=NEW_CATALOG python -m unittest test_bind_verified_priors_v075、python check_48_bound_v075.py ROOT NEW_CATALOG QA_JSON。
 
新16試験、候補30/29/28の42試験、中央66回帰成功。
