"""Chunker behavior gate (INGEST-PLAN step 2).

Ports internal-rag's chunker contract into executable form: JA sentence
split, exact char-offset survival through strip, the paragraph→sentence→
hard-window ladder, page-span mapping, and overlap/primary_content
semantics. The lift is byte-faithful — these tests pin the behaviors the
TRUST chain (char-span → bbox resolution) depends on.
"""
from __future__ import annotations

from shinrai_ingest.chunker import chunk_parsed, chunk_text
from shinrai_ingest.types import ParsedDocument, TextSegment

JA_PARA = (
    "信頼は一日にして成らず。"
    "シンライは日本企業のためのオンプレミスAIワークスペースである。"
    "すべての引用は原典の矩形に遡る！"
    "承認なくして送信なし？"
)


def test_empty_text_yields_no_chunks():
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []


def test_small_text_single_chunk_spans_exact():
    text = "  hello world  "
    chunks = chunk_text(text)
    assert len(chunks) == 1
    c = chunks[0]
    # chunk_text strips before parsing, so spans index the STRIPPED text
    assert c.content == "hello world"
    assert (c.char_start, c.char_end) == (0, len("hello world"))
    assert c.primary_content == c.content


def test_char_spans_survive_strip_and_index_into_original():
    text = "\n\n  最初の段落です。  \n\n二つ目の段落です。\n\n"
    parsed = ParsedDocument(text=text)
    # max_chars small enough that the two paragraphs do NOT merge — for
    # unmerged pieces the span slices the ORIGINAL text to exactly the
    # content (leading/trailing whitespace stripped WITH offset tracking)
    chunks = chunk_parsed(parsed, max_chars=12, overlap=0)
    assert len(chunks) == 2
    for c in chunks:
        assert text[c.char_start : c.char_end] == c.content
    assert chunks[0].content == "最初の段落です。"
    assert chunks[1].content == "二つ目の段落です。"

    # merged-paragraph chunks: content is the normalized "\n\n" join, and the
    # span covers first-piece start .. last-piece end of the ORIGINAL text
    merged = chunk_parsed(parsed, max_chars=1000, overlap=0)
    assert len(merged) == 1
    m = merged[0]
    assert m.content == "最初の段落です。\n\n二つ目の段落です。"
    assert text[m.char_start :].startswith("最初の段落です。")
    assert text[: m.char_end].endswith("二つ目の段落です。")


def test_ja_sentence_split_ladder():
    # paragraph > max_chars forces the sentence ladder; JA terminators 。！？
    parsed = ParsedDocument(text=JA_PARA)
    chunks = chunk_parsed(parsed, max_chars=40, overlap=0)
    assert len(chunks) >= 2
    for c in chunks:
        assert JA_PARA[c.char_start : c.char_end] == c.content
    # sentence boundaries respected: every chunk ends on a JA terminator
    assert all(c.content[-1] in "。！？!?．" for c in chunks)


def test_hard_window_split_when_no_sentence_boundary():
    run = "あ" * 250  # no terminators at all
    chunks = chunk_text(run, max_chars=100, overlap=0)
    assert [len(c.content) for c in chunks] == [100, 100, 50]
    for c in chunks:
        assert run[c.char_start : c.char_end] == c.content


def test_overlap_semantics_content_vs_primary():
    a = "一" * 90 + "。"
    b = "二" * 90 + "。"
    text = a + "\n\n" + b
    chunks = chunk_text(text, max_chars=100, overlap=20)
    assert len(chunks) == 2
    first, second = chunks
    assert first.content == first.primary_content == a
    # overlap chunk: content = prev tail + \n\n + cur; spans point at CUR only
    assert second.content == a[-20:] + "\n\n" + b
    assert second.primary_content == b
    assert text[second.char_start : second.char_end] == b


def test_page_span_mapping_over_page_segments():
    p1 = "一ページ目の本文です。" * 3
    p2 = "二ページ目の本文です。" * 3
    text = p1 + "\n\n" + p2
    segments = [
        TextSegment(kind="page", index=0, char_start=0, char_end=len(p1)),
        TextSegment(kind="page", index=1, char_start=len(p1), char_end=len(text)),
    ]
    parsed = ParsedDocument(text=text, segments=segments)

    # one big chunk spanning both pages -> 1..2
    whole = chunk_parsed(parsed, max_chars=10_000, overlap=0)
    assert len(whole) == 1
    assert (whole[0].page_start, whole[0].page_end) == (1, 2)

    # small chunks -> page-local chunks map to their own page (1-based)
    small = chunk_parsed(parsed, max_chars=40, overlap=0)
    assert small[0].page_start == 1
    assert small[-1].page_end == 2
    for c in small:
        assert c.page_start is not None and c.page_end is not None


def test_token_count_is_char_count():
    chunks = chunk_text("abc def", max_chars=100, overlap=0)
    assert chunks[0].token_count == len(chunks[0].content)
