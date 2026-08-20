"""Heuristic heading detection for formats with no style information (PDF/OCR/txt).

Conservative: a false negative is today's behavior; a false positive would
fragment the section tree. Numbered / 第N章 / ALL-CAPS short lines only.
"""
from __future__ import annotations

from shinrai_ingest.headings import detect_headings
from shinrai_ingest.sections import build_sections


def test_numbered_and_jp_chapter_headings():
    text = (
        "第1章 総則\n\n"
        "この規程は当社の会計処理を定める。\n\n"
        "1.2 適用範囲\n\n"
        "国内子会社にも適用する。\n\n"
        "This is a long sentence that must never be treated as a heading because it ends with a period and is far too long to be a title.\n"
    )
    markers = detect_headings(text)
    assert [m.text for m in markers] == ["第1章 総則", "1.2 適用範囲"]
    assert markers[0].level == 1
    assert markers[1].level == 2
    secs = build_sections(markers, len(text))
    assert [s.section_path for s in secs] == ["第1章 総則", "第1章 総則 › 1.2 適用範囲"]


def test_allcaps_short_line_is_heading():
    text = "CASH FLOW STATEMENT\n\nCash from operations 340.1\n"
    markers = detect_headings(text)
    assert [m.text for m in markers] == ["CASH FLOW STATEMENT"]
    assert markers[0].level == 1


def test_prose_and_table_rows_are_not_headings():
    text = (
        "The company reported consolidated revenue of 340.1 million USD in the quarter.\n"
        "Cash from operations    340.1\n"
        "Cash from investing     (12.4)\n"
        "items 0\t0 yen\n"
    )
    assert detect_headings(text) == []


def test_sentence_terminated_line_is_not_a_heading():
    text = "Overview.\n\nBody paragraph follows.\n"
    assert detect_headings(text) == []


def test_ingest_plain_text_tags_heuristic_sections():
    import asyncio

    import httpx

    from shinrai_ingest.server import build_app

    text = (
        "第1章 総則\n\n"
        "この規程は当社の会計処理を定める。\n\n"
        "1.2 適用範囲\n\n"
        "国内子会社にも適用する。\n"
    )

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("policy.txt", text.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    body = asyncio.run(go()).json()
    paths = {s["section_path"] for s in body["sections"]}
    assert "第1章 総則" in paths
    assert "第1章 総則 › 1.2 適用範囲" in paths
    tagged = {c["section_path"] for c in body["chunks"] if c["section_id"]}
    assert tagged.issubset(paths)
    assert tagged
