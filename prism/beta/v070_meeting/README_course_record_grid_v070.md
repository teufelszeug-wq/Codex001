# 紙面戦績インフォグラフィック（候補8）
公式出馬表の「当地」「当地同距離」「今回騎手との成績」の
1着・2着・3着・着外を、赤青緑灰の割合棒と実数（1-2-3-other）、
標本数nで表示。枠色・馬番を分離し、1番を右端、名前は省略しない。
ゼロは未経験／未騎乗、資料なしは未確認。部分アーカイブに
由来する集計を公式の全期間成績に見せない。
A/B・内外等の細かな条件は公式集計に無い場合推定しない。
予測確率ではない。能力レーダーは校正済み入力が揃った別工程。
実際の発行済み記事・登録票は変更しない。新規号で既存の紙面
校閲を通して、必要に応じて図（draw_section）を組版へ採用する。

```
PYTHONPATH=v070_meeting:v069_daily:PRISM_BETA_v0.6.5 python v070_meeting/course_record_grid_v070.py \
 --card EVENT/frozen/card.json --snapshot EVENT/frozen/snapshot.json \
 --config PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json --output NEW_PROOF.pdf
```

紙面への実採用・連番・発行receiptは編集長の別工程。
