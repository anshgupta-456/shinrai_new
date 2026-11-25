"""test_pdf_pages_closed.py — every pdfium page a helper opens is closed before its document.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A page object left to the garbage collector sits in a reference cycle, so it is freed only when the cyclic collector
runs — which can be in the middle of PdfDocument.close() walking the document's set of open pages. pypdfium2 then raises
"RuntimeError: Set changed size during iteration" and the document fails at random (seen once in the full ingest suite:
test_ocr_rescue, from _guard_pdf_pixels). With the collector held off, a page that was not closed is still open when its
document closes, so the race is caught every time rather than once in a few hundred runs.
"""
from __future__ import annotations

import gc
import io

import pypdfium2 as pdfium
import pytest

from shinrai_ingest.adapters import liteparse_text, odl_tables


_DOCUMENT = pdfium.PdfDocument  # the real class, kept before any test patches it


def _pdf(pages: int = 3) -> bytes:
    doc = _DOCUMENT.new()
    for _ in range(pages):
        doc.new_page(595, 842).close()
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


class _Checked(pdfium.PdfDocument):
    """A document that records which of its pages were still open when it was closed."""

    open_at_close: list[int] = []

    def close(self, _by_parent: bool = False):  # noqa: D401 - pypdfium2's signature
        if self.raw:
            live = [w() for w in self._kids]
            _Checked.open_at_close.append(sum(1 for k in live if k is not None and k.raw))
        return super().close(_by_parent)


@pytest.fixture()
def checked(monkeypatch):
    _Checked.open_at_close = []
    monkeypatch.setattr(liteparse_text.pdfium, "PdfDocument", _Checked)
    was = gc.isenabled()
    gc.disable()
    try:
        yield _Checked.open_at_close
    finally:
        if was:
            gc.enable()


def test_the_pixel_guard_closes_every_page_it_measured(checked):
    parser = liteparse_text.LiteParseTextParser.__new__(liteparse_text.LiteParseTextParser)
    parser.dpi = 300.0
    assert parser._guard_pdf_pixels(_pdf()) == 300.0
    assert checked == [0], checked


def test_the_native_text_reader_closes_every_page_and_text_page(checked):
    assert liteparse_text._pdf_native_page_texts(_pdf()) == ["", "", ""]
    assert checked == [0], checked


def test_the_table_lane_page_heights_close_every_page(checked):
    # odl_tables imports the same pypdfium2 module object, so the patch above covers it.
    assert odl_tables._page_heights(_pdf()) == {1: 842.0, 2: 842.0, 3: 842.0}
    assert checked == [0], checked
