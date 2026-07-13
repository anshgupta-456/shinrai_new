"""Structure-aware chunking tests (document-first RAG, Stage 3).

Covers the four Stage-3 guarantees: (1) fallback-equivalence — a section-less
doc is chunked byte-for-byte like ``chunk_parsed``; (2) never-cross-heading —
no chunk (nor its overlap tail) spans a heading boundary; (3) never-split-a-
table — a table block stays whole; (4) offset + page-span + overlap survival.
Plus the e2e upgrade: docx section tagging is now EXACT (both sections tagged).
"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest

from shinrai_ingest.chunker import Chunk, chunk_parsed, chunk_sections
from shinrai_ingest.parsers.markdown import MarkdownParser
from shinrai_ingest.parsers.xlsx import XlsxParser
from shinrai_ingest.sections import assign_sections
from shinrai_ingest.server import build_app
from shinrai_ingest.types import ParsedDocument, Section, TextSegment

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CONTRACT = json.loads((Path(__file__).resolve().parent / "contract_v1.json").read_text())
NS = {"tenant_id": "tenant-1", "product": "corporate"}


def _doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
    )


# ── (1) fallback-equivalence: no sections → verbatim chunk_parsed ────────────
@pytest.mark.parametrize(
    "text,mc,ov",
    [
        ("", 1000, 200),
        ("   \n\n  ", 1000, 200),
        ("solo body", 1000, 200),
        ("para one.\n\npara two.\n\npara three.", 12, 0),
        ("alpha\n\nbeta\n\ngamma", 100, 20),
        ("これは長い日本語の文章です。" * 60, 100, 20),  # forces hard-split
    ],
)
def test_fallback_equivalence_byte_for_byte(text, mc, ov):
    parsed = _doc(text)  # no sections
    assert chunk_sections(parsed, mc, ov) == chunk_parsed(parsed, mc, ov)


def test_fallback_equivalence_with_page_segments():
    text = "page one body.\n\npage two body."
    parsed = ParsedDocument(
        text=text,
        segments=[
            TextSegment(kind="page", index=0, char_start=0, char_end=14),
            TextSegment(kind="page", index=1, char_start=16, char_end=len(text)),
        ],
    )
    assert chunk_sections(parsed, 100, 20) == chunk_parsed(parsed, 100, 20)


# ── (2) never cross a heading + (4) offset survival ─────────────────────────
def test_no_chunk_crosses_a_heading_and_offsets_survive():
    md = "# 章1\n\n" + ("これは本文です。" * 40) + "\n\n# 章2\n\n" + ("これも本文です。" * 40)
    parsed = MarkdownParser().parse(md.encode(), "a.md")
    assert [s.section_path for s in parsed.sections] == ["章1", "章2"]

    chunks = chunk_sections(parsed, max_chars=200, overlap=50)
    h2 = parsed.sections[1].char_start
    for ch in chunks:
        # primary span never straddles the 章2 boundary
        assert not (ch.char_start < h2 < ch.char_end)
        # absolute offsets point at the real substring (citation primitive)
        assert parsed.text[ch.char_start : ch.char_end] == ch.primary_content

    # exact tagging: BOTH sections are represented, none invented
    assign_sections(chunks, parsed.sections)
    tagged = {c.section_path for c in chunks if c.section_id}
    assert tagged == {"章1", "章2"}


def test_overlap_tail_never_bleeds_across_a_heading():
    # section 1 ends with a distinctive token; section 2's first chunk must NOT
    # carry it as an overlap tail.
    md = "# A\n\n" + ("body ") * 60 + "ZZZEND\n\n# B\n\nfresh start here."
    parsed = MarkdownParser().parse(md.encode(), "b.md")
    chunks = chunk_sections(parsed, max_chars=120, overlap=40)
    assign_sections(chunks, parsed.sections)
    b_chunks = [c for c in chunks if c.section_path == "B"]
    assert b_chunks
    assert all("ZZZEND" not in c.content for c in b_chunks)


# ── (3) never split a table ─────────────────────────────────────────────────
def test_table_block_is_never_split():
    rows = "\n".join(f"項目{i}\t{i * 100}円" for i in range(60))  # one big \t-table block
    md = "# 明細\n\n" + rows + "\n\n# 備考\n\n短い補足。"
    parsed = MarkdownParser().parse(md.encode(), "t.md")
    chunks = chunk_sections(parsed, max_chars=200, overlap=50)
    # first AND last row live in the SAME chunk → the table was not cut mid-row
    assert any(
        "項目0\t0円" in c.primary_content and "項目59\t5900円" in c.primary_content
        for c in chunks
    ), "table was split across chunks"


def test_prose_still_hard_splits_when_oversize():
    # a NON-table oversize paragraph must still be hard-split (unchanged rule)
    md = "# P\n\n" + ("あ" * 900)
    parsed = MarkdownParser().parse(md.encode(), "p.md")
    chunks = chunk_sections(parsed, max_chars=200, overlap=0)
    assert len(chunks) > 1
    assert all(len(c.primary_content) <= 200 for c in chunks)


# ── page spans preserved through section chunking ───────────────────────────
def test_page_spans_survive_section_chunking_xlsx():
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "S1"
    for i in range(40):
        wb.active.append([f"a{i}", i])
    ws2 = wb.create_sheet("S2")
    for i in range(40):
        ws2.append([f"b{i}", i])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = XlsxParser().parse(buf.getvalue(), "s.xlsx")
    chunks = chunk_sections(parsed, max_chars=200, overlap=50)
    assign_sections(chunks, parsed.sections)
    for c in chunks:
        # a chunk's page must match its section's sheet number
        if c.section_path == "S1":
            assert c.page_start == 1 and c.page_end == 1
        elif c.section_path == "S2":
            assert c.page_start == 2 and c.page_end == 2
    assert {c.section_path for c in chunks if c.section_id} == {"S1", "S2"}


# ── e2e: exact tagging in the /ingest response ──────────────────────────────
def test_e2e_docx_exact_section_tagging():
    from docx import Document

    d = Document()
    d.add_heading("見積書", 1)
    for _ in range(20):
        d.add_paragraph("本見積の金額は税抜きで表示しています。" * 3)
    d.add_heading("備考", 1)
    for _ in range(20):
        d.add_paragraph("納期は別途ご相談ください。" * 3)
    buf = io.BytesIO()
    d.save(buf)

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest", files={"file": ("q.docx", buf.getvalue())}, data=NS
            )

    body = asyncio.run(go()).json()
    tagged = {c["section_path"] for c in body["chunks"] if c["section_id"]}
    assert tagged == {"見積書", "備考"}  # both, exactly — Stage-3 upgrade
    # frozen contract still intact
    for key in CONTRACT["frozen_top_level_keys"]:
        assert key in body
