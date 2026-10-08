"""An OCR server that is DOWN says nothing about the document — and every page and frame is read.

Measured 2026-10-06 with the model tunnel down: every PDF and image came back 422 "OCR could not process this
document's pages", including born-digital PDFs with a perfect text layer, because LiteParse asks OCR to look at a
sparse page as well and reports the unreachable server as "OCR failed". The BE takes a 422 as a verdict on the file
and never retries it. Now an unreachable OCR server makes the parser read the text layer without OCR; a page with
no text layer (a scan, an image) is a 503 the BE retries later. An OCR server that ANSWERED and refused a page is
still a 422. Also: a GIF goes through the image lane (it detoured into ImageMagick, absent on Windows, and 500'd),
and a multi-page TIFF — a fax — becomes one page per frame instead of its first page only.
"""
from __future__ import annotations

import io

import PIL.Image
import pytest
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.types import ParsedDocument
from tests.fixtures.build_fixtures import build_rect_pdf, build_short_text_pdf

UNREACHABLE = "http://127.0.0.1:1/ocr"  # nothing listens on port 1


def test_a_born_digital_page_is_read_from_its_text_layer_when_ocr_is_unreachable():
    doc = LiteParseTextParser(UNREACHABLE).parse(build_short_text_pdf(), "invoice.pdf")
    assert "SHORT-TEXT-MARKER Invoice INV-77" in doc.text
    assert doc.ocr_used is False
    assert doc.parser_meta["ocr_unavailable"] is True


def test_a_scan_is_a_retryable_503_not_a_verdict_on_the_file():
    with pytest.raises(GuardRejection) as e:
        LiteParseTextParser(UNREACHABLE).parse(build_rect_pdf(), "scan.pdf")
    assert e.value.status_code == 503
    assert "unreachable" in e.value.detail_en


def _image(fmt: str, frames: int = 1) -> bytes:
    imgs = [PIL.Image.new("RGB", (80, 50), (255, 255 - 40 * i, 255)) for i in range(frames)]
    buf = io.BytesIO()
    imgs[0].save(buf, format=fmt, save_all=frames > 1, append_images=imgs[1:])
    return buf.getvalue()


def test_an_image_waits_for_ocr_too():
    with pytest.raises(GuardRejection) as e:
        LiteParseTextParser(UNREACHABLE).parse(_image("PNG"), "photo.png")
    assert e.value.status_code == 503


def test_an_ocr_server_that_refused_a_page_is_still_422(monkeypatch):
    class Engine:
        def parse(self, path):  # noqa: ANN001
            raise RuntimeError("OCR failed: OCR failed for all 1 page(s): server returned 413 Payload Too Large")

    parser = LiteParseTextParser(UNREACHABLE)
    monkeypatch.setattr(parser, "_engine", lambda dpi=None: Engine())
    with pytest.raises(GuardRejection) as e:
        parser.parse(build_short_text_pdf(), "huge-page.pdf")
    assert e.value.status_code == 422


@pytest.fixture
def pages_handed_to_ocr(monkeypatch):
    """Stand in for the PDF lane behind the image lane: record how many pages the image became."""
    seen: dict = {}

    class Lane:
        def parse(self, data: bytes, filename: str) -> ParsedDocument:
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(data)
            try:
                seen["pages"] = len(pdf)
            finally:
                pdf.close()
            return ParsedDocument(text="read", source_kind="ocr", page_count=seen["pages"], ocr_used=True)

    monkeypatch.setattr(LiteParseTextParser, "_native_image_parser", lambda self: Lane())
    return seen


def test_a_gif_goes_through_the_image_lane(pages_handed_to_ocr):
    doc = LiteParseTextParser(UNREACHABLE).parse(_image("GIF"), "scan.gif")
    assert doc.text == "read"
    assert pages_handed_to_ocr["pages"] == 1


def test_every_frame_of_a_multipage_tiff_becomes_a_page(pages_handed_to_ocr):
    doc = LiteParseTextParser(UNREACHABLE).parse(_image("TIFF", frames=3), "fax.tif")
    assert pages_handed_to_ocr["pages"] == 3
    assert doc.parser_meta["image_frames"] == 3


def test_an_animated_gif_is_read_as_one_page_not_its_animation_frames(pages_handed_to_ocr):
    LiteParseTextParser(UNREACHABLE).parse(_image("GIF", frames=4), "banner.gif")
    assert pages_handed_to_ocr["pages"] == 1
