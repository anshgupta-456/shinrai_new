"""W2.1 / W2.5 — DocumentIR adapter.

Typed blocks are derived from the existing parse (no new layout model).
The IR is additive on /ingest; frozen ``source_kind`` + ``chunks[].content``
stay byte-stable. No LLM.
"""
from __future__ import annotations

import asyncio

import httpx

from shinrai_ingest.document_ir import build_document_ir, classify_block
from shinrai_ingest.identity import extract_identity
from shinrai_ingest.server import build_app
from shinrai_ingest.types import ParsedDocument, Section, StructuredTable, TextSegment


def test_classify_kv_table_caption_page_num_and_prose():
    assert classify_block("合計: 1,234") == "kv"
    assert classify_block("Activity                 USD mm\nCash from Operations     340.1") == "table"
    assert classify_block("表1 キャッシュ・フロー計算書") == "caption"
    assert classify_block("Figure 2. Revenue by region") == "caption"
    assert classify_block("12") == "page_num"
    assert classify_block("Page 3 of 12") == "page_num"
    assert classify_block("2023") == "paragraph"
    assert classify_block("# 契約書") == "heading"
    assert classify_block("The parties agree the governing law is Japan.") == "paragraph"


def test_build_document_ir_assigns_kinds_and_reading_order():
    text = (
        "VanArsdel Ltd.\n\n"
        "表1 営業CF\n\n"
        "Activity                 USD mm\nCash from Operations     340.1\n\n"
        "合計: 1,234\n\n"
        "3\n"
    )
    parsed = ParsedDocument(
        text=text,
        segments=[TextSegment(kind="page", index=0, char_start=0, char_end=len(text))],
        page_count=1,
        source_kind="text",
    )
    ir = build_document_ir(parsed, identity=extract_identity(text, "pack.txt"), profile="report")
    kinds = [b["kind"] for b in ir["blocks"]]
    assert "caption" in kinds
    assert "table" in kinds
    assert "kv" in kinds
    assert "page_num" in kinds
    orders = [b["reading_order"] for b in ir["blocks"]]
    assert orders == list(range(len(orders)))
    assert ir["profile"] == "report"
    assert ir["page_count"] == 1
    assert all("text" in b and "block_id" in b for b in ir["blocks"])


def test_table_grids_from_structured_tables_do_not_duplicate_body():
    table = StructuredTable(
        table_index=0,
        page_number=1,
        rows=[["月", "金額"], ["1月", "100"]],
        row_count=2,
        column_count=2,
        markdown="",
    )
    parsed = ParsedDocument(text="月\t金額\n1月\t100", tables=[table], page_count=1)
    ir = build_document_ir(parsed, identity={"lang": "ja"}, profile="spreadsheet")
    assert ir["tables"][0]["cells"] == [["月", "金額"], ["1月", "100"]]
    assert ir["tables"][0]["col_labels"] == ["月", "金額"]


def test_section_heading_becomes_a_heading_block():
    text = "契約書\n\n本文の段落です。"
    parsed = ParsedDocument(
        text=text,
        sections=[
            Section(
                section_id="s0",
                parent_id=None,
                level=1,
                heading="契約書",
                section_path="契約書",
                char_start=0,
                char_end=len(text),
                page_start=1,
                page_end=1,
            )
        ],
    )
    ir = build_document_ir(parsed, profile="prose")
    assert ir["blocks"][0]["kind"] == "heading"
    assert ir["blocks"][0]["text"] == "契約書"


def test_ingest_returns_document_ir_without_touching_frozen_keys():
    body = (
        "VanArsdel Ltd.\nInvestor Relations Pack\nFY2023 Q2\n\n"
        "Cash from operations was 340.1 million USD.\n"
    )

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("pack.txt", body.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    payload = asyncio.run(go()).json()
    assert "source_kind" in payload and "chunks" in payload
    assert "document_ir" in payload
    assert payload["document_ir"]["blocks"]
    assert all("index" in c and "content" in c for c in payload["chunks"])
    assert all(not c["content"].startswith("VanArsdel Ltd. ▸") for c in payload["chunks"])
