"""Font compaction must preserve source Unicode and every rendered pixel."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

from .test_local_newspaper import Newspaper, payload

fitz = pytest.importorskip("fitz")


def _paper(source):
    font = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if not font.exists():
        pytest.skip("Japanese font needed")
    paper = Newspaper(payload(), font)
    page = paper.page("合成文字検証")
    paper.vertical(page, source, 800, 169, 750, 280)
    paper.preserve_source_unicode()
    return paper


def _font_buffers(document):
    return {xref: document.extract_font(xref)[-1]
            for xref in {font[0] for page in document for font in page.get_fonts()}}


def _font_structure(document):
    objects = {}
    streams = {}
    lengths = {}
    for xref in _font_buffers(document):
        kind, descendants = document.xref_get_key(xref, "DescendantFonts")
        assert kind == "array"
        descendant = int(descendants.strip("[] ").split()[0])
        kind, descriptor_reference = document.xref_get_key(descendant, "FontDescriptor")
        assert kind == "xref"
        descriptor = int(descriptor_reference.split()[0])
        for object_xref in (xref, descendant, descriptor):
            objects[object_xref] = document.xref_object(object_xref)
        for key in ("FontFile2", "FontFile3"):
            kind, reference = document.xref_get_key(descriptor, key)
            if kind == "xref":
                stream = int(reference.split()[0])
                streams[stream] = document.xref_stream(stream)
                lengths[stream] = document.xref_get_key(stream, "Length1")
                break
        else:
            pytest.fail("The synthetic font must have an embedded font stream")
    return objects, streams, lengths


def _assert_font_lengths(document):
    _, streams, lengths = _font_structure(document)
    for stream, (kind, value) in lengths.items():
        if kind == "int":
            assert int(value) == len(streams[stream])


def _snapshot(document):
    return {"text": [page.get_text() for page in document],
            "pixels": [sha256(page.get_pixmap(dpi=120, alpha=False).samples).hexdigest()
                       for page in document]}


@pytest.mark.parametrize("source", ["合成試験・逸・5着", "合成試験・\U000284dc・5着"],
                         ids=["cjk-alias", "non-bmp-source"])
def test_font_subset_keeps_exact_unicode_and_pixels_with_smaller_pdf(tmp_path, source):
    pytest.importorskip("fontTools.subset")
    paper = _paper(source)
    try:
        before = _snapshot(paper.doc)
        original_fonts = _font_buffers(paper.doc)
        original_pdf_bytes = len(paper.doc.tobytes(deflate=True, garbage=4))
        source_character = "\U000284dc" if "\U000284dc" in source else "逸"
        assert source_character in before["text"][0]

        result = paper.subset_font()

        assert result["status"] == "SUBSET"
        assert 0 < result["font_bytes_after"] < result["font_bytes_before"]
        assert sum(map(len, _font_buffers(paper.doc).values())) < sum(map(len, original_fonts.values()))
        _assert_font_lengths(paper.doc)
        path = tmp_path / "subset.pdf"
        paper.doc.save(path, deflate=True, garbage=4)
        assert path.stat().st_size < original_pdf_bytes
        with fitz.open(path) as reopened:
            assert reopened.page_count == 1
            assert _snapshot(reopened) == before
            assert sum(map(len, _font_buffers(reopened).values())) < sum(map(len, original_fonts.values()))
            _assert_font_lengths(reopened)
    finally:
        paper.doc.close()


def test_failed_subsetting_retains_original_font_unicode_and_pixels(monkeypatch, tmp_path):
    subset = pytest.importorskip("fontTools.subset")
    paper = _paper("合成試験・逸・5着")
    try:
        original_fonts = _font_buffers(paper.doc)
        before = _snapshot(paper.doc)
        calls = []

        def fail_subset(self, font):
            calls.append(font)
            raise ValueError("synthetic font subsetting failure")

        monkeypatch.setattr(subset.Subsetter, "subset", fail_subset)
        result = paper.subset_font()

        assert calls, "The failure must occur inside the actual font subsetter"
        assert result["status"] == "RETAINED_FULL_FONT"
        assert _font_buffers(paper.doc) == original_fonts
        assert _snapshot(paper.doc) == before
        _assert_font_lengths(paper.doc)
        path = tmp_path / "retained.pdf"
        paper.doc.save(path, deflate=True, garbage=4)
        with fitz.open(path) as reopened:
            assert reopened.page_count == 1
            assert _snapshot(reopened) == before
            # Saving may renumber xrefs; the complete embedded font bytes stay intact.
            assert sorted(_font_buffers(reopened).values()) == sorted(original_fonts.values())
            _assert_font_lengths(reopened)
    finally:
        paper.doc.close()


def test_missing_optional_subsetter_retains_the_full_font(monkeypatch):
    paper = _paper("合成試験・逸・5着")
    try:
        original_fonts = _font_buffers(paper.doc)
        before = _snapshot(paper.doc)
        monkeypatch.setitem(sys.modules, "fontTools.subset", None)

        result = paper.subset_font()

        assert result["status"] == "RETAINED_FULL_FONT"
        assert _font_buffers(paper.doc) == original_fonts
        assert _snapshot(paper.doc) == before
    finally:
        paper.doc.close()


def test_failed_font_rename_restores_mutated_font_streams_and_objects(monkeypatch, tmp_path):
    pytest.importorskip("fontTools.subset")
    paper = _paper("合成試験・逸・5着")
    try:
        original_objects, original_streams, original_lengths = _font_structure(paper.doc)
        original_names = {(xref, key): paper.doc.xref_get_key(xref, key)
                          for xref in original_objects for key in ("BaseFont", "FontName")}
        original_fonts = _font_buffers(paper.doc)
        before = _snapshot(paper.doc)
        set_key = paper.doc.xref_set_key
        renames = []
        mutation_seen = []

        def fail_second_rename(xref, key, value):
            if key in ("BaseFont", "FontName") and value.startswith("/"):
                renames.append((xref, key, value))
                if len(renames) == 2:
                    mutation_seen.append(
                        any(paper.doc.xref_stream(stream) != original
                            for stream, original in original_streams.items())
                        and paper.doc.xref_get_key(renames[0][0], renames[0][1]) !=
                        original_names[renames[0][0], renames[0][1]])
                    raise ValueError("synthetic failure after the first font rename")
            return set_key(xref, key, value)

        monkeypatch.setattr(paper.doc, "xref_set_key", fail_second_rename)
        result = paper.subset_font()

        assert len(renames) == 2
        assert mutation_seen == [True]
        assert result["status"] == "RETAINED_FULL_FONT"
        # The font stream dictionary's compressed /Length may change, so compare
        # its original bytes and Length1 separately from the font objects.
        assert _font_structure(paper.doc) == (original_objects, original_streams, original_lengths)
        assert _font_buffers(paper.doc) == original_fonts
        assert _snapshot(paper.doc) == before
        _assert_font_lengths(paper.doc)
        path = tmp_path / "rolled-back.pdf"
        paper.doc.save(path, deflate=True, garbage=4)
        with fitz.open(path) as reopened:
            assert reopened.page_count == 1
            assert _snapshot(reopened) == before
            assert sorted(_font_buffers(reopened).values()) == sorted(original_fonts.values())
            _assert_font_lengths(reopened)
    finally:
        paper.doc.close()
