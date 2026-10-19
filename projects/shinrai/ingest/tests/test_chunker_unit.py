"""Billion-dollar-grade unit tests for ``shinrai_ingest.chunker``.

The chunker is the TRUST primitive: every chunk's ``char_start``/``char_end``
must slice back to its citable content, and page spans must be exact 1-based
maps. These tests pin every exported function, every branch, JA+EN behavior,
and boundary/edge/fail-soft paths. Pure + hermetic: the chunker is stdlib-only
(``re`` + dataclasses) with NO network/db/subprocess/fs/clock — nothing to mock.

Source: projects/shinrai/ingest/shinrai_ingest/chunker.py
"""
from __future__ import annotations

import pytest

from shinrai_ingest.chunker import (
    Chunk,
    _build_pieces,
    _hard_split_piece,
    _Piece,
    _spans_to_pages,
    _split_paragraphs,
    _split_sentences_with_offsets,
    _strip_with_offsets,
    chunk_parsed,
    chunk_text,
)
from shinrai_ingest.types import ParsedDocument, TextSegment


# ---------------------------------------------------------------------------
# Helpers / invariants
# ---------------------------------------------------------------------------

def _assert_spans_slice_back(text: str, chunks):
    """For unmerged/single chunks, span must slice the ORIGINAL text to content.

    Use only where no paragraph-merge occurred (merged content carries an
    injected ``\\n\\n`` join that does not exist verbatim in the source).
    """
    for c in chunks:
        assert text[c.char_start : c.char_end] == c.content


# ===========================================================================
# Chunk dataclass + token_count property
# ===========================================================================

class TestChunkDataclass:
    def test_defaults(self):
        c = Chunk(index=0, content="hello", char_start=0, char_end=5)
        assert c.primary_content == ""
        assert c.page_start is None
        assert c.page_end is None

    def test_token_count_is_char_count_ascii(self):
        c = Chunk(index=0, content="abcde", char_start=0, char_end=5)
        assert c.token_count == 5

    def test_token_count_counts_codepoints_not_bytes(self):
        # JA: token_count is a CHAR (codepoint) count, NOT a UTF-8 byte count.
        content = "信頼"  # 2 codepoints, 6 UTF-8 bytes
        c = Chunk(index=0, content=content, char_start=0, char_end=2)
        assert c.token_count == 2
        assert c.token_count != len(content.encode("utf-8"))

    def test_token_count_empty(self):
        c = Chunk(index=0, content="", char_start=0, char_end=0)
        assert c.token_count == 0

    def test_token_count_reflects_overlap_content_not_primary(self):
        # token_count keys off content, which for overlap chunks is bigger
        # than primary_content.
        c = Chunk(
            index=1,
            content="TAIL\n\nbody",
            char_start=10,
            char_end=14,
            primary_content="body",
        )
        assert c.token_count == len("TAIL\n\nbody")
        assert c.token_count != len(c.primary_content)


# ===========================================================================
# chunk_text
# ===========================================================================

class TestChunkText:
    def test_empty_string(self):
        assert chunk_text("") == []

    def test_whitespace_only(self):
        assert chunk_text("   \n\n  \t ") == []

    def test_strips_before_parsing_spans_index_stripped_text(self):
        text = "  hello world  "
        chunks = chunk_text(text)
        assert len(chunks) == 1
        c = chunks[0]
        assert c.content == "hello world"
        assert (c.char_start, c.char_end) == (0, len("hello world"))
        assert c.primary_content == c.content

    def test_single_chunk_no_page_spans(self):
        chunks = chunk_text("plain body")
        assert chunks[0].page_start is None
        assert chunks[0].page_end is None

    def test_index_is_zero_based_and_sequential(self):
        run = "x" * 350
        chunks = chunk_text(run, max_chars=100, overlap=0)
        assert [c.index for c in chunks] == list(range(len(chunks)))

    def test_default_params_keep_short_text_one_chunk(self):
        # default max_chars=1000 overlap=200 — short text never splits
        chunks = chunk_text("a short sentence here.")
        assert len(chunks) == 1


# ===========================================================================
# chunk_parsed — core branches
# ===========================================================================

class TestChunkParsedEmpty:
    def test_empty_text_returns_empty(self):
        assert chunk_parsed(ParsedDocument(text="")) == []

    def test_whitespace_only_text_returns_empty(self):
        assert chunk_parsed(ParsedDocument(text="\n\n   \t\n")) == []


class TestChunkParsedNoOverlap:
    def test_overlap_zero_no_tail_injected(self):
        text = "あ" * 90 + "。\n\n" + "い" * 90 + "。"
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=0)
        assert len(chunks) == 2
        for c in chunks:
            assert c.content == c.primary_content

    def test_negative_overlap_treated_as_no_overlap(self):
        text = "あ" * 90 + "。\n\n" + "い" * 90 + "。"
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=-5)
        assert len(chunks) == 2
        for c in chunks:
            assert c.content == c.primary_content

    def test_single_piece_with_positive_overlap_takes_no_overlap_branch(self):
        # len(pieces) <= 1 -> the no-overlap branch even when overlap > 0
        chunks = chunk_parsed(ParsedDocument(text="solo body"), max_chars=1000, overlap=200)
        assert len(chunks) == 1
        assert chunks[0].content == chunks[0].primary_content == "solo body"


