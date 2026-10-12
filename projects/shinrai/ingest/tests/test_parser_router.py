"""ParserRouter routing + wiring tests (document-first RAG, Stage 1).

Delegation is proven with a fake fallback (no LiteParse engine needed): owned
extensions (docx/xlsx/csv/md/markdown) must NOT reach the fallback; everything
else (pdf/png/pptx/txt/unknown/extensionless) MUST. The ``.md`` case is the
regression the discarded attempt shipped (it keyed markdown under "markdown"
so ``.md`` fell through to the fallback). Plus an e2e post through the real
``build_app()`` to prove the router is wired into the server and the frozen
contract still holds.
"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest

from shinrai_ingest.parser_router import ParserRouter
from shinrai_ingest.server import build_app
from shinrai_ingest.types import ParsedDocument, TextSegment

CONTRACT = json.loads((Path(__file__).resolve().parent / "contract_v1.json").read_text())
NS = {"tenant_id": "tenant-1", "product": "corporate"}


class _FakeFallback:
    """Records the extensions routed to it; returns a sentinel document."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        self.calls.append(filename)
        return ParsedDocument(
            text="FALLBACK",
            segments=[TextSegment(kind="text", index=0, char_start=0, char_end=8)],
            source_kind="born_digital",
        )


# ── routing ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["a.pdf", "b.png", "c.jpg", "deck.pptx", "d.txt", "n.json", "noext"])
def test_non_owned_extensions_delegate_to_fallback(name):
    fb = _FakeFallback()
    out = ParserRouter(fallback=fb).parse(b"%PDF-or-whatever", name)
    assert fb.calls == [name]
    assert out.text == "FALLBACK"


def test_markdown_extension_is_routed_native_not_fallback():
    """The discarded attempt's bug: `.md` must reach MarkdownParser, not fall
    through to the LiteParse fallback."""
    fb = _FakeFallback()
    out = ParserRouter(fallback=fb).parse("# 見出し\n\n本文。".encode(), "note.md")
    assert fb.calls == []  # never delegated
    assert out.source_kind == "text"
    assert out.text.startswith("# 見出し")


@pytest.mark.parametrize("name", ["a.markdown", "b.MD"])
def test_markdown_aliases_and_case_route_native(name):
    fb = _FakeFallback()
    out = ParserRouter(fallback=fb).parse(b"# h\n\nbody", name)
    assert fb.calls == []
    assert out.source_kind == "text"


def test_csv_routed_native():
    fb = _FakeFallback()
    out = ParserRouter(fallback=fb).parse(b"a,b\n1,2\n", "x.csv")
    assert fb.calls == []
    assert out.source_kind == "text"
    assert out.text == "a\tb\n1\t2"


def test_owned_office_extensions_do_not_delegate():
    from openpyxl import Workbook
    from docx import Document

    dbuf = io.BytesIO()
    d = Document()
    d.add_paragraph("hello")
    d.save(dbuf)
    xbuf = io.BytesIO()
    wb = Workbook()
    wb.active.append(["a", "b"])
    wb.save(xbuf)

    fb = _FakeFallback()
    router = ParserRouter(fallback=fb)
    assert router.parse(dbuf.getvalue(), "a.docx").source_kind == "office"
    assert router.parse(xbuf.getvalue(), "b.xlsx").source_kind == "office"
    assert fb.calls == []


def test_router_fail_closed_on_bad_office_does_not_delegate():
    """A corrupt owned file raises (fail-closed) — it must NOT be silently
    handed to the fallback (which would mask the bad upload)."""
    from shinrai_ingest.guards import GuardRejection

    fb = _FakeFallback()
    with pytest.raises(GuardRejection):
        ParserRouter(fallback=fb).parse(b"not a docx", "bad.docx")
    assert fb.calls == []


# ── e2e through the real server (router wired into build_app) ────────────────
def _post_ingest(app, filename: str, data_bytes: bytes):
    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post("/ingest", files={"file": (filename, data_bytes)}, data=NS)

    return asyncio.run(go())


def test_e2e_docx_through_router_and_contract():
    from docx import Document

    buf = io.BytesIO()
    d = Document()
    d.add_heading("見積書", level=1)
    d.add_paragraph("金額は10万円です。")
    d.save(buf)

    app = build_app()
    r = _post_ingest(app, "quote.docx", buf.getvalue())
    assert r.status_code == 200
    body = r.json()
    for key in CONTRACT["frozen_top_level_keys"]:
        assert key in body
    assert body["source_kind"] == "office"
    assert body["source_kind"] in CONTRACT["source_kinds"]
    assert body["chunks"]
    assert any("見積書" in c["content"] for c in body["chunks"])
    assert any("金額は10万円です。" in c["content"] for c in body["chunks"])


def test_e2e_xlsx_through_router():
    from openpyxl import Workbook

    buf = io.BytesIO()
    wb = Workbook()
    ws = wb.active
    ws.title = "明細"
    ws.append(["品目", "単価"])
    ws.append(["部品A", 500])
    wb.save(buf)

    app = build_app()
    r = _post_ingest(app, "sheet.xlsx", buf.getvalue())
    assert r.status_code == 200
    body = r.json()
    assert body["source_kind"] == "office"
    assert any("部品A\t500" in c["content"] for c in body["chunks"])


# ── pictures inside Word / Excel files ─────────────────────────────────────────────────────────────────────────────────────


def test_word_and_excel_get_the_fallbacks_image_reader():
    """The OCR lane lives in the LiteParse parser; the native Word and Excel parsers read their pictures through it."""
    sentinel = object()

    class Fallback:
        def parse(self, data, filename):  # noqa: ANN001
            raise AssertionError("not used")

        def new_image_reader(self):
            return sentinel

    router = ParserRouter(fallback=Fallback())
    for ext in ("docx", "xlsx"):
        assert router._native[ext]._factory() is sentinel, ext


def test_a_fallback_without_an_image_reader_means_no_pictures_are_read():
    class Fallback:
        def parse(self, data, filename):  # noqa: ANN001
            raise AssertionError("not used")

    router = ParserRouter(fallback=Fallback())
    assert router._native["docx"]._factory is None and router._native["xlsx"]._factory is None
