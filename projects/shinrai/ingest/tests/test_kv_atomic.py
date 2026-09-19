"""W3.2 — KV blocks stay atomic.

A form/invoice line like ``合計: 1,234`` is the highest-value retrieval unit
on that page. The chunker must not pack it into surrounding prose, must not
hard-split the value, and must emit one piece per KV line. Cited spans still
slice the source. No LLM.
"""
from __future__ import annotations

from shinrai_ingest.chunk_meta import extract_chunk_meta
from shinrai_ingest.chunker import chunk_parsed, chunk_sections
from shinrai_ingest.types import ParsedDocument, TextSegment


def _doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
    )


def _primaries(chunks) -> list[str]:
    return [c.primary_content for c in chunks]


def test_kv_line_is_not_merged_into_surrounding_prose():
    prose = "This invoice covers the quarter just closed."
    kv = "合計: 1,234"
    more = "Thank you for your continued business."
    text = f"{prose}\n\n{kv}\n\n{more}"
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=0)
    assert kv in _primaries(chunks)
    hit = next(c for c in chunks if c.primary_content == kv)
    assert prose not in hit.content
    assert more not in hit.primary_content
    assert text[hit.char_start : hit.char_end] == kv
    assert extract_chunk_meta(hit)["block_type"] == "kv"


def test_each_kv_line_is_its_own_chunk():
    text = "Issuer: VanArsdel Ltd.\nPeriod: FY2023 Q2\n合計: 1,234"
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    primaries = _primaries(chunks)
    assert "Issuer: VanArsdel Ltd." in primaries
    assert "Period: FY2023 Q2" in primaries
    assert "合計: 1,234" in primaries
    for c in chunks:
        assert text[c.char_start : c.char_end] == c.primary_content


def test_oversize_kv_line_is_never_hard_split():
    kv = "合計: " + ("9" * 400)
    text = ("x" * 80) + "\n\n" + kv
    chunks = chunk_sections(_doc(text), max_chars=100, overlap=0)
    hits = [c for c in chunks if c.primary_content.startswith("合計:")]
    assert len(hits) == 1
    assert hits[0].primary_content == kv
    assert text[hits[0].char_start : hits[0].char_end] == kv


def test_kv_chunk_does_not_take_prose_overlap():
    prose = "a" * 90 + "。"
    kv = "支払期限: 毎月25日"
    text = f"{prose}\n\n{kv}"
    chunks = chunk_sections(_doc(text), max_chars=100, overlap=20)
    hit = next(c for c in chunks if c.primary_content == kv)
    assert hit.content == kv
    assert hit.primary_content == kv


def test_short_prose_paragraphs_still_merge():
    text = "最初の段落です。\n\n二つ目の段落です。"
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    assert len(chunks) == 1
    assert chunks[0].content == "最初の段落です。\n\n二つ目の段落です。"


def test_clock_time_is_not_a_kv_block():
    text = "The call starts at 12:30 in Tokyo.\n\nPlease join five minutes early."
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    assert len(chunks) == 1
    assert "12:30" in chunks[0].content
    assert chunks[0].primary_content.count("\n\n") == 1