class TestChunkParsedOverlap:
    def test_overlap_semantics_content_vs_primary(self):
        a = "一" * 90 + "。"
        b = "二" * 90 + "。"
        text = a + "\n\n" + b
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=20)
        assert len(chunks) == 2
        first, second = chunks
        assert first.content == first.primary_content == a
        # overlap chunk: content = prev tail + \n\n + cur, spans point at CUR only
        assert second.content == a[-20:] + "\n\n" + b
        assert second.primary_content == b
        assert text[second.char_start : second.char_end] == b

    def test_overlap_larger_than_prev_takes_whole_prev_tail(self):
        # overlap > len(prev) -> tail = whole prev text (Python slice clamps)
        a = "一" * 30 + "。"
        b = "二" * 90 + "。"
        text = a + "\n\n" + b
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=1000)
        assert chunks[1].content == a + "\n\n" + b
        assert chunks[1].primary_content == b

    def test_three_pieces_each_overlap_uses_immediate_predecessor(self):
        a = "あ" * 90 + "。"
        b = "い" * 90 + "。"
        c = "う" * 90 + "。"
        text = a + "\n\n" + b + "\n\n" + c
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=10)
        assert len(chunks) == 3
        assert chunks[0].content == a
        assert chunks[1].content == a[-10:] + "\n\n" + b
        assert chunks[2].content == b[-10:] + "\n\n" + c
        # primary always the current piece, spans always slice to current
        assert chunks[1].primary_content == b
        assert chunks[2].primary_content == c
        assert text[chunks[2].char_start : chunks[2].char_end] == c


# ===========================================================================
# char-span fidelity (the TRUST primitive)
# ===========================================================================

class TestSpanFidelity:
    def test_unmerged_pieces_slice_back_exactly(self):
        text = "\n\n  最初の段落です。  \n\n二つ目の段落です。\n\n"
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=12, overlap=0)
        assert len(chunks) == 2
        _assert_spans_slice_back(text, chunks)
        assert chunks[0].content == "最初の段落です。"
        assert chunks[1].content == "二つ目の段落です。"

    def test_merged_paragraph_span_covers_first_to_last(self):
        text = "\n\n  最初の段落です。  \n\n二つ目の段落です。\n\n"
        merged = chunk_parsed(ParsedDocument(text=text), max_chars=1000, overlap=0)
        assert len(merged) == 1
        m = merged[0]
        assert m.content == "最初の段落です。\n\n二つ目の段落です。"
        assert text[m.char_start :].startswith("最初の段落です。")
        assert text[: m.char_end].endswith("二つ目の段落です。")

    def test_hard_window_split_spans_slice_back(self):
        run = "あ" * 250  # no terminators
        chunks = chunk_text(run, max_chars=100, overlap=0)
        assert [len(c.content) for c in chunks] == [100, 100, 50]
        _assert_spans_slice_back(run, chunks)

    def test_ja_sentence_ladder_each_ends_on_terminator(self):
        para = (
            "信頼は一日にして成らず。"
            "シンライは日本企業のためのオンプレミスAIワークスペースである。"
            "すべての引用は原典の矩形に遡る！"
            "承認なくして送信なし？"
        )
        chunks = chunk_parsed(ParsedDocument(text=para), max_chars=40, overlap=0)
        assert len(chunks) >= 2
        _assert_spans_slice_back(para, chunks)
        assert all(c.content[-1] in "。！？!?．" for c in chunks)

    def test_english_sentence_ladder(self):
        # EN terminators . ! ? are in the split class
        para = (
            "Trust is not built in a day. "
            "SHINRAI is an on-prem agentic workspace! "
            "Every citation traces to a rectangle? Yes."
        )
        chunks = chunk_parsed(ParsedDocument(text=para), max_chars=40, overlap=0)
        assert len(chunks) >= 2
        _assert_spans_slice_back(para, chunks)


# ===========================================================================
# _strip_with_offsets
# ===========================================================================

class TestStripWithOffsets:
    def test_blank_returns_none(self):
        assert _strip_with_offsets("   \n\t ", 0) is None
        assert _strip_with_offsets("", 100) is None

    def test_leading_and_trailing_stripped_with_offset(self):
        p = _strip_with_offsets("  body  ", 10)
        assert p is not None
        assert p.text == "body"
        assert p.char_start == 12  # 10 + 2 lead
        assert p.char_end == 16

    def test_no_whitespace(self):
        p = _strip_with_offsets("body", 5)
        assert (p.text, p.char_start, p.char_end) == ("body", 5, 9)

    def test_inner_whitespace_preserved(self):
        p = _strip_with_offsets("  a  b  ", 0)
        assert p.text == "a  b"
        assert p.char_start == 2
        assert p.char_end == 2 + len("a  b")


# ===========================================================================
# _split_paragraphs
# ===========================================================================

