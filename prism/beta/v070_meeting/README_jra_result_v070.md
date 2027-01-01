# PRISM v0.7 candidate 12 — 中央公式結果の仮想精算接続

既存の発行済アーカイブ・100円仮想ledgerと公式JRA結果を接続する追加系統。旧NAR runner・年間数値・発行原本を変更しない。ネット投票や新規予想はしない。

- `jra_result_adapter_v070.adapt(html, capture, race_id, card=...)` は公式JRA accessS URL（競馬場コード、開催回、日、レース番号、日付）と表示ヘッダ、HTML SHA256、取得時刻を検証。発走前の取得、番号/馬名/枠/公式馬ID相違、結果由来カード、欠損を拒否する。
- 単勝、複勝、枠連、ワイド、馬連、馬単、三連複、三連単の明示払戻を読み、着順別の組合せ網羅性を確認する。競走中止は返還馬にしない。同着は順位群を区別し、馬単・三連単の順を保持。取消・除外の正式返還馬番は公式返還欄と一致時のみ採用する。
- 欠損払戻、特払い、競走取消・取りやめ、枠連取消時の個別返還、WIN5は未対応・HOLD。非発売式別は勝ち負けを捏造しない。全額未確定時はROI null。取消が返還欄に明記されない場合は保留（販売開始前の取消の区分は別途確認）。
- `edition_settlement_mixed_v070.py` は既存アーカイブ選択処理の追加版。NARは従来公式ZIP、JRAは下記の固定受領manifestを読み、日付・race ID・原本2件SHAを検証して既存仮想精算関数に渡す。原本の別URLや未発行draftに置換しない。出力は新しいディレクトリのみ。
- manifest 例（合成）：`{"schema":"PRISM_JRA_RESULT_MANIFEST_v1","date":"2099-01-01","entries":[{"race_id":"20990101-JRA-TOKYO-01","html":"r1.html","capture":"r1.capture.txt","html_sha256":"...","capture_sha256":"..."}]}`。captureはISO取得時刻・公式URL・HTML SHAの3行。manifest作成は公式結果が実際に入手できた後。
- CLI: `python edition_settlement_mixed_v070.py --spec RELEASE.json --archive-root ARCHIVES --out NEW --jra-manifest OFFICIAL.json --jra-root CAPTURES`。混合日のNARは従来 `--nar-zip` と `--nar-capture` を追加。個別の公式確定値が取得できないケースは保留。
- 10合成回帰（新7、旧NAR同一試験3）、既存15回帰。実保存資料27R（2026/10/12全24R、除外・同着・取消の3R）で25R全8式別、1R6頭枠連未発売相当、1R取消返還欄なしHOLD、314行の公式払戻を照合。実資料は過去の事後結果、発走前予想・購入・収支の実績ではない。
- 2027/1/4中央の公式結果はまだ存在しない。発行された中央ledgerが実際に保存されるまで正式精算を実行しない。ばんえい/障害モデル別、今回の障害結果はパーサーの中止区別テストに限定。
- 復元後: PYTHONPATHに既存 `settle_virtual_v070.py`・`settle_triple_v070.py`・`nar_result_adapter_v070.py` と従来testsを含め、`python -m unittest discover -s . -p 'test*.py'`、`python verify_jra_archives_v070.py official_sources proof_new.json`。保存報告SHA一致。
