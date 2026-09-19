"""W2.4 — document quality report.

Badly-OCR'd files must not index silently. The report is additive on /ingest
and never mutates cited chunk content or geometry (TRUST).
"""
from __future__ import annotations

import asyncio

import httpx

from shinrai_ingest.chunker import Chunk
from shinrai_ingest.quality import build_quality_report, stamp_ocr_confidence
from shinrai_ingest.server import build_app
from shinrai_ingest.types import TextSegment


def _chunk(content: str, **kw) -> Chunk:
    return Chunk(
        index=kw.get("index", 0),
        content=content,
        char_start=kw.get("char_start", 0),
        char_end=kw.get("char_end", len(content)),
        primary_content=kw.get("primary_content", content),
        page_start=kw.get("page_start", 1),
        page_end=kw.get("page_end", 1),
        meta=kw.get("meta"),
    )


def test_native_office_doc_is_clean():
    q = build_quality_report(
        ocr_used=False,
        page_count=2,
        parser_meta={"chars_per_page": [800, 640]},
        chunks=[_chunk("見積金額は10万円です。")],
        tables=[],
    )
    assert q["ocr_used"] is False
    assert q["tables_detected"] == 0
    assert q["tables_with_structure"] == 0
    assert q["empty_pages"] == []
    assert q["low_confidence_pages"] == []
    assert q["reading_order_confidence"] == 1.0
    assert "ocr_used" not in q["warnings"]
    assert "mean_confidence" not in q


def test_ocr_sparse_pages_and_unparsed_tables_warn():
    parent = _chunk(
        "Activity    USD mm\nCash from Operations    340.1",
        meta={"block_type": "table", "table_id": 0},
    )
    q = build_quality_report(
        ocr_used=True,
        page_count=3,
        parser_meta={
            "chars_per_page": [12, 400, 8],
            "ocr_page_confidence": [0.41, 0.92, 0.38],
        },
        chunks=[parent],
        tables=[{}, {}],
    )
    assert q["ocr_used"] is True
    assert q["mean_confidence"] == 0.57
    assert q["low_confidence_pages"] == [1, 3]
    assert q["empty_pages"] == [1, 3]
    assert q["tables_detected"] == 2
    assert q["tables_with_structure"] == 0
    assert "ocr_used" in q["warnings"]
    assert "sparse_pages" in q["warnings"]
    assert "low_ocr_confidence" in q["warnings"]
    assert "unparsed_tables" in q["warnings"]
    assert "reading_order_confidence" not in q


def test_row_chunks_count_as_structured_tables():
    chunks = [
        _chunk("hdr", meta={"block_type": "table", "table_id": 0}),
        _chunk("Cash from Operations    340.1", meta={"block_type": "table_row", "table_id": 0}),
        _chunk("other", meta={"block_type": "table", "table_id": 1}),
        _chunk("row", meta={"block_type": "table_row", "table_id": 1}),
    ]
    q = build_quality_report(ocr_used=False, chunks=chunks, tables=[])
    assert q["tables_detected"] == 2
    assert q["tables_with_structure"] == 2
    assert "unparsed_tables" not in q["warnings"]


def test_stamp_ocr_confidence_is_per_page_and_does_not_touch_content():
    rows = [
        _chunk("page one body", page_start=1, page_end=1, meta={"block_type": "prose"}),
        _chunk("page two body", page_start=2, page_end=2, meta={"block_type": "prose"}),
    ]
    before = [c.content for c in rows]
    q = build_quality_report(
        ocr_used=True,
        page_count=2,
        parser_meta={"ocr_page_confidence": [0.41, 0.95], "chars_per_page": [200, 200]},
        chunks=rows,
    )
    stamp_ocr_confidence(rows, q, parser_meta={"ocr_page_confidence": [0.41, 0.95]})
    assert [c.content for c in rows] == before
    assert rows[0].meta["ocr_confidence"] == 0.41
    assert rows[1].meta["ocr_confidence"] == 0.95


def test_stamp_is_noop_without_confidence():
    ch = _chunk("clean prose", meta={"block_type": "prose"})
    q = build_quality_report(ocr_used=False, chunks=[ch])
    stamp_ocr_confidence([ch], q)
    assert "ocr_confidence" not in (ch.meta or {})


def test_ingest_returns_quality_and_does_not_inject_it_into_content():
    text = "VanArsdel Ltd.\nInvestor Relations Pack\nFY2023 Q2\n\nCash from operations 340.1\n"

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("pack.txt", text.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    body = asyncio.run(go()).json()
    assert "source_kind" in body and "chunks" in body
    q = body["quality"]
    assert q["ocr_used"] is False
    assert q["reading_order_confidence"] == 1.0
    assert all("ocr_used" not in c["content"] for c in body["chunks"])
    assert all(not c["content"].startswith("{") for c in body["chunks"])