class TestSplitParagraphs:
    def test_single_paragraph(self):
        out = _split_paragraphs("just one paragraph")
        assert len(out) == 1
        assert out[0].text == "just one paragraph"
        assert (out[0].char_start, out[0].char_end) == (0, len("just one paragraph"))

    def test_two_paragraphs_blank_line_separator(self):
        text = "first\n\nsecond"
        out = _split_paragraphs(text)
        assert [p.text for p in out] == ["first", "second"]
        assert text[out[0].char_start : out[0].char_end] == "first"
        assert text[out[1].char_start : out[1].char_end] == "second"

    def test_blank_paragraphs_are_dropped(self):
        text = "a\n\n   \n\nb"
        out = _split_paragraphs(text)
        assert [p.text for p in out] == ["a", "b"]

    def test_separator_with_spaces_between_newlines(self):
        # _PARA_SPLIT = \n\s*\n  -> arbitrary whitespace between the newlines
        text = "a\n   \nb"
        out = _split_paragraphs(text)
        assert [p.text for p in out] == ["a", "b"]

    def test_empty_input(self):
        assert _split_paragraphs("") == []

    def test_trailing_separator_no_phantom_piece(self):
        out = _split_paragraphs("only\n\n")
        assert [p.text for p in out] == ["only"]


# ===========================================================================
# _split_sentences_with_offsets
# ===========================================================================

class TestSplitSentences:
    def test_ja_terminators(self):
        text = "一。二！三？"
        out = _split_sentences_with_offsets(text, 0)
        assert [s.text for s in out] == ["一。", "二！", "三？"]
        for s in out:
            assert text[s.char_start : s.char_end] == s.text

    def test_fullwidth_period_and_bang(self):
        text = "甲．乙！"
        out = _split_sentences_with_offsets(text, 0)
        assert [s.text for s in out] == ["甲．", "乙！"]

    def test_no_terminator_single_span(self):
        out = _split_sentences_with_offsets("no terminator here", 0)
        assert len(out) == 1
        assert out[0].text == "no terminator here"

    def test_base_offset_applied(self):
        out = _split_sentences_with_offsets("X。Y。", 100)
        assert out[0].char_start == 100
        assert out[0].char_end == 102

    def test_trailing_text_after_last_terminator(self):
        # "a。tail" -> terminator then leftover with no terminator
        out = _split_sentences_with_offsets("a。tail", 0)
        assert [s.text for s in out] == ["a。", "tail"]

    def test_terminator_followed_by_whitespace_consumed_by_lookahead(self):
        # _SENT_SPLIT consumes trailing \s* after the terminator
        out = _split_sentences_with_offsets("a。 b。", 0)
        # the space after 。 is consumed; second sentence is "b。"
        assert [s.text for s in out] == ["a。", "b。"]

    def test_empty_input(self):
        assert _split_sentences_with_offsets("", 0) == []

    def test_only_terminator(self):
        out = _split_sentences_with_offsets("。", 0)
        assert [s.text for s in out] == ["。"]


# ===========================================================================
# _hard_split_piece
# ===========================================================================

class TestHardSplitPiece:
    def test_oversized_sentence_windowed(self):
        # one sentence longer than max_chars, no internal terminator
        piece = _Piece("あ" * 250, 0, 250)
        out = _hard_split_piece(piece, max_chars=100)
        assert [len(p.text) for p in out] == [100, 100, 50]
        for p in out:
            assert "あ" * 250 == ("あ" * 250)  # sanity
            assert ("あ" * 250)[p.char_start : p.char_end] == p.text

    def test_oversized_sentence_flushes_pending_buffer_first(self):
        # short sentence buffered, then an oversized one -> buffer flushed
        # before windows are emitted, ordering preserved.
        text = "短い。" + "あ" * 250
        piece = _Piece(text, 0, len(text))
        out = _hard_split_piece(piece, max_chars=100)
        assert out[0].text == "短い。"
        # remaining are windows of the long run
        assert "".join(p.text for p in out[1:]) == "あ" * 250
        for p in out:
            assert text[p.char_start : p.char_end] == p.text

    def test_sentences_packed_until_threshold(self):
        # several small sentences packed greedily into buffers <= max_chars
        text = "".join(f"s{i}。" for i in range(10))  # each "sN。" = 3 chars
        piece = _Piece(text, 0, len(text))
        out = _hard_split_piece(piece, max_chars=9)  # 3 sentences per buffer
        for p in out:
            assert len(p.text) <= 9
        assert "".join(p.text for p in out) == text

    def test_buffer_flush_when_adding_would_exceed(self):
        # buf has room for one, the next would push over -> flush, restart buf
        text = "aaaa。bbbb。"  # two 5-char sentences
        piece = _Piece(text, 0, len(text))
        out = _hard_split_piece(piece, max_chars=8)
        assert [p.text for p in out] == ["aaaa。", "bbbb。"]

    def test_single_short_sentence_one_piece(self):
        piece = _Piece("hi。", 0, 3)
        out = _hard_split_piece(piece, max_chars=100)
        assert len(out) == 1
        assert out[0].text == "hi。"

    def test_sentence_exactly_max_chars_not_windowed(self):
        # len == max_chars is NOT > max_chars, so it stays whole (boundary)
        piece = _Piece("あ" * 100, 0, 100)
        out = _hard_split_piece(piece, max_chars=100)
        assert len(out) == 1
        assert out[0].text == "あ" * 100

    def test_offsets_preserved_across_packed_buffer(self):
        text = "ab。cd。"
        piece = _Piece(text, 50, 50 + len(text))
        out = _hard_split_piece(piece, max_chars=100)
        # both pack into one buffer; span covers first start..last end
        assert len(out) == 1
        assert out[0].char_start == 50
        assert out[0].char_end == 50 + len(text)


