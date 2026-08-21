"""Unlimited-OCR markdown split + handwritten glyph repair."""
from __future__ import annotations

from shinrai_ingest.adapters.unlimited_ocr import markdown_to_page_segments, repair_ocr_glyphs


def test_ternary_question_mark_misread_as_two_is_repaired():
    raw = "int a = (b > c) 2. b : c;"
    assert repair_ocr_glyphs(raw) == "int a = (b > c) ? b : c;"


def test_chapter_two_is_not_rewritten():
    raw = "Chapter 2. Building: the compiler"
    assert repair_ocr_glyphs(raw) == raw


def test_markdown_pages_apply_repair_before_offsets():
    md = "<PAGE>\nOperators\nint a = (b > c) 2. b : c;\n"
    text, segs = markdown_to_page_segments(md)
    assert "(b > c) ? b : c" in text
    assert "2. b" not in text
    assert segs and segs[0].char_end == len(text)
