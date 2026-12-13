"""Vertical newspaper typesetting from saved originals; no forecast generation."""
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

import fitz
from PIL import Image, ImageChops
from .storage import (DEFAULT_RESERVE_BYTES, PaperStorageAdmissionError,
                      require_render_storage, paper_write_full, validate_paper_output)

INK = (0.07, 0.12, 0.18)
RED = (0.65, 0.07, 0.12)
PAPER = (1, 0.993, 0.97)
WIDTH, HEIGHT = 842, 1191
BET_NAMES = {"WIN": "単勝", "PLACE": "複勝", "FRAME": "枠連", "QUINELLA": "馬連", "EXACTA": "馬単", "WIDE": "ワイド", "TRIO": "三連複", "TRIFECTA": "三連単"}
RECORDED_SCOPES = {"RECORDED_API_FORECASTS", "RECORDED_LOCAL_SPECIALISTS", "RECORDED_MIXED_SPECIALISTS"}


def publication_description(payload):
    scope = payload.get("scope")
    prefix = ("当日差分増刊・" if payload.get("forecast", {}).get("metadata", {}).get("phase") == "UPDATE" else "")
    if scope == "DECLARATIONS_PREVIEW":
        return "出走確定前暫定版", "枠番・馬番未公表。保存済みの馬名による参考評価を掲載し、買い目は全担当見送り。番号確定後の最終版は別途発行。"
    if scope == "RECORDED_LOCAL_SPECIALISTS":
        return prefix + "専門プログラム実行版", "担当別の固有プログラムを実行。構造検証済み、予測精度の検証は継続中。"
    if scope == "RECORDED_MIXED_SPECIALISTS":
        return prefix + "専門予測実行版", "担当別の専門プログラムと個別モデルの保存原本を掲載。予測性能の評価は別途行う。"
    if scope == "RECORDED_API_FORECASTS":
        return prefix + "個別モデル実行版", "個別モデルの実行記録と保存済み予想を掲載。実行の確認と予測精度の評価は別に扱う。"
    return "編集部暫定版", "未実行・未検証の担当は各面に明記。参考印は保存された担当別計算から掲載。"


def execution_label(record, execution):
    provider = record.get("execution", {}).get("provider")
    if provider == "local_program":
        return "専門プログラム" if execution.get("independent_specialist_verified") else "専門プログラム・検証未確認"
    if provider == "openai":
        return "個別モデル" if execution.get("independent_ai_verified") else "モデル実行未確認"
    return "担当別の暫定計算" if provider == "local_rules" else "実行未確認"


def compact(text):
    return re.sub(r"\s+", "", str(text))


def comparison_text(text):
    # CJK fonts can map a shared glyph to its Unicode compatibility character.
    # Normalize only the comparison, retaining the original source for layout.
    return unicodedata.normalize("NFKC", compact(text)).translate({0x2010: ord("-"), 0x2011: ord("-")})


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(value):
    return "未公表" if value is None else str(value)


def ticket_text(ticket):
    is_frame = ticket["type"] == "FRAME"
    numbers = ticket["frame_nos"] if is_frame else ticket["horse_nos"]
    unit = "枠" if is_frame else "番"
    return f"{BET_NAMES[ticket['type']]}{'－'.join(map(str, numbers))}{unit}{ticket['stake_yen']}円"


