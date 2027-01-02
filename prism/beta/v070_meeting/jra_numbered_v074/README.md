# PRISM v0.7 候補30：公式番号付き出馬表の入口
目的：候補24/25で確定保存した番号なし原本を上書きせず、公開後の公式AccessD番号付き原文を別バージョンで取り込む。直近の実カードはまだ未公開、実番号付きの事前資料なし。過去の期限切れページはカード表自体がなく不使用。試験は明確な合成DOM（実番号・結果・予想ではない）のみ。

## 利用
依存：候補25の jra_precard_gate_v070.py / parse_official_jra_precard_v070.py、候補29の prior_evidence_v073.py、v070_meeting、PRISM_BETA_v0.6.5 をPYTHONPATHへ。旧候補 c24/c25 と raw4/raw5 と c29 をSHA検証して別ディレクトリへ復元。1/4は既存公式公表下限（1/3 10:00 JST）を使用し、公式メニューから実リンクを観測して公式原文・取得時刻・HTTP200・SHAを保存。1/5は未知のため最初の実際の番号付きカード原文が確認できるまで禁止、公開時刻を推測しない。実観測後のみ：
```
python observed_numbered_plan_v074.py OLD_PLAN FIRST_VISIBLE_NUMBERED_HTML FIRST_META NEW_PLAN --as-of ISO_NOW
```
実カードの全行ID・枠・馬番・斤量・騎手・取消を可視セルから抽出、枠は明示rowspanだけを継承、争点は保留、不明なDOMは推測せず拒否。過去欄の取消を現行取消と誤認しない。明示取消行がある場合だけ現行馬番穴を許容。番号なしとID比較、未観測の脱落と明示取消を区別し、新規ID/名前衝突/馬場距離発走変更を独立記録。短秒原文と正規化は別資料、障害・未確認を平地比較に混ぜない。候補29リンクは同一公式IDと可視過去走セルの完全一致時だけ参照し、履歴転送0。原本と新証拠は分離。
```
python numbered_card_v074.py HTML META PLAN OLD_NORMALIZED_CARD OUTPUT --as-of ISO_NOW --old-html OLD_RAW --old-meta OLD_META --supplement C29_REPORT
python batch_numbered_v074.py NEW_RAW_DIR PLAN C24_OR_C25 OLD_RAW_DIR C29_REPORTS OUTPUT_ROOT EDITION_RECEIPT_NEW --as-of ISO_NOW
```
metadata: url, observed_at (ISO with offset), http_status=200, sha256. 合成だけ classification=SYNTHETIC_TEST と plan classification 同名、実モードに入れない。バッチは24予定件を全て計上、同一レースの複数捕捉を勝手に選ばない。1レースずつ原文SHA別出力、同一入力のみ再実行可。変更は新版。発走後はLIVE不可、公開前・未来時刻・不一致・欠損番号は拒否。実カードの表示形式未検証なので1/3実際の24Rで校閲し必要な場合のみparser修正。予想・券・発行なし。事実版を止める理由にしない。
## 試験
PRISM_CANDIDATE30_ROOT に c24,c25,c29,raw4,raw5 を展開済み親を指定（既定 /tmp/jra30）。python -m unittest test_numbered_card_v074 / python check_48_numbered_synthetic.py OUTPUT_JSON。48実番号なし拒否、48合成722頭、142候補29参照の厳密比較、障害2の識別。合成番号・仮想順位は保存も出力もしない。

新18、候補29/28の24、中央66回帰合格。
