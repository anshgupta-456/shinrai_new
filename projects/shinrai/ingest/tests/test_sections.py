"""Section tree tests (document-first RAG, Stage 2).

Covers the deterministic tree builder + assignment (synthetic markers/chunks,
exact), the per-parser heading extraction (docx styles, md ATX, xlsx sheets),
the e2e additive response (sections[] + per-chunk section_id/section_path), and
backward compatibility (unstructured formats → empty sections, null tags, frozen
contract intact).
"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import httpx

from shinrai_ingest.chunker import Chunk
from shinrai_ingest.parsers.csv import CsvParser
from shinrai_ingest.parsers.docx import DocxParser
from shinrai_ingest.parsers.markdown import MarkdownParser
from shinrai_ingest.parsers.xlsx import XlsxParser
from shinrai_ingest.sections import (
    HeadingMarker,
    assign_sections,
    build_sections,
    section_for_span,
)
from shinrai_ingest.server import build_app

FIXTURES = Path(__file__).resolve().parent / "fixtures"
JA_PDF = FIXTURES / "ja_born_digital.pdf"
CONTRACT = json.loads((Path(__file__).resolve().parent / "contract_v1.json").read_text())
NS = {"tenant_id": "tenant-1", "product": "corporate"}


# ── build_sections: nesting, trails, char_end ────────────────────────────────
def test_build_sections_nested_hierarchy_and_paths():
    markers = [
        HeadingMarker(0, 1, "第1章"),
        HeadingMarker(10, 2, "1.1 目的"),
        HeadingMarker(30, 2, "1.2 範囲"),
        HeadingMarker(50, 1, "第2章"),
    ]
    secs = build_sections(markers, 100)
    assert [s.section_id for s in secs] == ["s0", "s1", "s2", "s3"]
    assert [s.level for s in secs] == [1, 2, 2, 1]
    assert [s.parent_id for s in secs] == [None, "s0", "s0", None]
    assert [s.section_path for s in secs] == [
        "第1章",
        "第1章 › 1.1 目的",
        "第1章 › 1.2 範囲",
        "第2章",
    ]
    # nested char_end: 第1章 covers its subsections up to 第2章
    assert (secs[0].char_start, secs[0].char_end) == (0, 50)
    assert (secs[1].char_start, secs[1].char_end) == (10, 30)
    assert (secs[2].char_start, secs[2].char_end) == (30, 50)
    assert (secs[3].char_start, secs[3].char_end) == (50, 100)


def test_section_for_span_returns_deepest():
    markers = [HeadingMarker(0, 1, "A"), HeadingMarker(10, 2, "B"), HeadingMarker(40, 1, "C")]
    secs = build_sections(markers, 60)
    assert section_for_span(secs, 5, 6).section_id == "s0"      # in A, before B
    assert section_for_span(secs, 20, 25).section_id == "s1"    # in B (deepest)
    assert section_for_span(secs, 50, 55).section_id == "s2"    # in C
    assert section_for_span(secs, 100, 101) is None             # beyond all


def test_assign_sections_tags_by_chunk_start():
    markers = [HeadingMarker(0, 1, "A"), HeadingMarker(10, 2, "B")]
    secs = build_sections(markers, 40)
    chunks = [
        Chunk(index=0, content="x", char_start=2, char_end=8),
        Chunk(index=1, content="y", char_start=12, char_end=20),
    ]
    assign_sections(chunks, secs)
    assert (chunks[0].section_id, chunks[0].section_path) == ("s0", "A")
    assert (chunks[1].section_id, chunks[1].section_path) == ("s1", "A › B")


def test_assign_sections_noop_without_sections():
    chunks = [Chunk(index=0, content="x", char_start=0, char_end=1)]
    assign_sections(chunks, [])
    assert chunks[0].section_id is None and chunks[0].section_path is None


# ── per-parser heading extraction ────────────────────────────────────────────
def test_docx_heading_styles_build_sections():
    from docx import Document

    d = Document()
    d.add_heading("契約書", 1)
    d.add_paragraph("前文です。")
    d.add_heading("第1条 目的", 2)
    d.add_paragraph("本契約は目的を定める。")
    d.add_heading("第2条 範囲", 2)
    d.add_paragraph("範囲を定める。")
    buf = io.BytesIO()
    d.save(buf)

    doc = DocxParser().parse(buf.getvalue(), "k.docx")
    assert [s.level for s in doc.sections] == [1, 2, 2]
    assert [s.section_path for s in doc.sections] == [
        "契約書",
        "契約書 › 第1条 目的",
        "契約書 › 第2条 範囲",
    ]
    assert all(s.page_start == 1 for s in doc.sections)
    # the section spans point at real text: 第1条 section contains its body
    s1 = doc.sections[1]
    assert "本契約は目的を定める。" in doc.text[s1.char_start : s1.char_end]


def test_markdown_atx_headings_build_sections():
    md = "# 概要\n\n本文。\n\n## 詳細\n\n詳しく。\n\n# 結論\n\nおわり。"
    doc = MarkdownParser().parse(md.encode(), "a.md")
    assert [s.level for s in doc.sections] == [1, 2, 1]
    assert [s.section_path for s in doc.sections] == ["概要", "概要 › 詳細", "結論"]
    # text unchanged (byte-identical to the plain-text lane)
    assert doc.text.startswith("# 概要")
    # each heading marker sits at the '#'
    assert doc.text[doc.sections[0].char_start] == "#"


def test_markdown_no_headings_no_sections():
    doc = MarkdownParser().parse("just a note, no headings".encode(), "n.md")
    assert doc.sections == []


def test_xlsx_each_sheet_is_a_section():
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "売上"
    wb.active.append(["月", "金額"])
    ws2 = wb.create_sheet("経費")
    ws2.append(["項目", "額"])
    buf = io.BytesIO()
    wb.save(buf)

    doc = XlsxParser().parse(buf.getvalue(), "b.xlsx")
    assert [s.heading for s in doc.sections] == ["売上", "経費"]
    assert [s.section_path for s in doc.sections] == ["売上", "経費"]
    assert [s.level for s in doc.sections] == [1, 1]
    assert [(s.page_start, s.page_end) for s in doc.sections] == [(1, 1), (2, 2)]


def test_csv_has_no_sections():
    doc = CsvParser().parse(b"a,b\n1,2\n", "x.csv")
    assert doc.sections == []


# ── e2e additive response ────────────────────────────────────────────────────
def _post(app, filename: str, data_bytes: bytes):
    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post("/ingest", files={"file": (filename, data_bytes)}, data=NS)

    return asyncio.run(go())


def test_e2e_docx_response_carries_sections_and_chunk_tags():
    from docx import Document

    d = Document()
    d.add_heading("見積書", 1)
    # long body so the chunker actually splits within/after the section
    for _ in range(20):
        d.add_paragraph("本見積の金額は税抜きで表示しています。" * 3)
    d.add_heading("備考", 1)
    d.add_paragraph("納期は別途ご相談ください。" * 5)
    buf = io.BytesIO()
    d.save(buf)

    body = _post(build_app(), "quote.docx", buf.getvalue()).json()
    # additive top-level sections[]
    assert body["sections"], "sections[] should be present and non-empty"
    real_paths = {"見積書", "備考"}
    assert {s["section_path"] for s in body["sections"]} == real_paths
    # every chunk carries the additive tags (frozen keys still present too)
    for c in body["chunks"]:
        assert "section_id" in c and "section_path" in c
        for key in CONTRACT["frozen_chunk_keys"]:
            assert key in c
    # Stage-2 tagging is by where a chunk STARTS (the flat chunker may merge a
    # short heading into a chunk that began in the previous section — Stage 3
    # makes this exact). So: at least the document-start section is tagged, and
    # every non-null tag is a REAL section path (never invented).
    tagged = {c["section_path"] for c in body["chunks"] if c["section_id"]}
    assert "見積書" in tagged
    assert tagged.issubset(real_paths)


def test_e2e_pdf_fallback_lane_keeps_additive_keys():
    """PDF/LiteParse still carries additive section keys. Heuristic headings may
    populate them when the page text looks like a title; they stay null when it
    does not. Frozen contract is unchanged either way."""
    body = _post(build_app(), "ja.pdf", JA_PDF.read_bytes()).json()
    for key in CONTRACT["frozen_top_level_keys"]:
        assert key in body
    assert "sections" in body
    for c in body["chunks"]:
        assert "section_id" in c and "section_path" in c
        for key in CONTRACT["frozen_chunk_keys"]:
            assert key in c
    for s in body["sections"]:
        assert s["section_path"] and s["heading"]
