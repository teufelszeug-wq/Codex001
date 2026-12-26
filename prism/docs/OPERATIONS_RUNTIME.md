# 共通起動入口

新しい[低容量公式観測](OFFICIAL_OBSERVATIONS.md)も同じ設定解決・report-only preflightを利用する。モデル/精算を実行する既存modeは変更せず、観測のINCOMPLETEと予想実行を分ける。

移設した原文を検証する明示Python APIは[RESTORED_SOURCES.md](RESTORED_SOURCES.md)を参照。共通入口による自動移設・全DB/catalog復旧とは別の限定機能である。

`scripts/operations_runtime.py` は既存原本を読み取り、既存の `run_race_day.py` へ処理を渡す。初回は report-only。原本の復元・空historyの作成・外部公開は行わない。

設定は `--config`、`PRISM_OPERATIONS_CONFIG`、`$XDG_CONFIG_HOME/prism/operations.json`（未設定時は `~/.config/prism/operations.json`）の順で選ぶ。標準場所からprivate設定へのsymlinkも使える。相対パスは実設定ファイルのあるディレクトリ基準。cwdに依存しない。

設定例（private領域に保存する）:

```json
{
  "schema": "prism.operations_config/v1",
  "source_root": "source/Codex001",
  "source_cache": "source-cache",
  "python": "venv/bin/python",
  "history": "records/history",
  "catalog": "records/catalog",
  "papers": "records/papers",
  "originals_root": "records",
  "originals": [
    {"relpath": "history/RACE_ID/v2.json", "sha256": "原本の実SHA256・64桁"}
  ],
  "dates": ["2026-12-05", "2026-12-06"],
  "mode": "all",
  "assessments": []
}
```

`source_root` は既存Git root。dirty treeを許容し、HEADと変更一覧をprivate receiptへ記録する。`source_commit` を追加するとHEAD一致も検査するが、checkout/resetは行わない。Pythonはvenvの指定パスで起動し、実体のパスとバージョンを別に記録する。ソース/cacheと原本ディレクトリの重複は拒否する。少なくとも1件の照合済原本が設定history内に存在する必要があり、無関係な非空historyへの置換も拒否する。元原本と同じSHAなら別パスでも通る。

```bash
python /path/to/source/prism/scripts/operations_runtime.py \
  --config /private/operations.json --receipt /private/new-preflight.json

PRISM_OPERATIONS_CONFIG=/private/operations.json \
  python /path/to/source/prism/scripts/operations_runtime.py \
  --execute --date 2026-12-06 --mode forecast \
  --receipt /private/new-execution.json
```

receiptの親は既存privateディレクトリを指定する。保存は0600、新規ファイルのみ。ソース/cache/history/catalog/papers内へは保存できない。stdoutは件数・状態のみで、privateパスや原本内容を出力しない。receiptにはprivateパス・SHA・実行時の子プロセス出力が含まれるため外部へ添付しない。

preflightのREADYはソース・Python・パス・設定済原本の照合範囲を示す。全原本の完全性、次回の公式fresh captureや入力日付整合、全工程の完走は、それぞれ既存処理の別証拠で確認する。

`--execute` はpreflight成功時だけ `run_race_day.py --out 正本history --mode … --model specialists --date …` を実行する。既存 `.race-day.lock` を子プロセスが全処理中保持し、競合workerはBUSYとなる。wrapperが同じlockを保持して子を塞ぐことはない。APIキー、nonce、TSA、WORMは起動条件にしない。`bootstrap_git.py` は別cacheへのソース復元用途であり、原本の代用には使わない。

## 新規書込の容量判定

予想batchは新しいraw/cardの取得・ディレクトリ作成前と、新規モデル版の実行前に空きを測る。既定は最低余力20,000,000 bytes＋予想/紙面等の概算20,000,000 bytes、計40,000,000 bytes。MiBではなく10進bytesで、予約済み容量や書込成功の保証ではない。既存の番号確定card・完了版の再読、直接のfresh観測、精算専用mode、既刊QAへこの新規予想判定を一律適用しない。

共通private設定の任意項目で概算を指定できる。

```json
"storage_policy": {
  "reserve_bytes": 20000000,
  "new_forecast_bytes": 20000000
}
```

値は非負integerのみ（bool不可）、未知キーを拒否する。共通入口で明示した設定pathを子の`PRISM_OPERATIONS_CONFIG`へ引き継ぐため、古い環境変数が`--config`選択を上書きしない。

不足は`DEFERRED_INSUFFICIENT_STORAGE`を`errors`と別に返す。raw準備は逐次にし、実ENOSPC後は未保存候補の取得・後続新規モデルを止め、既存原本と中断途中のファイルを削除しない。`reused_existing_races`と`newly_completed_races`を区別し、従来の`finalized`は再利用も含む完了版の値として保持する。ENOSPCの途中で実行済みIDが存在する可能性は別途台帳で照合し、この完了件数から0実行と推定しない。

UPDATEで実差分を取得しても容量が足りなければ、取得原文とstaged cardを残して旧版を保持し、UNCHANGEDやUPDATEDへ置き換えない。保留があるCLIは終了code1、共通入口はreturncodeを保持した`INCOMPLETE`と保留件数を記録する。preflightのREADYと原本アクセス判定は別のまま。出版renderer自体の容量予約や、別rootへ復元したrawのproduction path解決まで完了した機能ではない。

原本不足・SHA不一致は `audit_access=UNVERIFIED`、実行要求のない予想は `NOT_REQUESTED`。この二つから未実行を確定しない。`assessments` は項目ごとの根拠入力で、CRITICALは次の確認に限定する。

- `execution_state=CONFIRMED_NOT_EXECUTED` と非空の `evidence_ref`。
- timezone付き `deadline` が実観測時刻より過去、`deadline_missed_confirmed=true` と `evidence_ref`。
- `environment_failure` の `confirmed=true`、`severity=MAJOR`、`evidence_ref`。

根拠不足はUNVERIFIED。全体件数0を全項目CRITICALへ展開しない。監査アクセス状態と実行状態は別フィールドを維持する。7日・30日運用はDESIGNのままで、この入口の試験反復やpreflight成功からPRODUCTION認定を行わない。