# ===========================================================================
# _build_pieces
# ===========================================================================

class TestBuildPieces:
    def test_empty(self):
        assert _build_pieces("", max_chars=100) == []
        assert _build_pieces("   \n\n  ", max_chars=100) == []

    def test_paragraphs_merge_with_join_separator(self):
        text = "alpha\n\nbeta"
        out = _build_pieces(text, max_chars=1000)
        assert len(out) == 1
        assert out[0].text == "alpha\n\nbeta"

    def test_paragraphs_split_when_join_would_exceed(self):
        # each para 5 chars; join "\n\n"=2; 5+2+5=12 > 10 -> separate
        text = "aaaaa\n\nbbbbb"
        out = _build_pieces(text, max_chars=10)
        assert [p.text for p in out] == ["aaaaa", "bbbbb"]

    def test_oversized_paragraph_flushes_buffer_then_hard_splits(self):
        # short para buffered, then an oversized para -> buffer flushed,
        # oversized hard-split appended.
        long_para = "あ" * 250
        text = "短文\n\n" + long_para
        out = _build_pieces(text, max_chars=100)
        assert out[0].text == "短文"
        assert "".join(p.text for p in out[1:]) == long_para

    def test_buffer_initialized_then_extended(self):
        # first para sets buf (buf is None branch), second extends it
        text = "x\n\ny"
        out = _build_pieces(text, max_chars=1000)
        assert out[0].text == "x\n\ny"

    def test_trailing_buffer_flushed(self):
        out = _build_pieces("only paragraph", max_chars=1000)
        assert [p.text for p in out] == ["only paragraph"]

    def test_merged_join_offsets_span_first_to_last(self):
        text = "alpha\n\nbeta"
        out = _build_pieces(text, max_chars=1000)
        p = out[0]
        assert p.char_start == 0
        assert p.char_end == len(text)


# ===========================================================================
# _spans_to_pages
# ===========================================================================

class TestSpansToPages:
    def _pages(self, *bounds):
        return [
            TextSegment(kind="page", index=i, char_start=cs, char_end=ce)
            for i, (cs, ce) in enumerate(bounds)
        ]

    def test_chunk_within_single_page_one_based(self):
        pages = self._pages((0, 100), (100, 200))
        assert _spans_to_pages(10, 50, pages) == (1, 1)
        assert _spans_to_pages(120, 180, pages) == (2, 2)

    def test_chunk_spanning_two_pages(self):
        pages = self._pages((0, 100), (100, 200))
        assert _spans_to_pages(50, 150, pages) == (1, 2)

    def test_chunk_spanning_three_pages(self):
        pages = self._pages((0, 100), (100, 200), (200, 300))
        assert _spans_to_pages(50, 250, pages) == (1, 3)

    def test_no_overlap_returns_none_none(self):
        pages = self._pages((0, 100))
        assert _spans_to_pages(200, 300, pages) == (None, None)

    def test_boundary_seg_end_equals_char_start_excluded(self):
        # seg.char_end <= char_start -> excluded (half-open at the start)
        pages = self._pages((0, 100), (100, 200))
        # chunk [100, 150) — page0 ends at 100 (excluded), page1 included
        assert _spans_to_pages(100, 150, pages) == (2, 2)

    def test_boundary_seg_start_equals_char_end_excluded(self):
        pages = self._pages((0, 100), (100, 200))
        # chunk [50, 100) — page1 starts at 100 (excluded), only page0
        assert _spans_to_pages(50, 100, pages) == (1, 1)

    def test_empty_page_segments_returns_none_none(self):
        assert _spans_to_pages(0, 10, []) == (None, None)

    def test_out_of_order_page_segments_min_max_tracked(self):
        # index drives page_no; ensure min/max logic, not first/last
        pages = [
            TextSegment(kind="page", index=2, char_start=200, char_end=300),
            TextSegment(kind="page", index=0, char_start=0, char_end=100),
            TextSegment(kind="page", index=1, char_start=100, char_end=200),
        ]
        assert _spans_to_pages(50, 250, pages) == (1, 3)


# ===========================================================================
# chunk_parsed — page-span integration
# ===========================================================================

