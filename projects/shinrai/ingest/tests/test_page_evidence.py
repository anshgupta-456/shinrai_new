"""The parser tells the quality card which pages carry a picture and which pages OCR read.

A page is "unread" when it is a picture page that OCR never read and that has little text (shinrai_ingest/quality.py). That needs
two facts only the parser has: the pages holding an image (from the PDF itself) and the pages OCR produced text for (items whose
confidence is below 1.0 — the text layer's own items are exactly 1.0).
"""
from __future__ import annotations

import io
import types

import PIL.Image
import pytest
from shinrai_ingest.adapters import liteparse_text as lt
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.quality import build_quality_report
from tests.fixtures.build_fixtures import build_short_text_pdf


@pytest.fixture(autouse=True)
def _no_picture_pass(monkeypatch):
    """These tests are about which pages OCR read and which carry pictures; reading the pictures themselves is test_image_text.py."""
    from shinrai_ingest.adapters import image_text

    monkeypatch.setattr(image_text, "IMAGE_OCR_MAX_IMAGES", 0)


def _image_pdf(pages: int) -> bytes:
    """A PDF whose every page is one picture (what a scan or an infographic export looks like)."""
    imgs = [PIL.Image.new("RGB", (120, 80), (200 - 40 * i, 120, 255)) for i in range(pages)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="PDF", save_all=pages > 1, append_images=imgs[1:])
    return buf.getvalue()


def test_the_pages_that_hold_an_image_are_found_in_the_pdf():
    assert lt._pdf_image_pages(_image_pdf(3)) == [1, 2, 3]


def test_a_text_only_pdf_has_no_image_pages():
    assert lt._pdf_image_pages(build_short_text_pdf()) == []


def test_unreadable_bytes_have_no_image_pages_and_do_not_raise():
    assert lt._pdf_image_pages(b"not a pdf at all") == []
    assert lt._pdf_image_pages(b"") == []


def _item(text, confidence):
    return types.SimpleNamespace(text=text, x=1.0, y=1.0, width=50.0, height=10.0, confidence=confidence)


class Engine:
    """Page 1: native text only. Page 2: a title and nothing else. Page 3: OCR read it."""

    def parse(self, path):  # noqa: ANN001
        return types.SimpleNamespace(
            pages=[
                types.SimpleNamespace(text="Native " * 40, text_items=[_item("Native " * 40, 1.0)]),
                types.SimpleNamespace(text="Chart title", text_items=[_item("Chart title", 1.0)]),
                types.SimpleNamespace(text="Delivery note 12 cartons received", text_items=[_item("Delivery note 12 cartons received", 0.97)]),
            ]
        )


def _parse(monkeypatch, pdf):
    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 0)  # not under test here
    parser = LiteParseTextParser("http://127.0.0.1:8829/ocr")
    parser._engine = lambda dpi=None: Engine()  # type: ignore[method-assign]
    return parser.parse(pdf, "brochure.pdf")


def test_the_pages_ocr_read_are_recorded(monkeypatch):
    doc = _parse(monkeypatch, _image_pdf(3))
    assert doc.parser_meta["ocr_pages"] == [3]


def test_the_image_pages_are_recorded(monkeypatch):
    doc = _parse(monkeypatch, _image_pdf(3))
    assert doc.parser_meta["image_pages"] == [1, 2, 3]


def test_the_card_calls_only_the_picture_page_nobody_read_unread(monkeypatch):
    """Page 1 has plenty of text, page 3 was read by OCR; page 2 is a picture with a title and nothing read off it."""
    doc = _parse(monkeypatch, _image_pdf(3))
    q = build_quality_report(ocr_used=doc.ocr_used, page_count=doc.page_count, parser_meta=doc.parser_meta, text=doc.text, page_segments=doc.segments)
    assert q["empty_pages"] == [2]
    assert "sparse_pages" in q["warnings"]


def test_a_short_text_document_is_not_flagged(monkeypatch):
    class Short:
        def parse(self, path):  # noqa: ANN001
            return types.SimpleNamespace(pages=[types.SimpleNamespace(text="Q4 Rollout Plan. Pilot starts 3 February.", text_items=[_item("Q4 Rollout Plan. Pilot starts 3 February.", 1.0)])])

    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 0)
    parser = LiteParseTextParser("http://127.0.0.1:8829/ocr")
    parser._engine = lambda dpi=None: Short()  # type: ignore[method-assign]
    doc = parser.parse(build_short_text_pdf(), "short.pdf")
    q = build_quality_report(ocr_used=doc.ocr_used, page_count=doc.page_count, parser_meta=doc.parser_meta, text=doc.text, page_segments=doc.segments)
    assert q["empty_pages"] == []
    assert q["warnings"] == []


def test_a_rescued_page_counts_as_read(monkeypatch):
    """The rescue pass re-reads page 2; once it has text from OCR it is in ocr_pages and is no longer unread."""

    class Flooded:
        calls = 0

        def parse(self, path):  # noqa: ANN001
            Flooded.calls += 1
            import pypdfium2 as pdfium

            doc = pdfium.PdfDocument(str(path))
            n = len(doc)
            doc.close()
            if n == 1:  # the single-page re-read: OCR works
                return types.SimpleNamespace(pages=[types.SimpleNamespace(text="283 Total Candidates " * 8, text_items=[_item("283 Total Candidates " * 8, 0.98)])])
            return Engine().parse(path)

    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 12)
    parser = LiteParseTextParser("http://127.0.0.1:8829/ocr")
    parser._engine = lambda dpi=None: Flooded()  # type: ignore[method-assign]
    doc = parser.parse(_image_pdf(3), "brochure.pdf")
    assert 2 in doc.parser_meta["ocr_pages"]
    q = build_quality_report(ocr_used=doc.ocr_used, page_count=doc.page_count, parser_meta=doc.parser_meta, text=doc.text, page_segments=doc.segments)
    assert q["empty_pages"] == []
    assert q["rescued_pages"] == [2]
