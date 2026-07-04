"""LiteParse adapter gate (INGEST-PLAN step 5) — REAL engine on the Mac:
born-digital JA fixture → exact page-segment offsets + valid canonical
regions; a search_items phrase bbox passes the render-verified overlay;
plain text parses and screenshot is cleanly refused; a no-text PDF without
an OCR server FAILS CLOSED.

The WS step-10 eval (char-bigram recall ≥0.907) is the gate that blesses
this lane as the spine — these tests prove correctness, not recall.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from shinrai_ingest.adapters.liteparse_text import (
    LiteParseTextParser,
    OcrUnavailable,
    PAGE_JOIN,
    _safe_suffix,
    find_phrase_boxes,
)
from shinrai_ingest.types import LayoutRegion
from shinrai_ingest.chunker import chunk_parsed
from shinrai_ingest.guards import GuardRejection
from tests.fixtures.build_fixtures import build_rect_pdf
from tests.overlay import assert_region_has_ink, check_golden, draw_overlay, render_page

FIXTURES = Path(__file__).resolve().parent / "fixtures"
JA_PDF = FIXTURES / "ja_born_digital.pdf"
JA_PHRASE = "アンケート調査概要"


@pytest.fixture(scope="module")
def parser() -> LiteParseTextParser:
    return LiteParseTextParser(ocr_server_url=None)


@pytest.fixture(scope="module")
def ja_parsed(parser):
    return parser.parse(JA_PDF.read_bytes(), "ja_born_digital.pdf")


def test_ja_fixture_parses_born_digital(ja_parsed):
    assert ja_parsed.source_kind == "born_digital"
    assert ja_parsed.ocr_used is False
    assert ja_parsed.page_count == 1
    assert JA_PHRASE in ja_parsed.text


def test_page_segment_offsets_are_exact(ja_parsed):
    page_segments = [s for s in ja_parsed.segments if s.kind == "page"]
    assert len(page_segments) == ja_parsed.page_count
    rebuilt = PAGE_JOIN.join(
        ja_parsed.text[s.char_start : s.char_end] for s in page_segments
    )
    assert rebuilt == ja_parsed.text


def test_chunks_get_page_spans_from_real_parse(ja_parsed):
    chunks = chunk_parsed(ja_parsed, max_chars=400, overlap=0)
    assert chunks
    for c in chunks:
        assert c.page_start == 1 and c.page_end == 1


def test_regions_are_valid_canonical_boxes(ja_parsed):
    assert ja_parsed.layout_regions, "TextItems must surface as regions"
    for r in ja_parsed.layout_regions:
        assert r.element_type == "text"
        assert r.page_number == 1
        x0, y0, x1, y1 = r.bbox
        assert 0 <= x0 < x1 and 0 <= y0 < y1


def test_density_analytics_recorded(ja_parsed):
    meta = ja_parsed.parser_meta
    assert meta["chars_per_page"][0] > 150  # born-digital JA page is dense
    assert meta["low_density_pages"] == []


def test_phrase_bbox_lands_on_the_phrase(ja_parsed):
    """THE §6.1 TRUST primitive: phrase → bbox → render → the box sits on the
    ink. This is the per-parser golden overlay fixture for this lane.
    (find_phrase_boxes is ours: LiteParse's search_items is unusable through
    the 2.0.7 Python binding — native fn rejects the wrapper's dataclass.)"""
    boxes = find_phrase_boxes(ja_parsed.layout_regions, JA_PHRASE)
    assert boxes, f"phrase {JA_PHRASE!r} not found"
    box = boxes[0]

    img = render_page(JA_PDF.read_bytes(), dpi=150)
    assert_region_has_ink(img, box, dpi=150)
    check_golden("liteparse_ja_phrase_overlay", draw_overlay(img, [box], dpi=150))


def test_phrase_spanning_adjacent_regions_merges_boxes():
    regions = [
        LayoutRegion(0, "text", 1, [10.0, 10.0, 50.0, 20.0], "信頼は"),
        LayoutRegion(1, "text", 1, [52.0, 10.0, 90.0, 20.0], "一日にして"),
        LayoutRegion(2, "text", 1, [92.0, 10.0, 130.0, 20.0], "成らず"),
    ]
    boxes = find_phrase_boxes(regions, "一日にして成らず")
    assert boxes == [[52.0, 10.0, 130.0, 20.0]]
    assert find_phrase_boxes(regions, "存在しない語") == []


def test_plain_text_parses_and_screenshot_refused(parser):
    doc = parser.parse("# 見出し\n\n本文です。".encode(), "memo.md")
    assert doc.source_kind == "text"
    assert doc.text.startswith("# 見出し")
    with pytest.raises(GuardRejection) as e:
        parser.screenshot_pages(b"plain", "memo.txt")
    assert e.value.status_code == 415


def test_scan_without_ocr_server_fails_closed(parser):
    # the rect fixture has ZERO text — a scan lookalike; no OCR server → 503
    with pytest.raises(OcrUnavailable) as e:
        parser.parse(build_rect_pdf(), "scan.pdf")
    assert e.value.status_code == 503


def test_image_tesseract_fallback_is_explicit(monkeypatch):
    import io

    import PIL.Image
    import shinrai_ingest.adapters.liteparse_text as liteparse_text

    class Proc:
        returncode = 0
        stdout = "O 10 80mm\n120mm\nt=15\n"
        stderr = ""

    monkeypatch.setattr(liteparse_text, "_TESSERACT_FALLBACK", True)
    monkeypatch.setattr(liteparse_text.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(liteparse_text.subprocess, "run", lambda *args, **kwargs: Proc())

    img = PIL.Image.new("RGB", (120, 80), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = LiteParseTextParser(ocr_server_url=None).parse(buf.getvalue(), "sketch.png")
    assert doc.source_kind == "image_ocr"
    assert doc.ocr_used is True
    assert "120mm" in doc.text
    assert doc.parser_meta["ocr_engine"] == "tesseract"


def test_filename_never_touches_the_filesystem():
    assert _safe_suffix("../../etc/passwd.pdf") == ".pdf"
    assert _safe_suffix("evil/../name.PDF") == ".pdf"
    assert _safe_suffix("noext") == ".bin"
    assert _safe_suffix("weird.→") == ".bin"
