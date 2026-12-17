# 保存済み座談会からFINALへの引き渡し検証

```sh
node prism/scripts/qa_paper_handoff.mjs --history HISTORY --race RACE_ID
python3 -B -S prism/scripts/build_paper_handoff.py --saved-contract --history HISTORY --race-id RACE_ID
```

両入口はstdoutへmetadataだけを返す。番号確定版は固定の`v1.json`、`roundtable-v1.json`、`v2.json`を読み、通常のledger/会議validator、現行19担当のID・名前・版内unique実行ID、PRELIMINARY→FINAL、入力SHA・previousSHA・会議SHA・保存時刻と保存済み比較のJSON意味一致を検証する。後のUPDATEやcandidateを選ばず、欠落比較を原本へ補完しない。記事の`render_roundtable.mjs`も同じloaderを使用する。

`--declarations`は未番号の保存済み一次・会議だけを検証する別previewであり、FINALを要求・生成しない。成功は`VERIFIED_SAVED_HANDOFF_CONTRACT`、番号確定版のlayout_statusは`VERIFIED_SAVED_FINAL`、宣言版は`DECLARATIONS_PREVIEW_ONLY`である。正式刊行、公式card/raw、live人物、映像・意味品質、独立対話、訓練は認定しない。実行IDの版間独立性や新たな実モデル実行の証明も追加していない。

各原本を読んだ同じbytesからJSONとpath/bytes/SHAを得る。Pythonは子応答の厳密schema・重複キー・型・時刻・validator名・件数・固定出典と実bytesを検査し、子エラーの私的本文を表示しない。Node入口はPython/config/容量probe/保存先に依存せず、Python入口は`NODE`または`node`を使う。両入口ともoutを受け付けず、本文・印・券・確率をexportしない。

旧`build_paper_handoff.py`の無指定inspect/`--out`は互換のため別経路で保持し、現行contract検証や容量guard済みへ置換しない。旧経路の最新ファイル選択・時刻解釈・無判定保存はこの変更で解消したとしない。現行入口を明示して使う。記事stdoutとguard済みMarkdown保存は従来挙動を維持する。

検証は保存原本の読み取りであり、新予想・会話・紙面・実開・署名・訓練・モデル更新へ加算しない。実運用容量不足や前日紙期限未達は別のledgerで保持する。
