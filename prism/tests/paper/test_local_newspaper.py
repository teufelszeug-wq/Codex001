"""Actual file checks for a synthetic 18-horse paper; no racing result claims."""
from pathlib import Path
import sys

import pytest

fitz = pytest.importorskip("fitz")
pytest.importorskip("PIL")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from prism_paper.newspaper import Newspaper, comparison_text, publication_description, render_newspaper, ticket_text, verify_newspaper


def payload():
    runners = [{"horse_no": n, "frame_no": (n - 1) // 3 + 1,
        "horse_name": f"架空ローカル試験馬{n}", "status": "DECLARED", "jockey_name": "架空騎手",
        "carried_weight": 58, "win_odds": n + 2, "pedigree": {"sire": "架空サイアー"},
        "history": [{"date": f"2026-0{9 - i}-15", "venue": "東京", "race_name": "架空の過去競走",
            "distance_m": 2400, "finish": n, "field_size": 18, "last_3f": 33 + n / 10}
            for i in range(4)]} for n in range(1, 19)]
    records = []
    for identity, name, method in [("HONSHI", "本紙", "editorial"),
            ("RIO-REPORTER-01", "りお", "reporter"), ("COURSE", "架空コース担当", "course"),
            ("SECTIONAL", "架空区間担当", "sectional"), ("PACE", "架空展開担当", "pace")]:
        diagnoses = [{"horse_no": r["horse_no"], "horse_name": r["horse_name"],
            "reason": "架空の過去走を比較した合成試験専用の判断。予測精度の認定ではありません。",
            "mark": "◎" if r["horse_no"] == 1 else None} for r in runners]
        records.append({"forecaster_id": identity, "display_name": name, "specialty": method,
            "execution": {"method": method, "provider": "local_program"}, "diagnoses": diagnoses,
            "picks": [{"horse_no": 1, "horse_name": runners[0]["horse_name"], "mark": "◎"}],
            "tickets": [], "skip_reason": "合成試験のため仮想買い目も発行しない。"})
    return {"scope": "RECORDED_LOCAL_SPECIALISTS", "race_id": "SYNTHETIC-PAPER",
        "card": {"race_name": "架空ジャパンカップ", "race_date": "2026-11-29",
            "off_at": "2026-11-29T06:40:00Z", "captured_at": "2026-11-28T10:00:00+09:00",
            "course": {"surface": "TURF", "distance_m": 2400}, "runners": runners},
        "forecast": {"records": records, "runners": runners, "saved_at": "2026-11-28T18:00:00+09:00"},
        "executions": [{"label": "固有専門プログラム。構造検証済み・予測精度未検証。",
            "independent_ai_verified": False, "independent_specialist_verified": True} for r in records],
        "roundtable": {"topics": [{"title": "合成試験の議題", "turns": [{"name": "篠宮 律",
            "text": "これはプログラムで編集した合成試験です。実モデル同士の発言とは区別します。"}]}]},
        "original_forecast_sha256": "f" * 64}


def test_eighteen_horse_source_text_and_local_program_status_survive_real_render(tmp_path):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    value = payload()
    pdf, pngs, layout = render_newspaper(value, tmp_path, font)
    qa = verify_newspaper(value, pdf, pngs, layout)
    assert qa["passed"], qa["failures"]
    with fitz.open(pdf) as doc:
        text = comparison_text("".join(page.get_text() for page in doc))
        front = comparison_text(doc[0].get_text())
        assert comparison_text("専門プログラム実行版") in front
        assert comparison_text("編集部暫定版") not in front
        assert comparison_text("発走15:40") in front
        assert comparison_text("合成試験のため仮想買い目も発行しない。") in text
        assert comparison_text("距離・馬場・展開は未補正") in text
        assert all(comparison_text(r["horse_name"]) in front for r in value["card"]["runners"])
        card_page = comparison_text(doc[1].get_text())
        assert comparison_text("馬柱・全頭一覧") in card_page
        assert all(comparison_text(r["horse_name"]) in card_page for r in value["card"]["runners"])
        assert comparison_text("枠番1・馬番1") in card_page
        assert comparison_text("枠番6・馬番18") in card_page
        assert comparison_text("本紙診断架空の過去走を比較した合成試験専用の判断。予測精度の認定ではありません。") in card_page
        assert comparison_text("本紙・担当別の結論") in comparison_text(doc[2].get_text())
    assert layout["page_sections"][1]["title"] == "馬柱・全頭一覧"
    assert all(section["column_order"] == "right-to-left" for section in layout["page_sections"])
    assert len(pngs) >= 5


