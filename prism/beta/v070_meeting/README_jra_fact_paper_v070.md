# PRISM v0.7候補10：中央競馬の資料版フォールバック
従来v068/v070の統合入口はNAR平地ダート限定で、JRA芝等は `FACT_ONLY_UNSUPPORTED_MODEL` の照合記録を作って終了していた。モデル未接続でも、確定馬柱と過去走の資料ページを生成する専用入口を追加した。中央の独立予想/確率校正エンジンを実装したという意味ではない。

## 公開後の運用
公式JRA **番号付き確定** 出馬表から既存の共通card形式に整形。日時、会場、レース番号、各馬番・枠・馬名・騎手・斤量、出典（JRA当該レースのaccessD URL、取得時刻・SHA256）、`result_fields_excluded: true`、`race_type: flat/jump`、`model_family: jra_turf/jra_dirt` を明記。登録馬一覧だけでは不可。各過去走は対象日と取得時点に整合する公式出典を付ける。現在日時より先の情報・当該レースの結果を混入しない。未確認血統は無理に補わない。

```sh
PYTHONPATH=v070_meeting:v069_daily:v068_integration:v068_ingest:v067_specialists:v066_roundtable:PRISM_BETA_v0.6.5 \
  python v070_meeting/jra_fact_paper_v070.py --card NUMBERED.json \
  --config PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json \
  --roster EXISTING_ROSTER.json --run-live NEW_DISJOINT_OUTPUT_ROOT
```
実際の既存 prepublication.prepare を呼び出し、JRA対象外ステータスの事実receiptのみを得てからA3 CMYK300dpi縦組2面を生成する。紙面の第1面は全頭横並び・枠順右→左・馬名/騎手/斤量/調教師/父母母父/前走、第2面は最大直近5件の日付・競走名・着順/頭数・条件を表示。資料なしを未出走と断定しない。新しいカード/出力にのみ、予想/仮想券/実購入は一切なし、校閲と正式発行は別工程。再実行時は全receipt/カード/紙面SHAを照合し再生成せず、破損した出力は上書きしない。元の取消・発行判定やNARを変更しない。
公式取得の原文SHAと出典情報は既存記録を利用、独立の原文再取得・全項目の真正性証明は別途必要。未公開の1/4の登録馬を確定カード扱いしない。
## 歴史資料による試作
`--card OLD_ARCHIVED_CARD --config ... --mode ARCHIVE_PROOF --output NEW.pdf`。発走後の試作、発行前予想/正式発行ではない。実際の旧有馬記念16頭の保存出馬表を用いて原本不変で検証。18頭合成はレイアウト試験のみ。1/4正式カード公開後、中央の予想エンジンが未接続ならこの資料版で先に紙面校閲可能。
