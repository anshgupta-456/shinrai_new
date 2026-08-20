"""W3.2 leftovers — page cuts, caption+table, page-number drop.

KV atomicity is covered in test_kv_atomic.py. These rules stay heuristic until
a layout model exists; they must not rewrite cited spans of real prose.
"""
from __future__ import annotations

from shinrai_ingest.chunker import _looks_like_table, chunk_parsed, chunk_sections
from shinrai_ingest.types import ParsedDocument, TextSegment


def _doc(text: str, pages: list[tuple[int, int]] | None = None) -> ParsedDocument:
    segs = []
    if pages:
        segs = [
            TextSegment(kind="page", index=i, char_start=a, char_end=b)
            for i, (a, b) in enumerate(pages)
        ]
    return ParsedDocument(text=text, segments=segs)


def test_two_row_header_and_value_is_a_table():
    block = "Activity                 USD mm\nCash from Operations     340.1"
    assert _looks_like_table(block)
    p1 = "Cash from operations was 340.1 million USD in this period."
    p2 = "Investing cash was negative twelve point four."
    text = p1 + "\n\n" + p2
    parsed = _doc(text, [(0, len(p1)), (len(p1), len(text))])
    chunks = chunk_sections(
        parsed,
        max_chars=1000,
        overlap=0,
        extra_bounds=[len(p1)],
    )
    primaries = [c.primary_content for c in chunks]
    assert p1 in primaries
    assert p2 in primaries
    assert all(p1 not in c.primary_content or p2 not in c.primary_content for c in chunks)


def test_caption_stays_with_the_following_table():
    cap = "表1 キャッシュ・フロー"
    table = "Activity                 USD mm\nCash from Operations     340.1"
    text = f"{cap}\n\n{table}"
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    assert len(chunks) == 1
    assert cap in chunks[0].primary_content
    assert "340.1" in chunks[0].primary_content


def test_lone_page_number_is_not_emitted_as_a_chunk():
    prose = "The parties agree the governing law is Japan."
    text = f"{prose}\n\n12\n\nThank you."
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    primaries = [c.primary_content.strip() for c in chunks]
    assert "12" not in primaries
    assert any(prose in p for p in primaries)


def test_lone_year_is_not_dropped_as_a_page_number():
    text = "Fiscal year\n\n2023\n\nThe parties agree the governing law is Japan."
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    assert any("2023" in (c.primary_content or "") for c in chunks)


def test_prose_without_extra_bounds_still_merges():
    text = "最初の段落です。\n\n二つ目の段落です。"
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=0)
    assert len(chunks) == 1
