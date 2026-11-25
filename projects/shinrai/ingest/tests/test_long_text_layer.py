"""A long PDF that carries its own text is read without LiteParse's page OCR.

Measured 2026-11-08 on a 1,373-page textbook (Database System Concepts, an e-mail attachment): with OCR enabled LiteParse
spent ~2 s on EVERY page — 9 OCR requests for 20 born-digital pages, none of whose results was kept, because the text layer
already held every word (OCR off: 0.2 s for the same 20 pages). The whole book needed hours; Core's 20-minute budget cut
each attempt, twelve of them, reported as "the document parser could not be reached". When a document is long (>= 200
pages) and its own text layer covers nearly every page, the main read runs without page OCR; the picture pass and the
sparse-page rescue still OCR what they always did (both bounded). Short documents — brochures, attachments, scans — are
read exactly as before.
"""
from __future__ import annotations

import io
import types

import pypdfium2 as pdfium
import pytest

from shinrai_ingest.adapters import liteparse_text as lt
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

TEXT = "Born-digital prose the PDF's own text layer carries in full, line after line. " * 4  # ~300 characters


def _blank_pdf(pages: int) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(200, 200)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


class _Engine:
    def __init__(self, pages: int):
        self.pages = pages

    def parse(self, _path):
        item = types.SimpleNamespace(text=TEXT, x=10.0, y=10.0, width=80.0, height=12.0, confidence=1.0)
        page = types.SimpleNamespace(text=TEXT, text_items=[item], width=200.0, height=200.0)
        return types.SimpleNamespace(pages=[page for _ in range(self.pages)], text=TEXT * self.pages)


def _read(monkeypatch, pages: int, native_rich: int, ocr_url: str | None = "http://ocr.test/ocr"):
    """Parse a `pages`-page PDF whose first `native_rich` pages carry a full text layer; return (main-read OCR flag, meta)."""
    natives = [TEXT if i < native_rich else "" for i in range(pages)]
    monkeypatch.setattr(lt, "_pdf_native_page_texts", lambda _data: list(natives))
    seen: list[bool] = []

    def engine(self, dpi=None, page_ocr=True):
        seen.append(bool(self.ocr_server_url) and page_ocr)
        return _Engine(pages)

    monkeypatch.setattr(LiteParseTextParser, "_engine", engine)
    # the bounded passes are not under test here
    monkeypatch.setattr(LiteParseTextParser, "_read_embedded_images", lambda self, *a, **k: ({}, lt.image_text.PassReport()))
    monkeypatch.setattr(LiteParseTextParser, "_rescue_sparse_pages", lambda self, *a, **k: {})
    doc = LiteParseTextParser(ocr_url).parse(_blank_pdf(pages), "book.pdf")
    return seen[0], doc.parser_meta


def test_a_long_born_digital_pdf_is_read_without_page_ocr(monkeypatch):
    ocr, meta = _read(monkeypatch, pages=250, native_rich=250)
    assert ocr is False
    assert meta.get("page_ocr") == "skipped_text_layer"


def test_a_long_pdf_with_scanned_pages_keeps_page_ocr(monkeypatch):
    ocr, meta = _read(monkeypatch, pages=250, native_rich=200)  # 20% of pages have no text layer: a scan in part
    assert ocr is True
    assert "page_ocr" not in meta


def test_a_short_pdf_is_read_exactly_as_before(monkeypatch):
    ocr, meta = _read(monkeypatch, pages=40, native_rich=40)
    assert ocr is True
    assert "page_ocr" not in meta


def test_the_threshold_is_the_page_count(monkeypatch):
    assert _read(monkeypatch, pages=199, native_rich=199)[0] is True
    assert _read(monkeypatch, pages=200, native_rich=200)[0] is False


def test_the_library_is_told_to_leave_ocr_off(monkeypatch):
    seen: list[dict] = []

    class Recorder:
        def __init__(self, **kwargs):
            seen.append(kwargs)

    monkeypatch.setattr(lt, "LiteParse", Recorder)
    parser = LiteParseTextParser("http://ocr.test/ocr")
    parser._engine(page_ocr=False)
    parser._engine()
    assert seen[0]["ocr_enabled"] is False and "ocr_server_url" not in seen[0]
    assert seen[1]["ocr_enabled"] is True, "every other read keeps page OCR"


def test_no_ocr_server_means_no_page_ocr_either_way(monkeypatch):
    ocr, meta = _read(monkeypatch, pages=250, native_rich=250, ocr_url=None)
    assert ocr is False
    assert "page_ocr" not in meta, "nothing was skipped: there was no OCR to skip"