class TestChunkParsedPageSpans:
    def test_page_span_mapping(self):
        p1 = "一ページ目の本文です。" * 3
        p2 = "二ページ目の本文です。" * 3
        text = p1 + "\n\n" + p2
        segments = [
            TextSegment(kind="page", index=0, char_start=0, char_end=len(p1)),
            TextSegment(kind="page", index=1, char_start=len(p1), char_end=len(text)),
        ]
        parsed = ParsedDocument(text=text, segments=segments)

        whole = chunk_parsed(parsed, max_chars=10_000, overlap=0)
        assert len(whole) == 1
        assert (whole[0].page_start, whole[0].page_end) == (1, 2)

        small = chunk_parsed(parsed, max_chars=40, overlap=0)
        assert small[0].page_start == 1
        assert small[-1].page_end == 2
        for c in small:
            assert c.page_start is not None and c.page_end is not None

    def test_segments_present_but_no_page_kind_leaves_spans_none(self):
        # segments exist but none are kind=="page" -> no page mapping branch
        text = "body text here"
        segments = [TextSegment(kind="text", index=0, char_start=0, char_end=len(text))]
        chunks = chunk_parsed(ParsedDocument(text=text, segments=segments))
        assert chunks[0].page_start is None
        assert chunks[0].page_end is None

    def test_no_segments_leaves_spans_none(self):
        chunks = chunk_parsed(ParsedDocument(text="body", segments=[]))
        assert chunks[0].page_start is None
        assert chunks[0].page_end is None

    def test_page_spans_assigned_with_overlap_use_current_span(self):
        # overlap chunks set spans to CURRENT piece; pages follow current span
        p1 = "あ" * 90 + "。"
        p2 = "い" * 90 + "。"
        text = p1 + "\n\n" + p2
        segments = [
            TextSegment(kind="page", index=0, char_start=0, char_end=len(p1) + 2),
            TextSegment(kind="page", index=1, char_start=len(p1) + 2, char_end=len(text)),
        ]
        parsed = ParsedDocument(text=text, segments=segments)
        chunks = chunk_parsed(parsed, max_chars=100, overlap=20)
        assert len(chunks) == 2
        # second chunk's span points at p2 (page 2)
        assert chunks[1].page_start == 2
        assert chunks[1].page_end == 2


# ===========================================================================
# Boundary / robustness
# ===========================================================================

class TestBoundaries:
    def test_max_chars_one_windows_every_codepoint(self):
        run = "あい"  # no terminator -> hard window of size 1
        chunks = chunk_text(run, max_chars=1, overlap=0)
        assert [c.content for c in chunks] == ["あ", "い"]

    def test_paragraph_exactly_max_chars_stays_whole(self):
        # len == max_chars is not > max_chars -> goes through the buffer path,
        # never hard-split.
        para = "x" * 100
        out = _build_pieces(para, max_chars=100)
        assert len(out) == 1
        assert out[0].text == para

    def test_paragraph_one_over_max_hard_splits(self):
        para = "x" * 101  # no terminator
        out = _build_pieces(para, max_chars=100)
        assert [len(p.text) for p in out] == [100, 1]

    def test_crlf_blank_line_is_a_separator(self):
        # \r\n\r\n contains \n\s*\n? \r is not matched by \s*? actually \r IS \s.
        text = "a\r\n\r\nb"
        out = _split_paragraphs(text)
        # the \r before \n is whitespace; piece text strips it
        assert [p.text for p in out] == ["a", "b"]

    def test_mixed_ja_en_document_round_trips(self):
        text = (
            "Hello world. これは日本語の文です。"
            "Second English sentence! 二番目の日本語！\n\n"
            "Third paragraph with a tail."
        )
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=30, overlap=0)
        assert len(chunks) >= 2
        _assert_spans_slice_back(text, chunks)

    def test_text_with_only_terminators_no_letters(self):
        chunks = chunk_text("。。。", max_chars=100, overlap=0)
        # one paragraph, sentences split on each terminator
        assert len(chunks) == 1
        assert chunks[0].content == "。。。"

    def test_large_overlap_param_does_not_crash(self):
        a = "一" * 90 + "。"
        b = "二" * 90 + "。"
        text = a + "\n\n" + b
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=10_000)
        assert len(chunks) == 2


# ===========================================================================
# Determinism (hermetic / no clock / no randomness)
# ===========================================================================

class TestDeterminism:
    def test_repeated_calls_identical(self):
        text = "段落一です。\n\n段落二です。\n\n" + "あ" * 250
        parsed = ParsedDocument(text=text)
        first = chunk_parsed(parsed, max_chars=80, overlap=15)
        second = chunk_parsed(parsed, max_chars=80, overlap=15)
        assert [(c.index, c.content, c.char_start, c.char_end) for c in first] == [
            (c.index, c.content, c.char_start, c.char_end) for c in second
        ]


# ===========================================================================
# GAP CLOSURES (adversarial coverage critic) — added cases below.
# Targets: latent correctness claims, untested branches, the TRUST invariant
# (content vs primary_content / char-span fidelity), and bilingual edges.
# ===========================================================================