def test_provider_labels_keep_provisional_and_recorded_executions_distinct():
    assert publication_description({"scope": "EDITORIAL_PROVISIONAL"})[0] == "編集部暫定版"
    assert publication_description({"scope": "RECORDED_LOCAL_SPECIALISTS"})[0] == "専門プログラム実行版"
    assert publication_description({"scope": "RECORDED_MIXED_SPECIALISTS"})[0] == "専門予測実行版"


@pytest.mark.parametrize("condition,expected", [(None, "馬場未公表"), ("重", "馬場重")])
def test_front_exposes_observed_track_and_same_day_update_identity(condition, expected):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    value = payload()
    value["card"]["track_condition"] = condition
    value["forecast"].update(version=3, saved_at="2026-11-29T09:20:00+09:00", metadata={"phase": "UPDATE"})
    paper = Newspaper(value, font)
    try:
        paper.front()
        front = comparison_text(paper.doc[0].get_text())
        assert comparison_text(expected) in front
        assert comparison_text("当日差分増刊・専門プログラム実行版") in front
        assert comparison_text("当日更新第3版保存29日09:20JST") in front
        assert all(comparison_text(r["horse_name"]) in front for r in value["card"]["runners"])
        assert all(paper.doc[0].rect.contains(fitz.Rect(span["bbox"]))
                   for block in paper.doc[0].get_text("dict")["blocks"]
                   for line in block.get("lines", []) for span in line.get("spans", []))
    finally:
        paper.doc.close()


def test_declarations_racecard_keeps_each_horses_diagnosis_when_numbers_are_null():
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    value = payload()
    value["scope"] = "DECLARATIONS_PREVIEW"
    runners = value["card"]["runners"][:2]
    for index, runner in enumerate(runners):
        runner.update(horse_id=f"synthetic-{index}", horse_no=None, frame_no=None)
    value["card"]["runners"] = value["forecast"]["runners"] = runners
    main = value["forecast"]["records"][0]
    main["diagnoses"] = [dict(horse_id=runner["horse_id"], horse_no=None,
        horse_name=runner["horse_name"], mark=mark, reason=reason)
        for runner, mark, reason in zip(runners, ("◎", "○"), ("架空馬一だけの診断。", "架空馬二だけの診断。"))]
    paper = Newspaper(value, font)
    try:
        paper.full_racecard()
        for row in main["diagnoses"]:
            position = paper.chunks.index(row["horse_name"])
            assert paper.chunks[position - 1] == "枠番未公表・馬番未公表"
            details = paper.chunks[position + 1]
            assert details.startswith("本紙印" + row["mark"] + "。")
            assert "本紙診断" + row["reason"] in details
        label, note = publication_description(value)
        assert label == "出走確定前暫定版"
        assert "枠番・馬番未公表" in note and "買い目は全担当見送り" in note
        assert any("馬番未公表・馬名で全頭照合" in text for text in paper.chunks)
        assert all("右から馬番順" not in text for text in paper.chunks)
    finally:
        paper.doc.close()


