# PRISM v0.7候補32：中央・専門記者共通資料
候補31の確認済カタログを読み、48R722頭の番号なし実カードから共通事実を生成。堂前岳・宮坂直矩・高梨慧は同じshared.json SHAを検証して、それぞれ異なる事実資料を提出する。予想、順位、買い目、紙面への公開を行わない。2026厳密過去走1,818、2025事実27、障害10・中止2、未確認等を分離。31厳密標本のうち平地対象30件だけに歴史時計との差を出し、障害対象の1件は事実に留める。候補31と同じ最低3開催日/3R/24完走を維持、低標本1,779、使用コース不明限定8。96頭近走表示なし、16可視行未解析。全キャリアDB結合・勝率校正・現在馬場は未達。
- 堂前：過去走の時計と、同条件の過去標本との差（十分な標本のみ、能力点や勝率ではない）。
- 宮坂：確認済み可視近走に限る競馬場/馬場/距離別1-2-3-着外数、年度別分離。全キャリア実績でない。芝使用コースと内外回りは過去条件のみ、現在は未確認。障害対象には平地の条件一致数を算入しない。
- 高梨：公式結果で検証した総時計と、カードで観測した上がり3Fを別ラベルで示す。後者は公式結果原文との独立照合は未実施、個別区間ラップは未観測。
- 全頭、各根拠ID、元公式出典URL・SHA・観測時刻、標本資料と欠損を保持。取消は分析対象外、変化/新規は根拠を移植しない。未確認、未発表、発走後、合成を実予想に混ぜない。

## 使用
候補24/25/29/30/31、両raw（既存ZIP）を c24,c25,c29,c30,c31,raw4,raw5 に展開しmanifest照合。候補28は旧回帰試験に必要。PYTHONPATHに候補31/30/29/28/25と既存 v070_meeting,v069_daily,v068_integration,v068_ingest,v067_specialists,v066_roundtable,PRISM_BETA_v0.6.5 を指定。
```
python shared_jra_evidence_v076.py HTML META OLD_CARD CATALOG_RACE COVERAGE OUT --as-of ISO_NOW
# 番号確定した実カードだけ、実観測planを指定する（候補30/31検証を実行）
python shared_jra_evidence_v076.py HTML META OLD_CARD CATALOG_RACE COVERAGE OUT --as-of ISO_NOW --plan VERIFIED_PLAN
```
OUTのshared.json とview_1〜3.jsonは一度書いたものを上書きしない。同一SHA再実行のみ許可。現在馬番/枠番は実番号付きのみ出力。実番号付きデータはまだ0R。合成fixtureは--synthetic-test付きでのみ、実数値を出さない。各projectionはread-onlyで同一SHAを受け取り、専門ごとに別の資料を返す。

再現: PRISM_CANDIDATE32_ROOT=ROOT python -m unittest test_shared_jra_evidence_v076
python check_shared_48_v076.py ROOT OUT_NEW
実番号なし48R・明示合成48R、全722頭、実共有48ファイル＋専門144ファイル＋coverageを再現。合成番号は保存されない。1/3公式番号付き公開後に番号付き入口を実データで検証し、専門資料→編集長→発行を別試験する。
