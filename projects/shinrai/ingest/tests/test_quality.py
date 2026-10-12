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
            "image_pages": [1, 3],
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


# ── which pages count as UNREAD ────────────────────────────────────────────────────────────────────────────────────────────
# Measured 2026-10-11 on a real store: ten ordinary short documents (a one-slide deck, a short contract, a small spreadsheet, a
# CSV) were all flagged "sparse pages" because a page under 150 characters was called empty. With the Files chip now naming the
# pages ("Page 1 could not be read") and offering "Read again", that false alarm is not harmless. A page is unread when it is
# practically blank, or when it is a PICTURE page (it carries an image) that OCR never read and that has little text — the
# brochure's chart pages, whose only text was a 24-character title.


def _q(chars, **meta):
    return build_quality_report(ocr_used=bool(meta.get("ocr_pages")), page_count=len(chars), parser_meta={"chars_per_page": chars, **meta})


def test_a_short_page_of_real_text_is_not_unread():
    q = _q([25])  # "Pay 5,000 JPY by Friday."
    assert q["empty_pages"] == []
    assert "sparse_pages" not in q["warnings"]


def test_a_short_complete_document_is_not_unread():
    q = _q([96])  # a one-slide deck, a short contract, a small sheet
    assert q["empty_pages"] == [] and q["warnings"] == []


def test_a_blank_page_is_unread():
    q = _q([800, 0, 3, 800])
    assert q["empty_pages"] == [2, 3]
    assert "sparse_pages" in q["warnings"]


def test_a_picture_page_with_only_a_title_and_no_ocr_reading_is_unread():
    """The brochure: pages 11 and 12 carry chart images; the text layer holds a 24-character title."""
    q = _q([2000, 24, 24, 27, 900], image_pages=[2, 3, 4])
    assert q["empty_pages"] == [2, 3, 4]
    assert "sparse_pages" in q["warnings"]


def test_a_picture_page_that_ocr_read_is_not_unread_even_if_it_is_short():
    """A scanned delivery note: ~110 characters, all of them OCR. That is a reading, not a gap."""
    q = _q([110, 24], image_pages=[1, 2], ocr_pages=[1])
    assert q["empty_pages"] == [2]


def test_a_picture_page_with_plenty_of_text_is_not_unread():
    q = _q([541], image_pages=[1])
    assert q["empty_pages"] == []


def test_a_page_ocr_read_is_not_unread_unless_it_is_blank():
    assert _q([2], ocr_pages=[1])["empty_pages"] == [1], "OCR ran and found nothing: still a blank page"
    assert _q([30], image_pages=[1], ocr_pages=[1])["empty_pages"] == []


def test_without_image_information_only_blank_pages_count():
    """A format with no page images to look at (a spreadsheet, a plain text file) is never 'sparse' for being short."""
    assert _q([12, 40, 149])["empty_pages"] == []
    assert _q([12, 0, 149])["empty_pages"] == [2]
