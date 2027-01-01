# PRISM 0.7候補9：上がり3F資料
公式確定カードの平地直近5走から、今回と同場・同距離・同芝ダートの実測上がり3Fだけを秒数の共通軸に表示。日付、馬場、馬番、枠色、馬名、騎手を明示。異条件と欠損は別表示し、異なる馬場・展開・競走条件の単純比較を避ける。上がり3Fは最後の600mの合計で、個別区間ラップ・能力値・勝率ではない。未確認を捏造しない。凍結card SHAと保存時刻を検証し、発行原本・予想/票を変更しない。試作PDFは正式発行でない。
`PYTHONPATH=v070_meeting:v069_daily:PRISM_BETA_v0.6.5 python v070_meeting/sectional_grid_v070.py --card .../frozen/card.json --snapshot .../frozen/snapshot.json --config PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json --output NEW.pdf`。
draw_section は紙面内の十分な領域で再利用可。各ページに必ず追加せず、編集長が記事に必要な図を採用。
