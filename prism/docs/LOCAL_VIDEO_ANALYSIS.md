# API不要の映像根拠記録

`scripts/analyze_local_video.py` は既存の映像監査に、実際のローカルフレーム抽出と
閲覧用ファイル・明示的な観察メモを渡す入口。馬の動きや不利を自動認定する完成モデルではない。
三崎レイのレース映像・不利分析、鷹取美冬の調教評価に使う入力記録を残す。

公開動画のページ発見だけなら `PAGE_ONLY`、再生不可なら `UNPLAYABLE`、未公開なら
`NOT_RELEASED` を保存する。ページ確認を映像解析として計上しない。
動画URLの自動ダウンロードやアクセス制限回避は行わない。利用可能なローカル動画を明示入力する。

## 入力と実行

```json
{
  "race_id": "20261129-JRA-TOKYO-12",
  "horse_name": "正式な全馬名",
  "source_url": "https://official.example/video-page",
  "source_publisher": "配信者",
  "source_date": "2026-11-20",
  "source_published_at": null,
  "video_kind": "RACE",
  "reviewer": "確認者ID",
  "forecast_cutoff": "2026-11-28T23:59:00+09:00",
  "prediction_change": null
}
```

`source_date` は対象映像の競走・調教等の日付。不明ならnullで保持し、対象レース開催日を流用しない。
未知の公開日時もnullで保持する。翌日の未公開映像は `NOT_RELEASED` の参照記録にできる。
実馬の資料に架空の馬名・日付を入れない。合成検証専用資料は `synthetic: true` を付ける。

```sh
python -m pip install opencv-python-headless
python prism/scripts/analyze_local_video.py --metadata video-metadata.json \
  --out reference.json --reference-status PAGE_ONLY --reason 'ページ確認のみ、映像未確認'
python prism/scripts/analyze_local_video.py --metadata video-metadata.json \
  --video /absolute/path/permitted-video.mp4 --start 10 --end 35 --every 2 \
  --out /absolute/path/new-review-directory
```

参照だけの記録はOpenCVなしでも動く。フレーム抽出はOpenCVが必要だがAPIキーは不要。
出力先は新規にする。既存の記録やフレームを上書きしない。

抽出したPNGを実際に開き、確認した場面の観察事実・解釈・影響を別項目で記録する。
`--observations notes.json` は次の配列を受け、区間境界を照合する。

```json
[{"start_seconds":12,"end_seconds":15,
  "fact":"実際に確認した事実のみを記載",
  "interpretation":"事実と分けた解釈、または保留",
  "prediction_impact":"維持・変更・保留と理由"}]
```

メモなしの抽出は `FRAMES_EXTRACTED`、明示メモ付きは `PARTIAL_REVIEW`。
メモは確認者の申告であり自動検証された馬の所見ではない。
抽出だけから `FULL_REVIEW` を要求すると拒否する。全編再生秒数の実測は0と保持する。
フレーム平均輝度や差分は画面全体の数値で、カメラ移動・編集・照明を含む。
馬の加速、走法、不利、馬体状態の評価値へ自動変換しない。

出力 `evidence.json` は出典・対象馬・確認区間・方法・実行時刻・動画/PNGのSHA256・
フレームの近似時刻・観察メモを保持。VFR映像の厳密時刻や権利者確認を自動証明しない。
`captured_by_cutoff` は捕捉時刻が指定cutoff以前かを示す。参照だけやメモなしの抽出は
`pre_race_eligible=false`。メモ付きでも時系列の適合を示すだけで、内容の真正性を認定しない。
合成動画の試験件数を、実馬の映像解析数に加えない。