def paper_time(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Tokyo"))
    return f"{stamp.month}月{stamp.day}日{stamp.hour}時{stamp.minute:02d}分"


def validate_video_observations(records, card, saved, race_id):
    """Retain the forecast's unscored partial-evidence boundary during layout."""
    identities = {r["horse_no"]: r["horse_name"] for r in card["runners"]
                  if r.get("status") not in ("SCRATCHED", "EXCLUDED")}
    off = datetime.fromisoformat(card["off_at"].replace("Z", "+00:00"))
    seen = set()
    if not isinstance(records, list):
        raise ValueError("paper video observations must be an array")
    finite = lambda value: type(value) in (int, float) and math.isfinite(value)
    hashed = lambda value: isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
    for record in records:
        source = urlsplit(record["source_url"])
        checked = datetime.fromisoformat(record["checked_at"].replace("Z", "+00:00"))
        local = record.get("method") == "LOCAL_OPENCV_FRAME_SAMPLING"
        source_valid = source.hostname == "jra.webcdn.stream.ne.jp" or (local and source.hostname in {
            "www.jra.go.jp", "jra.go.jp", "www.jra.jp", "jra.jp", "www.keiba.go.jp", "keiba.go.jp"})
        evidence_id = record.get("evidence_id")
        frames, intervals, notes = (record.get(key) for key in ("frames", "confirmed_intervals", "observations"))
        if (record.get("schema") != "prism.local_video_evidence/v1" or record.get("race_id") != race_id
                or type(record.get("horse_no")) is not int
                or identities.get(record.get("horse_no")) != record.get("horse_name")
                or not isinstance(evidence_id, str) or not evidence_id.strip() or evidence_id in seen
                or record.get("method") not in ("BROWSER_VISUAL_SAMPLES", "LOCAL_OPENCV_FRAME_SAMPLING")
                or record.get("status") != "PARTIAL_REVIEW" or record.get("material_kind") != "REAL"
                or record.get("whole_video_review_verified") is not False
                or source.scheme != "https" or not source_valid or source.username or source.password or source.port is not None
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", record.get("source_date", ""))
                or record["source_date"] > card["race_date"]
                or checked.tzinfo is None or checked > saved or checked >= off
                or not isinstance(frames, list) or not frames or any(not hashed(f.get("sha256")) for f in frames)
                or not isinstance(intervals, list) or not intervals or not isinstance(notes, list) or not notes
                or "score" in record or "components" in record):
            raise ValueError("paper video identity, review scope, source, or availability mismatch")
        duration = record.get("video_duration_seconds")
        def interval_valid(row):
            start, end = row.get("start_seconds"), row.get("end_seconds")
            return finite(start) and finite(end) and 0 <= start <= end <= duration
        if (not finite(duration) or duration <= 0 or not all(map(interval_valid, intervals))
                or any(not interval_valid(note) or not isinstance(note.get("fact"), str) or not note["fact"].strip()
                       or not any(i["start_seconds"] <= note["start_seconds"] <= note["end_seconds"] <= i["end_seconds"]
                                  for i in intervals) for note in notes)):
            raise ValueError("paper video observation exceeds confirmed samples")
        if local:
            fps, requested = record.get("fps"), record.get("requested_interval", {})
            if (not hashed(record.get("video_sha256"))
                    or not finite(record.get("api_requests")) or record["api_requests"] != 0
                    or not finite(record.get("verified_playback_seconds")) or record["verified_playback_seconds"] != 0
                    or record.get("semantic_horse_analysis_verified") is not False
                    or not finite(fps) or fps <= 0 or not interval_valid(requested)
                    or requested["start_seconds"] >= requested["end_seconds"]):
                raise ValueError("paper local video observation lacks verifiable point samples")
            if any(type(f.get("frame_index")) is not int or f["frame_index"] < 0
                   or not finite(f.get("approx_seconds")) or abs(f["approx_seconds"] - f["frame_index"] / fps) > 1e-6
                   or not requested["start_seconds"] <= f["approx_seconds"] < requested["end_seconds"] for f in frames):
                raise ValueError("paper local video observation frame time mismatch")
            if any(row["start_seconds"] != row["end_seconds"]
                   or not any(abs(f["approx_seconds"] - row["start_seconds"]) <= 1e-6 for f in frames)
                   for row in [*intervals, *notes]):
                raise ValueError("paper local video observation exceeds sampled points")
        seen.add(evidence_id)


class Newspaper:
    def __init__(self, payload, font_file):
        self.payload = payload
        self.doc = fitz.open()
        self.font_file = str(font_file)
        self.font = fitz.Font(fontfile=self.font_file)
        self.font_xrefs = set()
        self.source_glyphs = {}
        self.chunks = []
        self.orientation = []
        self.page_sections = []
        self.font_size = 10.5
        self.band = 0
        self.cursor = 0
        self.section = ""
        self.supplementary = payload["card"].get("supplementary_facts", {})
        self.video_observations = payload["forecast"].get("metadata", {}).get("unscored_video_observations", [])
        self.track = payload["card"].get("official_track_observations", {})
        saved = datetime.fromisoformat(payload["forecast"]["saved_at"].replace("Z", "+00:00"))
        if payload["card"].get("video_observations", []) != self.video_observations:
            raise ValueError("paper video observations differ from the saved inputs")
        validate_video_observations(self.video_observations, payload["card"], saved, payload["race_id"])
        if self.track:
            if (self.track.get("race_id") != payload["race_id"] or self.track.get("race_date") != payload["card"]["race_date"]
                    or self.track.get("venue") != payload["card"].get("venue")):
                raise ValueError("track observations race or date mismatch")
            for group in ("moisture", "cushion"):
                row = self.track.get(group, {})
                if row.get("measured_at") is None:
                    continue
                source = urlsplit(row["source_url"])
                available = datetime.fromisoformat(row["available_at"].replace("Z", "+00:00"))
                measured = datetime.fromisoformat(row["measured_at"].replace("Z", "+00:00"))
                if (available.tzinfo is None or measured.tzinfo is None or measured > available or available > saved
                        or measured.astimezone(ZoneInfo("Asia/Tokyo")).date().isoformat() != payload["card"]["race_date"]
                        or source.scheme != "https" or source.hostname not in ("www.jra.go.jp", "jra.go.jp")):
                    raise ValueError("track observation source or availability mismatch")
        if self.supplementary:
            if self.supplementary.get("race_id") != payload["race_id"]:
                raise ValueError("supplementary facts race identity mismatch")
            identities = {r["horse_no"]: r["horse_name"] for r in payload["card"]["runners"]}
            saved = datetime.fromisoformat(payload["forecast"]["saved_at"].replace("Z", "+00:00"))
            for group in ("post_training_weights", "foreign_training_reports"):
                for row in self.supplementary.get(group, []):
                    source = urlsplit(row["source_url"])
                    available = datetime.fromisoformat(row["available_at"].replace("Z", "+00:00"))
                    if identities.get(row["horse_no"]) != row["horse_name"] or available.tzinfo is None or available > saved or source.scheme != "https" or source.hostname not in ("www.jra.go.jp", "jra.go.jp"):
                        raise ValueError("supplementary facts name, source, or availability mismatch")

    def vertical(self, page, text, right, top, width, height, size=10.5, color=INK):
        value = compact(text)
        rows = int(height // (size * 1.10))
        cols = int(width // (size * 1.32))
        if not rows or len(value) > rows * cols:
            raise ValueError(f"vertical text exceeds reserved area: {value[:30]}")
        # Batch glyphs in the same reserved area. Reopening the CJK font through
        # page.insert_text for every character dominated real issue generation;
        # TextWriter preserves these exact vertical positions in one write.
        writer = fitz.TextWriter(page.rect)
        for index, char in enumerate(value):
            glyph = self.font.has_glyph(ord(char))
            if not glyph:
                raise ValueError(f"font lacks source character: {char}")
            previous = self.source_glyphs.setdefault(glyph, char)
            if comparison_text(previous) != comparison_text(char):
                raise ValueError(f"font shares a glyph between distinct source characters: {previous}/{char}")
            column, row = divmod(index, rows)
            x = right - size * 1.32 * column - size
            y = top + size + size * 1.10 * row
            writer.append((x, y), char, font=self.font, fontsize=size)
        if value:
            writer.write_text(page, color=color)
            self.chunks.append(value)
            self.orientation.append({"page": page.number + 1, "characters": len(value), "vertical": True})
        return math.ceil(len(value) / rows) * size * 1.32

    def preserve_source_unicode(self):
        """Map the actual rendered glyphs to source text, including UTF-16 pairs.

        MuPDF's font-wide reverse cmap may choose an unused CJK alias outside
        the BMP and encode it as a five-digit PDF string. For example, Noto's
        glyph for 逸 also maps to U+284DC, which then extracts as U+284D. The
        visible glyph is correct; a source-bound ToUnicode map fixes copying
        and strict body QA without changing the drawing or comparison rules.
        """
        mappings = sorted(self.source_glyphs.items())
        lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
                 "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def",
                 "/CMapName /PRISM-Source-UCS def", "/CMapType 2 def",
                 "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
        for start in range(0, len(mappings), 100):
            group = mappings[start:start + 100]
            lines.append(f"{len(group)} beginbfchar")
            lines.extend(f"<{glyph:04X}> <{char.encode('utf-16-be').hex().upper()}>"
                         for glyph, char in group)
            lines.append("endbfchar")
        lines.extend(["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
        cmap = self.doc.get_new_xref()
        self.doc.update_object(cmap, "<<>>")
        self.doc.update_stream(cmap, "\n".join(lines).encode("ascii"))
        for font_xref in self.font_xrefs:
            self.doc.xref_set_key(font_xref, "ToUnicode", f"{cmap} 0 R")

    def subset_font(self):
        """Shrink a new paper's embedded font without remapping its glyphs.

        MuPDF 1.26.6 cannot subset this Noto CFF font. Its fontTools fallback
        also repeatedly reloads the same font for every TextWriter resource.
        Subset each embedded binary once in memory, retaining glyph IDs and
        the source-bound ToUnicode map, widths, and page drawing commands.
        An unavailable or unsuccessful subset leaves the complete font usable.
        """
        retained = {"status": "RETAINED_FULL_FONT"}
        original_streams = {}
        original_lengths = {}
        original_objects = {}
        changed = False
        try:
            from fontTools.subset import Options, Subsetter
            from fontTools.ttLib import TTFont

            if not self.source_glyphs or not self.font_xrefs:
                return retained | {"reason": "NO_RENDERED_GLYPHS"}
            streams = {}
            for xref in self.font_xrefs:
                descendants = self.doc.xref_get_key(xref, "DescendantFonts")
                match = re.fullmatch(r"\[\s*(\d+) 0 R\s*\]", descendants[1])
                if descendants[0] != "array" or not match:
                    return retained | {"reason": "UNSUPPORTED_FONT_STRUCTURE"}
                descendant = int(match[1])
                kind, value = self.doc.xref_get_key(descendant, "FontDescriptor")
                if kind != "xref":
                    return retained | {"reason": "UNSUPPORTED_FONT_STRUCTURE"}
                descriptor = int(value.split()[0])
                for key in ("FontFile2", "FontFile3"):
                    kind, value = self.doc.xref_get_key(descriptor, key)
                    if kind == "xref":
                        stream = int(value.split()[0])
                        streams.setdefault(stream, set()).update((xref, descendant, descriptor))
                        break
                else:
                    return retained | {"reason": "NO_EMBEDDED_FONT"}

            replacements = {}
            for stream in streams:
                original = self.doc.xref_stream(stream)
                original_streams[stream] = original
                original_lengths[stream] = self.doc.xref_get_key(stream, "Length1")
                options = Options()
                options.retain_gids = True
                options.layout_features = ["*"]
                options.passthrough_tables = True
                options.ignore_missing_glyphs = False
                with TTFont(BytesIO(original), recalcTimestamp=False) as font:
                    glyph_count = len(font.getGlyphOrder())
                    if any(glyph < 0 or glyph >= glyph_count for glyph in self.source_glyphs):
                        return retained | {"reason": "SOURCE_GLYPH_MISSING"}
                    subsetter = Subsetter(options=options)
                    subsetter.populate(gids=set(self.source_glyphs))
                    subsetter.subset(font)
                    output = BytesIO()
                    font.save(output)
                subset = output.getvalue()
                if not subset or len(subset) >= len(original):
                    return retained | {"reason": "NO_SIZE_REDUCTION"}
                replacements[stream] = subset

            # Prepare all replacements before mutating the new document. Keep
            # the originals so a PDF update failure can restore the full font.
            for xrefs in streams.values():
                for xref in xrefs:
                    original_objects[xref] = self.doc.xref_object(xref)
            changed = True
            for stream, subset in replacements.items():
                self.doc.update_stream(stream, subset)
                if original_lengths[stream][0] == "int":
                    self.doc.xref_set_key(stream, "Length1", str(len(subset)))
                prefix = "".join(chr(ord("A") + int(value, 16))
                                 for value in hashlib.sha256(subset).hexdigest()[:6]) + "+"
                for xref in streams[stream]:
                    for key in ("BaseFont", "FontName"):
                        kind, name = self.doc.xref_get_key(xref, key)
                        if kind == "name":
                            raw_name = (prefix + name.lstrip("/")).encode("utf-8")
                            escaped = "".join(chr(value) if 33 <= value <= 126
                                              and chr(value) not in "#%()/<>[]{}"
                                              else f"#{value:02X}" for value in raw_name)
                            self.doc.xref_set_key(xref, key, "/" + escaped)
            return {"status": "SUBSET", "font_bytes_before": sum(map(len, original_streams.values())),
                    "font_bytes_after": sum(map(len, replacements.values()))}
        except Exception as error:
            if changed:
                for stream, original in original_streams.items():
                    self.doc.update_stream(stream, original)
                    if original_lengths[stream][0] == "int":
                        self.doc.xref_set_key(stream, "Length1", original_lengths[stream][1])
                for xref, original in original_objects.items():
                    self.doc.update_object(xref, original)
            return retained | {"reason": type(error).__name__}

    def page(self, title, front=False):
        page = self.doc.new_page(width=WIDTH, height=HEIGHT)
        self.page_sections.append({"page": page.number + 1, "title": title, "front": front,
                                   "column_order": "right-to-left"})
        self.font_xrefs.add(page.insert_font(fontname="prism-jp", fontfile=self.font_file))
        page.draw_rect(page.rect, color=None, fill=PAPER)
        page.draw_line((29, 25), (WIDTH - 29, 25), color=INK, width=3)
        page.draw_line((29, HEIGHT - 38), (WIDTH - 29, HEIGHT - 38), color=INK, width=1)
        self.vertical(page, f"{page.number + 1}面・{publication_description(self.payload)[0]}", WIDTH - 35,
                      HEIGHT - 31, WIDTH - 70, 28, 8)
        self.vertical(page, "PRISM競馬新聞", WIDTH - 31, 36, 32, 210 if front else 130, 20 if front else 12)
        self.vertical(page, title, WIDTH - 88, 37, 380, 200 if front else 107, 30 if front else 17, RED)
        if not front:
            self.vertical(page, f"{self.payload['card']['race_date']}　{self.payload['card']['race_name']}　{page.number + 1}面",
                          350, 37, 315, 107, 10)
        self.band = 0
        self.cursor = WIDTH - 35
        return page

    def front(self):
        card = self.payload["card"]
        page = self.page(card["race_name"], front=True)
        runners = [r for r in card["runners"] if r.get("status") not in ("SCRATCHED", "EXCLUDED")]
        records = self.payload["forecast"]["records"]
        paper = next(r for r in records if r["forecaster_id"] == "HONSHI")
        top = paper["picks"][0]["horse_name"] if paper["picks"] else "判断保留"
        edition, scope_note = publication_description(self.payload)
        qualifier = "本紙◎" if self.payload.get("scope") in RECORDED_SCOPES else "本紙参考◎"
        self.vertical(page, f"{qualifier}{top}", 600, 55, 155, 185, 20, RED)
        top_reason = next((row["reason"] for row in paper["diagnoses"] if row["horse_name"] == top), paper.get("skip_reason") or "判断保留")
        self.vertical(page, f"本紙の比較理由。{top_reason}", 270, 45, 220, 185, 12)
        course = card["course"]
        surface = {"TURF": "芝", "DIRT": "ダート", "JUMP": "障害", "BANEI": "ばんえい"}[course["surface"]]
        off = datetime.fromisoformat(card["off_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Tokyo"))
        forecast = self.payload["forecast"]
        update = ""
        if forecast.get("metadata", {}).get("phase") == "UPDATE":
            saved = datetime.fromisoformat(forecast["saved_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Tokyo"))
            update = f"　当日更新第{forecast['version']}版　保存{saved:%d日%H:%M}JST"
        self.vertical(page, f"{surface}{course['distance_m']}米　馬場{card.get('track_condition') or '未公表'}　発走{off:%H:%M}　出走{len(runners)}頭{update}",
                      430, 55, 145, 185, 12)
        span = (WIDTH - 70) / len(runners)
        for index, horse in enumerate(sorted(runners, key=lambda r: r.get("horse_no") or r["horse_id"])):
            right = WIDTH - 35 - span * index
            page.draw_rect(fitz.Rect(right - span, 258, right, 1030), color=(0.4, 0.4, 0.4), width=.4)
            frame = horse.get("frame_no")
            colors = {1: (1, 1, 1), 2: (.1, .1, .1), 3: (.8, .1, .1), 4: (.1, .35, .7),
                      5: (.95, .85, .15), 6: (.15, .6, .35), 7: (.95, .55, .15), 8: (.9, .4, .65)}
            page.draw_rect(fitz.Rect(right - span, 258, right, 326), color=None, fill=colors.get(frame, (.9, .9, .9)))
            self.vertical(page, f"{number(frame)}枠{number(horse.get('horse_no'))}番", right - 2, 261, span - 5, 60, 9,
                          (1, 1, 1) if frame in (2, 3, 4, 6) else INK)
            self.vertical(page, horse["horse_name"], right - 3, 341, 16, 650, 11.5)
            details = [f"騎手{horse.get('jockey_name') or '未公表'}", f"斤量{number(horse.get('carried_weight'))}",
                       f"単勝{number(horse.get('win_odds'))}倍", f"父{horse.get('pedigree', {}).get('sire') or '未収録'}"]
            weight = next((r for r in self.supplementary.get("post_training_weights", []) if r["horse_no"] == horse.get("horse_no")), None)
            if weight:
                details.append(f"調教後{weight['training_weight_kg']}kg・当日馬体重ではない")
            # The front is a compact card. Full source histories remain on the
            # evidence pages; squeezing four starts into 18 narrow lanes made
            # the previous renderer fail before it could publish a full field.
            for run in (horse.get("history") or [])[:1 if len(runners) > 14 else 3]:
                details.append(f"{run.get('date')}　{run.get('venue') or ''}　{number(run.get('distance_m'))}米　"
                               f"{number(run.get('finish'))}着／{number(run.get('field_size'))}頭　"
                               f"上がり{number(run.get('last_3f'))}秒")
            self.vertical(page, "。".join(details), right - 19, 341, span - 21, 650, 8)
        self.vertical(page, f"{edition}。{scope_note}。馬柱速報の近走詳細は全頭診断・根拠面へ。",
                      WIDTH - 35, 1050, WIDTH - 70, 90, 10)

    def sectional_figure(self, page):
        """Draw observed last-3F values, without implying a corrected model."""
        runners = [r for r in self.payload["card"]["runners"] if r.get("status") not in ("SCRATCHED", "EXCLUDED")]
        span = (WIDTH - 70) / len(runners)
        times = []
        for horse in runners:
            runs = [r for r in horse.get("history", []) if isinstance(r.get("last_3f"), (int, float)) and
                    not isinstance(r.get("last_3f"), bool) and math.isfinite(r["last_3f"])]
            times.append(runs[0]["last_3f"] if runs else None)
        finite = [t for t in times if t is not None]
        high, low = (max(finite), min(finite)) if finite else (0, 0)
        self.vertical(page, "掲載近走の上がり参考比較。距離・馬場・展開は未補正。短い棒ほど速い。緑棒が掲載値の最速。", WIDTH - 35, 165, WIDTH - 70, 50, 10, RED)
        for index, (horse, value) in enumerate(zip(runners, times, strict=True)):
            right = WIDTH - 35 - span * index
            page.draw_line((right - span + 3, 324), (right - 3, 324), color=INK, width=.4)
            if value is not None:
                height = 15 + 70 * (value - low) / max(high - low, .1)
                page.draw_rect(fitz.Rect(right - span / 2 - 5, 324 - height, right - span / 2 + 5, 324), color=None,
                               fill=(.10, .52, .28) if value == low else RED)
            self.vertical(page, f"{number(value)}秒" if value is not None else "資料なし", right - 4, 215, 14, 100, 8)
            self.vertical(page, horse["horse_name"], right - 4, 335, span - 5, 115, 8)

    def full_racecard(self):
        """Keep page two a complete right-to-left field, separate from page one.

        The narrow card prioritizes source facts and the saved diagnosis. Full
        diagnosis prose and four supplied starts also remain on the later
        analysis pages; a long horse name is never turned into an ellipsis.
        """
        card = self.payload["card"]
        page = self.page("馬柱・全頭一覧")
        runners = sorted((r for r in card["runners"] if r.get("status") not in ("SCRATCHED", "EXCLUDED")),
                         key=lambda r: r.get("horse_no") or r["horse_id"])
        paper = next(r for r in self.payload["forecast"]["records"] if r["forecaster_id"] == "HONSHI")
        diagnoses = {r.get("horse_no") or r.get("horse_id"): r for r in paper["diagnoses"]}
        span = (WIDTH - 70) / len(runners)
        colors = {1: (1, 1, 1), 2: (.1, .1, .1), 3: (.8, .1, .1), 4: (.1, .35, .7),
                  5: (.95, .85, .15), 6: (.15, .6, .35), 7: (.95, .55, .15), 8: (.9, .4, .65)}
        for index, horse in enumerate(runners):
            right = WIDTH - 35 - span * index
            page.draw_rect(fitz.Rect(right - span, 166, right, 1095), color=(.4, .4, .4), width=.4)
            frame = horse.get("frame_no")
            page.draw_rect(fitz.Rect(right - span, 166, right, 235), color=None, fill=colors.get(frame, (.9, .9, .9)))
            self.vertical(page, f"枠番{number(frame)}・馬番{number(horse.get('horse_no'))}", right - 2, 169, span - 5, 62, 9,
                          (1, 1, 1) if frame in (2, 3, 4, 6) else INK)
            self.vertical(page, horse["horse_name"], right - 3, 249, 16, 825, 11.5)
            diagnosis = diagnoses.get(horse.get("horse_no") or horse.get("horse_id"), {})
            details = [f"本紙印{diagnosis.get('mark') or '無印'}", f"騎手{horse.get('jockey_name') or '未公表'}",
                       f"斤量{number(horse.get('carried_weight'))}",
                       f"単勝{number(horse.get('win_odds'))}倍", f"馬体重{number(horse.get('body_weight'))}",
                       f"父{horse.get('pedigree', {}).get('sire') or '未収録'}"]
            capacity = int(825 // (8 * 1.10)) * int((span - 21) // (8 * 1.32))
            reason = compact(diagnosis.get("reason") or "診断原本なし")
            available = capacity - len(compact("。".join(details))) - len("。本紙診断")
            if len(reason) <= available:
                details.append("本紙診断" + reason)
            else:
                suffix = "。原文全文は分析面"
                details.append("本紙診断冒頭" + reason[:max(0, available - len(suffix) - 2)] + suffix)
            for run in (horse.get("history") or [])[:4]:
                previous = (f"{run.get('date')}・{run.get('venue') or '場未収録'}・{number(run.get('distance_m'))}米・"
                            f"{number(run.get('finish'))}着／{number(run.get('field_size'))}頭・上がり{number(run.get('last_3f'))}秒")
                if len(compact("。".join([*details, previous]))) > capacity:
                    break
                details.append(previous)
            if not horse.get("history"):
                details.append("過去走資料なし")
            self.vertical(page, "。".join(details), right - 19, 249, span - 21, 825, 8)
        course = card["course"]
        surface = {"TURF": "芝", "DIRT": "ダート", "JUMP": "障害", "BANEI": "ばんえい"}[course["surface"]]
        direction = {"LEFT": "左回り", "RIGHT": "右回り", "STRAIGHT": "直線"}.get(course.get("direction"), "回り方未収録")
        order = "馬番未公表・馬名で全頭照合" if self.payload.get("scope") == "DECLARATIONS_PREVIEW" else "右から馬番順"
        self.vertical(page, f"{card.get('venue') or ''}・{surface}{course['distance_m']}米・{direction}。{order}。全頭診断と近走の原文全文は分析面にも掲載。",
                      WIDTH - 35, 1110, WIDTH - 70, 34, 9)

    def flow(self, title, paragraphs, compare_sectionals=False):
        total = sum(len(compact(heading + text)) for heading, text in paragraphs) + 18 * len(paragraphs)
        bands = 2 if compare_sectionals else 3
        self.font_size = 10.5 if title.startswith("編集座談会") else max(10.5, min(15, .95 * math.sqrt(280 * (WIDTH - 70) * bands / (1.10 * 1.32 * max(total, 1)))))
        page = self.page(title)
        if compare_sectionals:
            self.sectional_figure(page)
            self.band = 1
            page.draw_line((35, 469), (WIDTH - 35, 469), color=INK, width=.5)
        self.section = title
        for heading, text in paragraphs:
            value = compact(f"{heading}　{text}")
            while value:
                top = 169 + self.band * 320
                available_cols = int((self.cursor - 35) // (self.font_size * 1.32))
                if available_cols < 3:
                    self.band += 1
                    self.cursor = WIDTH - 35
                    if self.band >= 3:
                        page = self.page(title + "続")
                    else:
                        page.draw_line((35, top + 300), (WIDTH - 35, top + 300), color=INK, width=.5)
                    continue
                rows = int(280 // (self.font_size * 1.10))
                take = min(len(value), available_cols * rows)
                chunk = value[:take]
                used = self.vertical(page, chunk, self.cursor, top, self.cursor - 35, 280, self.font_size)
                self.cursor -= used + self.font_size * .45
                value = value[take:]

    def render(self):
        p = self.payload
        records = p["forecast"]["records"]
        paper = next(row for row in records if row["forecaster_id"] == "HONSHI")
        self.front()
        course = p["card"]["course"]
        surface = {"TURF": "芝", "DIRT": "ダート", "JUMP": "障害", "BANEI": "ばんえい"}[course["surface"]]
        direction = {"LEFT": "左回り", "RIGHT": "右回り", "STRAIGHT": "直線"}.get(course.get("direction"), "回り方は出馬表を参照")
        diagnoses = [("コース条件", f"{p['card'].get('venue') or '開催場は出馬表を参照'}。{surface}{course['distance_m']}米・{direction}。過去走の条件と今回の適性を分けて判断します。")]
        for row in paper["diagnoses"]:
            diagnoses.append((f"{number(row.get('horse_no'))}番　{row['horse_name']}",
                              f"本紙印{row.get('mark') or '無印'}。{row['reason']}。"))
        self.full_racecard()
        paragraphs = []
        supporting_reasons = []
        for record, execution in zip(records, p["executions"], strict=True):
            marks = "、".join(f"{row['mark']}{row['horse_name']}" for row in record["picks"]) or "判断保留"
            reason = next((row["reason"] for row in record["diagnoses"]
                           if record["picks"] and row["horse_name"] == record["picks"][0]["horse_name"]), record.get("skip_reason") or "")
            tickets = "、".join(ticket_text(row) for row in record["tickets"]) or f"買い目は見送り。{record.get('skip_reason') or '保存原本に買い目なし'}"
            probability = record.get("win_probabilities")
            top = record["picks"][0] if record["picks"] else None
            probability_note = f"未校正参考確率{probability[str(top['horse_no'])] * 100:.1f}％。" if probability and top else ""
            saved_note = f"予想保存{paper_time(p['forecast']['saved_at'])}。"
            finished_at = record.get("execution", {}).get("finished_at")
            if finished_at:
                saved_note = f"実行完了{paper_time(finished_at)}。" + saved_note
            paragraphs.append((record["display_name"], f"{execution_label(record, execution)}。{marks}。{probability_note}{saved_note}紙上参考・{tickets}。"))
            review_reason = record.get("review_reason")
            if review_reason:
                reason += "。座談会後の判断理由。" + review_reason
            supporting_reasons.append((f"評価補足／{record['display_name']}", f"{reason}。"))
        self.flow("本紙・担当別の結論", paragraphs)
        self.flow("判断の根拠と情報の範囲", [
            ("発行区分", "。".join(publication_description(p))),
            ("資料の取得", f"JRA・NAR公式出馬表。取得{paper_time(p['card']['captured_at'])}。枠番と馬番は別に保持。単勝値は取得時点の掲載値。"),
            ("予想の保存", f"保存{paper_time(p['forecast']['saved_at'])}。この紙面は保存済みの原本を掲載し、未実行AIの独立予想を作っていません。"),
            ("専門資料の確認", "映像・調教・厩舎取材・当日馬場・気象・学習の資料がない担当は、原本の不足理由と見送りを掲載しています。"),
            ("座談会の区分", "巻末は保存された一次予想を基にした自動編集の座談会です。独立AI同士の実対話や学習完了の実績ではありません。"),
            *([("参考確率の区分", "専門評価を固定温度で変換した未学習・未校正の評価用ベースラインです。実証済みの勝率や学習改善ではありません。欠損する担当の確率は作っていません。")]
              if any(record.get("probability_model") for record in records) else []),
            *diagnoses,
            *supporting_reasons,
            *[(row["horse_name"], "。".join(f"{r.get('date')}・{r.get('race_name') or r.get('venue')}・{number(r.get('finish'))}着・上がり{number(r.get('last_3f'))}秒"
                                             for r in (row.get("history") or [])[:4]) or "掲載済み過去走資料なし。")
              for row in p["card"]["runners"] if row.get("status") not in ("SCRATCHED", "EXCLUDED")],
        ], compare_sectionals=True)
        if self.supplementary:
            extra = [("公開情報の扱い", "調教後の馬体重は当日計量と区別します。陣営コメントは公開された見解の要約で、直接確認した映像所見ではありません。比較採点や印の変更へは自動反映していません。")]
            for row in self.supplementary.get("post_training_weights", []):
                current = next((r.get("body_weight") for r in p["card"]["runners"] if r["horse_no"] == row["horse_no"]), None)
                current_note = f"当日馬体重{current}kg。" if current is not None else "当日馬体重は未確認。"
                extra.append((row["horse_name"], f"調教後{row['training_weight_kg']}kg。計量日{row['measurement_date']}、場所{row['measurement_location']}。{current_note}"))
            for row in self.supplementary.get("foreign_training_reports", []):
                summary = row["reported_comment_summary"].replace("8番枠", "8番ゲート").replace("9番枠", "9番ゲート").replace("17番枠", "17番ゲート")
                footage_note = "映像の確認範囲は別面を参照。" if self.video_observations else "直接の映像確認は未実施。"
                extra.append((f"外国馬調整／{row['horse_name']}", f"{row['target_date']}。{row['speaker']}の公表コメント。{row['training_menu_reported']}。{summary}コメントと直接観察を区別。{footage_note}"))
            sources = sorted({row["source_url"] for key in ("post_training_weights", "foreign_training_reports") for row in self.supplementary.get(key, [])})
            extra.append(("出典", "、".join(sources)))
            self.flow("調教後体重と外国馬の調整", extra)
        if self.track or self.video_observations:
            observations = [("当日追加資料", "ここからは前日保存後に入手した資料です。部分確認を全編解析とせず、観察事実と解釈を分けます。調教条件が異なる時計を直接の優劣へ換算していません。")]
            moisture = self.track.get("moisture", {})
            if moisture.get("measured_at") and moisture.get("turf", {}).get("finish_percent") is not None:
                observations.append(("東京芝・含水率", f"測定{paper_time(moisture['measured_at'])}。ゴール前{moisture['turf']['finish_percent']}％、四角{moisture['turf']['fourth_corner_percent']}％。入手{paper_time(moisture['available_at'])}。出典・JRA公式馬場情報。"))
            cushion = self.track.get("cushion", {})
            if cushion.get("measured_at") and cushion.get("turf_value") is not None:
                observations.append(("芝クッション値", f"{cushion['turf_value']}。測定{paper_time(cushion['measured_at'])}。入手{paper_time(cushion['available_at'])}。馬ごとの適性や当日バイアスの推定とは区別。出典・JRA公式馬場情報。"))
            for record in self.video_observations:
                times = "、".join(f"約{interval['start_seconds']:.2f}秒" if interval['start_seconds'] else "概略0秒" for interval in record["confirmed_intervals"])
                observations.append((f"調教映像／{record['horse_name']}", f"対象{record['source_date']}。確認{paper_time(record['checked_at'])}。映像内の確認時点{times}。部分確認・採点加算なし。出典・JRA公式の馬別調教映像。"))
                observations.extend((record["horse_name"], f"観察事実／{row['fact']} 解釈／{row.get('interpretation', '')} 予想への影響／{row.get('prediction_impact', '比較採点は保留。')}") for row in record["observations"])
            self.flow("当日馬場と調教映像の確認", observations)
        self.flow(f"編集座談会・{len(p['roundtable']['topics'])}議題", [
            ((topic["title"] + "／" if index == 0 else "") + turn["name"], turn["text"])
            for topic in p["roundtable"]["topics"] for index, turn in enumerate(topic["turns"])])
        return self.doc


def render_newspaper(payload, output, font_file, *, reserve_bytes=DEFAULT_RESERVE_BYTES):
    output = Path(output)
    validate_paper_output(output)
    # A partial or prior render is an original too. A retry uses a new attempt;
    # neither a capacity decision nor a direct library call may overwrite it.
    if (output / 'PRISM_M_PAPER.pdf').exists() or (output / 'layout.json').exists() or any(output.glob('PRISM_M_PAPER_*.png')):
        raise ValueError('newspaper output already contains artifacts; use a new attempt')
    paper = Newspaper(payload, font_file)
    document = paper.render()
    try:
        paper.preserve_source_unicode()
        font_embedding = paper.subset_font()
        pdf_bytes = document.tobytes(garbage=4, deflate=True, deflate_fonts=True,
                                    deflate_images=True, use_objstms=1)
    finally:
        document.close()
    artifacts = [(output / 'PRISM_M_PAPER.pdf', pdf_bytes)]
    pngs = []
    with fitz.open(stream=pdf_bytes, filetype='pdf') as reopened:
        for index, page in enumerate(reopened):
            path = output / f"PRISM_M_PAPER_{index + 1:02d}.png"
            artifacts.append((path, page.get_pixmap(dpi=120, alpha=False).tobytes('png')))
            pngs.append(path)
    layout = {"schema": "prism.newspaper_layout/v1", "writing_mode": "vertical-rl",
              "source_forecast_sha256": payload["original_forecast_sha256"],
              "text_chunks": paper.chunks, "orientation": paper.orientation,
              "page_sections": paper.page_sections, "font_embedding": font_embedding}
    artifacts.append((output / 'layout.json', json.dumps(layout, ensure_ascii=False, indent=2).encode('utf-8')))
    decision = require_render_storage(output, [len(data) for _, data in artifacts], reserve_bytes=reserve_bytes)
    completed = []
    try:
        output.mkdir(parents=True, exist_ok=True)
        for index, (path, data) in enumerate(artifacts):
            decision = require_render_storage(output, [len(value) for _, value in artifacts[index:]],
                                              reserve_bytes=reserve_bytes)
            with path.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            completed.append(path)
    except PaperStorageAdmissionError as error:
        raise PaperStorageAdmissionError({**error.decision,
            'completed_new_files': [str(path) for path in completed],
            'partial_files_retained': bool(completed), 'partial_work_may_exist': bool(completed),
            'incomplete_output': str(output), 'dependent_work_allowed': False}) from error
    except OSError as error:
        raise paper_write_full(output, error, stage='paper_artifact_write', decision=decision,
                               completed_files=completed) from error
    pdf = output / 'PRISM_M_PAPER.pdf'
    return pdf, pngs, layout


def verify_newspaper(payload, pdf, pngs, layout):
    failures = []
    document = fitz.open(pdf)
    text = comparison_text("".join(page.get_text() for page in document))
    if not document.page_count or document.page_count != len(pngs):
        failures.append("PDF_PNG_PAGE_COUNT_MISMATCH")
    for chunk in layout["text_chunks"]:
        if comparison_text(chunk) not in text:
            failures.append("BODY_TEXT_MISSING:" + chunk[:35])
    for horse in payload["forecast"]["runners"]:
        if comparison_text(horse["horse_name"]) not in text:
            failures.append("HORSE_NAME_MISSING:" + horse["horse_name"])
    if document.page_count < 2 or layout.get("page_sections", [{}] * 2)[1].get("title") != "馬柱・全頭一覧":
        failures.append("SECOND_PAGE_FULL_RACECARD_MISSING")
    elif any(comparison_text(horse["horse_name"]) not in comparison_text(document[1].get_text())
             for horse in payload["card"]["runners"] if horse.get("status") not in ("SCRATCHED", "EXCLUDED")):
        failures.append("SECOND_PAGE_HORSE_NAME_MISSING")
    for page in document:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    box = fitz.Rect(span["bbox"])
                    if not page.rect.contains(box):
                        failures.append(f"TEXT_OUTSIDE_PAGE:{page.number + 1}")
    if layout.get("writing_mode") != "vertical-rl" or not all(row["vertical"] for row in layout["orientation"]):
        failures.append("NON_VERTICAL_BODY")
    artifacts = [{"path": str(pdf), "bytes": Path(pdf).stat().st_size, "sha256": sha(pdf)}]
    for page, path in zip(document, pngs, strict=True):
        with Image.open(path) as image:
            image.load()
            fresh = page.get_pixmap(dpi=120, alpha=False)
            expected = Image.frombytes("RGB", (fresh.width, fresh.height), fresh.samples)
            if image.mode != "RGB" or image.size != expected.size or ImageChops.difference(image, expected).getbbox():
                failures.append("PNG_DIFFERS_FROM_PDF:" + str(path))
            if not ImageChops.difference(image, Image.new("RGB", image.size, image.getpixel((0, 0)))).getbbox():
                failures.append("BLANK_PNG:" + str(path))
        artifacts.append({"path": str(path), "bytes": Path(path).stat().st_size, "sha256": sha(path)})
    document.close()
    return {"schema": "prism.newspaper_qa/v1", "passed": not failures, "failures": failures,
            "pages": len(pngs), "text_chunks_checked": len(layout["text_chunks"]),
            "writing_mode": layout["writing_mode"], "artifacts": artifacts}