class TestSentenceSplitRegexTruth:
    """Pin the EXACT terminator class: `[。．!?！?]`. ASCII '.' is NOT in it.

    The suite claimed an 'EN sentence ladder ending on .' — but a long English
    paragraph whose only delimiters are ASCII periods will NOT split on them.
    These pin the real, deployment-relevant behavior so a regex 'fix' that
    silently changes citation spans would turn this RED.
    """

    def test_ascii_period_is_NOT_a_terminator(self):
        # Three ASCII-period sentences, no JA/bang/question terminator.
        out = _split_sentences_with_offsets("one. two. three.", 0)
        assert len(out) == 1
        assert out[0].text == "one. two. three."

    def test_ascii_exclaim_and_question_ARE_terminators(self):
        out = _split_sentences_with_offsets("a! b? c", 0)
        assert [s.text for s in out] == ["a!", "b?", "c"]

    def test_long_ascii_period_paragraph_does_not_sentence_split(self):
        # No terminator in the class -> _hard_split_piece windows by size, it
        # does NOT break on the ASCII periods.
        para = "word. " * 50  # 300 chars, only ASCII periods
        piece = _Piece(para, 0, len(para))
        out = _hard_split_piece(piece, max_chars=100)
        # windowed into size buckets (lowercase after the period is not a sentence start), each ending at whitespace so no word is
        # cut in two (2026-10-16: they used to be cut at exactly 100 characters, mid-word); offsets stay exact
        assert len(out) >= 3 and all(len(p.text) <= 100 for p in out)
        for p in out:
            assert para[p.char_start : p.char_end] == p.text
        assert " ".join(p.text for p in out).split() == para.split()

    def test_fullwidth_QUESTION_is_NOT_a_terminator(self):
        # FINDING: the class is [。．!?！?] — it has FULLWIDTH bang (！,U+FF01)
        # but NOT fullwidth question (？,U+FF1F); only ASCII '?' is present.
        # So '問１？問２？' does NOT split. Pin this asymmetry as a regression.
        out = _split_sentences_with_offsets("問１？問２？", 0)
        assert len(out) == 1
        assert out[0].text == "問１？問２？"

    def test_fullwidth_bang_DOES_split_but_fullwidth_question_does_not(self):
        # fullwidth ！ splits; fullwidth ？ does not -> exactly one break here.
        out = _split_sentences_with_offsets("甲！乙？丙", 0)
        assert [s.text for s in out] == ["甲！", "乙？丙"]

    def test_halfwidth_question_and_bang_terminators(self):
        # ! and ? (ASCII) ARE in the class; the half-width forms split.
        out = _split_sentences_with_offsets("yes! no? ok", 0)
        assert [s.text for s in out] == ["yes!", "no?", "ok"]


class TestSentenceLookaheadConsumesNewline:
    """`_SENT_SPLIT` post-terminator `\\s*` consumes ANY whitespace incl. \\n."""

    def test_newline_after_terminator_is_consumed(self):
        out = _split_sentences_with_offsets("一。\n二。", 0)
        assert [s.text for s in out] == ["一。", "二。"]
        # the consumed \n means second sentence char_start skips it
        assert out[1].text == "二。"

    def test_multiple_whitespace_run_after_terminator_consumed(self):
        out = _split_sentences_with_offsets("a。 \t\n  b。", 0)
        assert [s.text for s in out] == ["a。", "b。"]


class TestTokenCountAstral:
    def test_token_count_emoji_is_codepoint_count(self):
        # Python str is codepoint-indexed; an emoji is ONE codepoint (len 1).
        c = Chunk(index=0, content="信頼🦊", char_start=0, char_end=3)
        assert c.token_count == 3  # 2 kanji + 1 emoji codepoint
        assert c.token_count != len(c.content.encode("utf-8"))


class TestOverlapContentNotSliceableInvariant:
    """For EVERY overlap chunk: span slices to primary_content, NEVER content.

    This is the TRUST invariant the docstring states: embed ``content``,
    cite/display ``primary_content``; ``char_start/end`` point at the current
    span only. The injected ``\\n\\n`` join means ``content`` is not verbatim
    in the source.
    """

    def test_span_slices_to_primary_not_content_every_overlap_chunk(self):
        a = "甲" * 90 + "。"
        b = "乙" * 90 + "。"
        c = "丙" * 90 + "。"
        text = a + "\n\n" + b + "\n\n" + c
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=15)
        assert len(chunks) == 3
        # chunk[0] is the first (no overlap) — content == primary
        assert chunks[0].content == chunks[0].primary_content
        # every later chunk: span -> primary, and content carries the join
        for ch in chunks[1:]:
            assert text[ch.char_start : ch.char_end] == ch.primary_content
            assert ch.content != ch.primary_content
            assert "\n\n" in ch.content
            assert ch.content.endswith(ch.primary_content)

    def test_four_piece_chain_each_predecessor_tail(self):
        parts = ["".join([ch] * 90) + "。" for ch in "壱弐参肆"]
        text = "\n\n".join(parts)
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=100, overlap=12)
        assert len(chunks) == 4
        assert chunks[0].content == parts[0]
        for i in range(1, 4):
            expected_tail = parts[i - 1][-12:]
            assert chunks[i].content == expected_tail + "\n\n" + parts[i]
            assert chunks[i].primary_content == parts[i]
            assert text[chunks[i].char_start : chunks[i].char_end] == parts[i]


