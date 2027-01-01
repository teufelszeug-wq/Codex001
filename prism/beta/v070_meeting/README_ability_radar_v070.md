# PRISM v0.7候補13：近走六軸チャート
発行の必須工程ではない独立図解候補。正式能力指数、勝率、予想・精算には未接続。過去5走内の公式確認可能な同提供元・同芝ダート記録を対象に、時系列・取消・凍結カードSHAを検査する。
- 時計、末脚：同場・同距離・同馬場区分・同設定の各馬中央値を出走馬内で百分位比較。最低3頭の比較が必要。クラス・時期・斤量の補正はない。
- 距離：当該距離～+400mの着順百分位。適性やスタミナの測定値ではない。
- 先行：同場同距離の最初の記録済コーナー位置百分位。
- コース：同場同距離同設定の3着内率。
- 安定：同芝ダート近5走の上位半数率。
各軸2走未満は未評価。0とは区別し、破線で補完したり面積・合計点・勝率を算出しない。不明のコース設定を推定しない。PDFの括弧は観測走数。実データ1/3川崎9R: 12頭、A3 CMYK 300dpi、122文字領域を検査。18頭の合成データ2ページも試験。
既存v070_meeting, v069_daily, v0.6.5の依存をPYTHONPATHに置く。下記はバックアップ中の公式カードと予想凍結メタデータを使う読取専用再現。
```sh
python -m unittest test_ability_radar_v070
python ability_radar_v070.py --card fixture/card.json --snapshot fixture/snapshot.json --config fixture/layout.json --output /tmp/radar_rebuild.pdf
python verify_ability_radar_archives_v070.py /path/to/frozen_event_root /tmp/coverage.json
```
描画関数 draw_panel は独自紙面への挿入候補。資料不足・失敗時は図表のみ省略し既存発行原本を保護する。実発行を示す資料ではない。