def test_cjk_alias_unicode_map_preserves_source_and_visible_glyphs(tmp_path):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    paper = Newspaper(payload(), font)
    page = paper.page("合成文字検証")
    # Noto maps 逸 and its non-BMP alias U+284DC to the same visible glyph.
    # They appear on separate documents because a glyph has one ToUnicode value.
    for source in ("奔逸絶塵賞Ｂ２Ｂ３選定馬・5着・上がり37.6秒", "補助漢字\U000284dc検証"):
        current = paper if source.startswith("奔") else Newspaper(payload(), font)
        current_page = page if current is paper else current.page("合成補助文字検証")
        current.vertical(current_page, source, 800, 169, 750, 280)
        before = current_page.get_pixmap().samples
        current.preserve_source_unicode()
        path = tmp_path / ("source.pdf" if current is paper else "non-bmp.pdf")
        current.doc.save(path)
        current.doc.close()
        with fitz.open(path) as reopened:
            assert comparison_text(source) in comparison_text(reopened[0].get_text())
            assert reopened[0].get_pixmap().samples == before
    collision = Newspaper(payload(), font)
    with pytest.raises(ValueError, match="distinct source characters"):
        collision.vertical(collision.page("合成衝突検証"), "逸\U000284dc", 800, 169, 750, 280)
    collision.doc.close()


def test_real_render_keeps_cjk_history_text_and_still_rejects_missing_body(tmp_path):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    value = payload()
    value["card"]["runners"][0]["history"][0]["race_name"] = "奔逸絶塵賞Ｂ２Ｂ３選定馬"
    pdf, pngs, layout = render_newspaper(value, tmp_path, font)
    assert verify_newspaper(value, pdf, pngs, layout)["passed"]
    with fitz.open(pdf) as doc:
        assert "奔逸絶塵賞B2B3選定馬" in comparison_text("".join(p.get_text() for p in doc))
    layout["text_chunks"].append("合成試験の未描画本文・逸")
    assert "BODY_TEXT_MISSING:合成試験の未描画本文・逸" in verify_newspaper(value, pdf, pngs, layout)["failures"]


def test_saved_time_and_all_eight_ticket_types_survive_real_render(tmp_path):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    value = payload()
    tickets = [
        {"type": "WIN", "horse_nos": [1], "stake_yen": 100},
        {"type": "PLACE", "horse_nos": [2], "stake_yen": 200},
        {"type": "QUINELLA", "horse_nos": [1, 2], "stake_yen": 300},
        {"type": "EXACTA", "horse_nos": [2, 1], "stake_yen": 400},
        {"type": "WIDE", "horse_nos": [1, 3], "stake_yen": 500},
        {"type": "TRIO", "horse_nos": [1, 2, 3], "stake_yen": 600},
        {"type": "TRIFECTA", "horse_nos": [3, 2, 1], "stake_yen": 700},
        {"type": "FRAME", "frame_nos": [2, 3], "stake_yen": 800},
    ]
    # Preserve the exact UTF-8 ticket descriptions previously published for
    # horse-number bets while using frame numbers for the eighth bet type.
    expected = ["単勝1番100円", "複勝2番200円", "馬連1－2番300円", "馬単2－1番400円",
                "ワイド1－3番500円", "三連複1－2－3番600円", "三連単3－2－1番700円", "枠連2－3枠800円"]
    assert [ticket_text(row).encode("utf-8") for row in tickets] == [text.encode("utf-8") for text in expected]
    value["forecast"]["records"][0].update(
        tickets=tickets,
        review_reason="合成試験で質問への回答を記録し、判断を維持。")
    value["forecast"]["records"][0]["execution"]["finished_at"] = "2026-11-28T17:59:00+09:00"
    pdf, pngs, layout = render_newspaper(value, tmp_path, font)
    assert verify_newspaper(value, pdf, pngs, layout)["passed"]
    with fitz.open(pdf) as doc:
        text = comparison_text("".join(page.get_text() for page in doc))
    assert comparison_text("実行完了11月28日17時59分") in text
    assert comparison_text("予想保存11月28日18時00分") in text
    assert all(comparison_text(description) in text for description in expected)
    assert comparison_text("枠連2－3番800円") not in text
    assert comparison_text("座談会後の判断理由。合成試験で質問への回答を記録し、判断を維持。") in text