class TestSplitParagraphsOffsetIntegrity:
    """Offsets must stay correct across dropped-blank paragraphs (pos walk)."""

    def test_dropped_middle_blank_paragraph_keeps_offsets(self):
        text = "first para\n\n   \n\nthird para"
        out = _split_paragraphs(text)
        assert [p.text for p in out] == ["first para", "third para"]
        # both must slice back to the ORIGINAL text
        for p in out:
            assert text[p.char_start : p.char_end] == p.text

    def test_leading_blank_then_content_offset(self):
        text = "\n\n\n\nbody"
        out = _split_paragraphs(text)
        assert [p.text for p in out] == ["body"]
        assert text[out[0].char_start : out[0].char_end] == "body"

    def test_many_paragraphs_all_slice_back(self):
        text = "\n\n".join(f"段落{i}番です。" for i in range(8))
        out = _split_paragraphs(text)
        assert len(out) == 8
        for p in out:
            assert text[p.char_start : p.char_end] == p.text


class TestHardSplitWindowBoundaries:
    def test_sentence_exactly_double_max_two_windows_no_remainder(self):
        piece = _Piece("ん" * 200, 0, 200)  # no terminator
        out = _hard_split_piece(piece, max_chars=100)
        assert [len(p.text) for p in out] == [100, 100]
        for p in out:
            assert ("ん" * 200)[p.char_start : p.char_end] == p.text

    def test_run_with_only_a_trailing_terminator_is_one_oversized_sentence(self):
        # FINDING/PIN: 'あ'*250 + '短い。' has NO interior terminator, so the
        # sentence splitter yields ONE 253-char sentence. Being > max it is
        # windowed by size -> [100, 100, 53]; the final window is the tail of
        # the run PLUS '短い。' (windows do not respect word/sentence units).
        text = "あ" * 250 + "短い。"
        piece = _Piece(text, 0, len(text))
        out = _hard_split_piece(piece, max_chars=100)
        assert [len(p.text) for p in out] == [100, 100, 53]
        assert out[-1].text.endswith("短い。")
        assert "".join(p.text for p in out) == text
        for p in out:
            assert text[p.char_start : p.char_end] == p.text

    def test_oversized_then_separate_sentence_short_tail_is_own_piece(self):
        # Put a terminator BEFORE the long run so the splitter yields TWO
        # sentences: a short one then an oversized one. The buffered short
        # sentence is flushed BEFORE the windows of the long sentence.
        text = "短い。" + "あ" * 250
        piece = _Piece(text, 0, len(text))
        out = _hard_split_piece(piece, max_chars=100)
        assert out[0].text == "短い。"
        assert [len(p.text) for p in out] == [3, 100, 100, 50]
        assert "".join(p.text for p in out) == text
        for p in out:
            assert text[p.char_start : p.char_end] == p.text


class TestBuildPiecesJoinBoundary:
    def test_join_exactly_at_max_stays_merged(self):
        # 4 + 2(join) + 4 == 10 == max -> NOT > max -> merged
        text = "aaaa\n\nbbbb"
        out = _build_pieces(text, max_chars=10)
        assert len(out) == 1
        assert out[0].text == "aaaa\n\nbbbb"

    def test_join_one_over_max_splits(self):
        # 4 + 2 + 5 == 11 > 10 -> split
        text = "aaaa\n\nbbbbb"
        out = _build_pieces(text, max_chars=10)
        assert [p.text for p in out] == ["aaaa", "bbbbb"]

    def test_three_paragraphs_packed_then_flushed(self):
        # 3 + 2 + 3 = 8 (merge), +2+3 = 13 > 10 -> third splits off
        text = "aaa\n\nbbb\n\nccc"
        out = _build_pieces(text, max_chars=10)
        assert [p.text for p in out] == ["aaa\n\nbbb", "ccc"]


class TestSpansToPagesEdges:
    def _pages(self, *bounds):
        return [
            TextSegment(kind="page", index=i, char_start=cs, char_end=ce)
            for i, (cs, ce) in enumerate(bounds)
        ]

    def test_zero_width_chunk_in_page_interior(self):
        # char_start == char_end == 50; seg [0,100): 100<=50 F, 0>=50 F -> in.
        pages = self._pages((0, 100))
        assert _spans_to_pages(50, 50, pages) == (1, 1)

    def test_zero_width_chunk_at_page_start_boundary_excluded(self):
        # chunk [100,100): page0 [0,100) -> 100<=100 T excluded;
        # page1 [100,200) -> 200<=100 F, 100>=100 T excluded -> none.
        pages = self._pages((0, 100), (100, 200))
        assert _spans_to_pages(100, 100, pages) == (None, None)

    def test_chunk_falls_entirely_in_unmapped_gap(self):
        # pages with a gap [100,200); chunk lives inside the gap -> no page.
        pages = self._pages((0, 100))
        pages.append(TextSegment(kind="page", index=2, char_start=200, char_end=300))
        assert _spans_to_pages(120, 180, pages) == (None, None)

    def test_duplicate_page_index_does_not_corrupt_min_max(self):
        pages = [
            TextSegment(kind="page", index=0, char_start=0, char_end=100),
            TextSegment(kind="page", index=0, char_start=100, char_end=200),
        ]
        # both map to page_no 1; chunk crossing both -> (1,1)
        assert _spans_to_pages(50, 150, pages) == (1, 1)

    def test_chunk_starting_before_first_page(self):
        # char_start negative-ish offset region (e.g. 0) into page1
        pages = self._pages((10, 100), (100, 200))
        assert _spans_to_pages(0, 50, pages) == (1, 1)

    def test_chunk_exactly_filling_a_page(self):
        pages = self._pages((0, 100), (100, 200))
        # chunk [0,100): page0 ok; page1 [100,200) 200<=0 F, 100>=100 T excl.
        assert _spans_to_pages(0, 100, pages) == (1, 1)


class TestChunkTextNeverPageSpans:
    """chunk_text injects a kind='text' segment, so page spans stay None even
    when the text is split into MANY chunks."""

    def test_multi_chunk_text_has_no_page_spans(self):
        chunks = chunk_text("あ" * 350, max_chars=100, overlap=0)
        assert len(chunks) >= 3
        for c in chunks:
            assert c.page_start is None
            assert c.page_end is None


class TestBilingualOverlapPageSpans:
    """EN+JA overlap chunk maps pages via the CURRENT span (bilingual)."""

    def test_en_then_ja_pages_follow_current_span(self):
        p1 = "English page body. " * 6  # one page of EN
        p2 = "二ページ目の本文。" * 8  # JA page two
        text = p1 + "\n\n" + p2
        segments = [
            TextSegment(kind="page", index=0, char_start=0, char_end=len(p1) + 2),
            TextSegment(kind="page", index=1, char_start=len(p1) + 2, char_end=len(text)),
        ]
        chunks = chunk_parsed(
            ParsedDocument(text=text, segments=segments), max_chars=120, overlap=30
        )
        # first chunk on page 1, last on page 2; all mapped
        assert chunks[0].page_start == 1
        assert chunks[-1].page_end == 2
        for c in chunks:
            assert c.page_start is not None and c.page_end is not None


class TestNonPageSegmentsIgnoredForPaging:
    def test_text_and_table_kinds_never_produce_page_spans(self):
        text = "alpha\n\nbeta"
        segments = [
            TextSegment(kind="text", index=0, char_start=0, char_end=5),
            TextSegment(kind="table", index=0, char_start=7, char_end=11),
        ]
        chunks = chunk_parsed(
            ParsedDocument(text=text, segments=segments), max_chars=1000, overlap=0
        )
        for c in chunks:
            assert c.page_start is None
            assert c.page_end is None


class TestSpanFidelityAcrossOverlapSourceSlice:
    """Span fidelity holds even when the overlap content is NOT in source."""

    def test_primary_content_always_in_source_overlap_on(self):
        para_a = "最初の段落。" * 20
        para_b = "次の段落。" * 20
        text = para_a + "\n\n" + para_b
        chunks = chunk_parsed(ParsedDocument(text=text), max_chars=80, overlap=20)
        assert len(chunks) >= 2
        for c in chunks:
            # primary_content always slices verbatim from source
            assert text[c.char_start : c.char_end] == c.primary_content
            # primary_content is a substring of the original text
            assert c.primary_content in text


class TestParserMetaAndExtrasIgnored:
    """ParsedDocument extras (tables/assets/parser_meta) must not affect
    chunking — the chunker only reads .text and .segments."""

    def test_extras_present_do_not_change_chunks(self):
        from shinrai_ingest.types import StructuredTable

        text = "本文の段落です。\n\n二つ目です。"
        bare = chunk_parsed(ParsedDocument(text=text), max_chars=1000, overlap=0)
        loaded = chunk_parsed(
            ParsedDocument(
                text=text,
                tables=[StructuredTable(table_index=0, markdown="| x |")],
                parser_meta={"chars_per_page": [42]},
                source_kind="pdf",
                ocr_used=True,
            ),
            max_chars=1000,
            overlap=0,
        )
        assert [(c.content, c.char_start, c.char_end) for c in bare] == [
            (c.content, c.char_start, c.char_end) for c in loaded
        ]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))


# ── lone numbers: a page number is dropped, a run of chart tick labels is kept ──────────────────────────────────────────────────
def test_a_run_of_chart_tick_labels_is_kept_but_a_lone_page_number_is_still_dropped() -> None:
    from shinrai_ingest.chunker import _build_pieces

    chart = "Bar Plot\n\n30\n\n\n25\n\n\n       20\nvynes  15\n\n       10\n\n\n       5\n\n\n       0\n        1    2    3    4    5\n               XValues"
    kept = "\n".join(p.text for p in _build_pieces(chart, 1000))
    for tick in ("30", "25", "10", "5"):
        assert any(line.strip() == tick for line in kept.splitlines()), f"tick {tick} was dropped"
    page = "A normal paragraph about results.\n\n7\n\nThe next page starts with a sentence."
    assert "\n7\n" not in "\n" + "\n".join(p.text for p in _build_pieces(page, 1000)) + "\n", "an isolated page number is still boilerplate"
