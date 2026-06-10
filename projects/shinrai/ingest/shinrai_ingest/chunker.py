"""Paragraph-based chunker with size threshold, overlap, and span tracking.

LIFTED VERBATIM from IDEABOX internal-rag
backend/app/infrastructure/document_processing/chunker.py @ 8b90cc7
(2026-06-10) — DO NOT DIVERGE. Company-internal code, stdlib-only,
production-proven on a 102-doc/8,868-chunk JP corpus.
The ONLY changes: this header + the types import path.

Semantics that downstream code relies on (internal-rag migration 0010):
- overlap chunks: ``content`` carries the previous tail, but
  ``char_start``/``char_end``/``primary_content`` point at the CURRENT span
  only — embed ``content``, display/cite ``primary_content``.
- ``token_count`` is a CHAR count (known internal-rag misnomer, kept for
  byte-faithfulness).
- page spans come from ``kind == "page"`` segments; ``page_*`` are 1-based.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from shinrai_ingest.types import ParsedDocument, TextSegment

_SENT_SPLIT = re.compile(r"(?<=[。．!?！?])\s*")
_PARA_SPLIT = re.compile(r"\n\s*\n")


@dataclass
class Chunk:
    index: int
    content: str
    char_start: int
    char_end: int
    primary_content: str = ""
    page_start: int | None = None
    page_end: int | None = None

    @property
    def token_count(self) -> int:
        return len(self.content)


@dataclass
class _Piece:
    text: str
    char_start: int
    char_end: int


def chunk_parsed(parsed: ParsedDocument, max_chars: int = 1000, overlap: int = 200) -> list[Chunk]:
    pieces = _build_pieces(parsed.text, max_chars=max_chars)
    if not pieces:
        return []

    if overlap <= 0 or len(pieces) <= 1:
        out = [
            Chunk(
                index=i,
                content=p.text,
                char_start=p.char_start,
                char_end=p.char_end,
                primary_content=p.text,
            )
            for i, p in enumerate(pieces)
        ]
    else:
        first = pieces[0]
        out = [
            Chunk(
                index=0,
                content=first.text,
                char_start=first.char_start,
                char_end=first.char_end,
                primary_content=first.text,
            )
        ]
        for i, (prev, cur) in enumerate(zip(pieces, pieces[1:]), start=1):
            tail = prev.text[-overlap:]
            out.append(
                Chunk(
                    index=i,
                    content=f"{tail}\n\n{cur.text}",
                    char_start=cur.char_start,
                    char_end=cur.char_end,
                    primary_content=cur.text,
                )
            )

    if parsed.segments:
        page_segments = [s for s in parsed.segments if s.kind == "page"]
        if page_segments:
            for ch in out:
                ch.page_start, ch.page_end = _spans_to_pages(
                    ch.char_start, ch.char_end, page_segments
                )
    return out


def chunk_text(text: str, max_chars: int = 1000, overlap: int = 200) -> list[Chunk]:
    text = text.strip()
    if not text:
        return []
    parsed = ParsedDocument(
        text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
    )
    return chunk_parsed(parsed, max_chars=max_chars, overlap=overlap)


def _split_paragraphs(text: str) -> list[_Piece]:
    out: list[_Piece] = []
    pos = 0
    for m in _PARA_SPLIT.finditer(text):
        seg = text[pos : m.start()]
        piece = _strip_with_offsets(seg, pos)
        if piece:
            out.append(piece)
        pos = m.end()
    seg = text[pos:]
    piece = _strip_with_offsets(seg, pos)
    if piece:
        out.append(piece)
    return out


def _strip_with_offsets(seg: str, base: int) -> _Piece | None:
    if not seg.strip():
        return None
    lead = len(seg) - len(seg.lstrip())
    inner = seg.strip()
    return _Piece(text=inner, char_start=base + lead, char_end=base + lead + len(inner))


def _hard_split_piece(piece: _Piece, max_chars: int) -> list[_Piece]:
    sentences = _split_sentences_with_offsets(piece.text, piece.char_start)

    out: list[_Piece] = []
    buf: _Piece | None = None
    for s in sentences:
        if len(s.text) > max_chars:
            if buf:
                out.append(buf)
                buf = None
            for i in range(0, len(s.text), max_chars):
                window = s.text[i : i + max_chars]
                out.append(_Piece(window, s.char_start + i, s.char_start + i + len(window)))
            continue
        if buf is None:
            buf = _Piece(s.text, s.char_start, s.char_end)
        elif len(buf.text) + len(s.text) > max_chars:
            out.append(buf)
            buf = _Piece(s.text, s.char_start, s.char_end)
        else:
            buf = _Piece(buf.text + s.text, buf.char_start, s.char_end)
    if buf:
        out.append(buf)
    return out


def _split_sentences_with_offsets(text: str, base: int) -> list[_Piece]:
    out: list[_Piece] = []
    pos = 0
    for m in _SENT_SPLIT.finditer(text):
        end = m.start()
        if end > pos:
            chunk = text[pos:end]
            out.append(_Piece(chunk, base + pos, base + pos + len(chunk)))
        pos = m.end()
    if pos < len(text):
        chunk = text[pos:]
        if chunk:
            out.append(_Piece(chunk, base + pos, base + pos + len(chunk)))
    return [s for s in out if s.text]


_PARA_JOIN = "\n\n"


def _build_pieces(text: str, max_chars: int) -> list[_Piece]:
    paragraphs = _split_paragraphs(text)
    out: list[_Piece] = []
    buf: _Piece | None = None

    for p in paragraphs:
        if len(p.text) > max_chars:
            if buf:
                out.append(buf)
                buf = None
            out.extend(_hard_split_piece(p, max_chars))
            continue
        if buf is None:
            buf = _Piece(p.text, p.char_start, p.char_end)
        elif len(buf.text) + len(p.text) + len(_PARA_JOIN) > max_chars:
            out.append(buf)
            buf = _Piece(p.text, p.char_start, p.char_end)
        else:
            buf = _Piece(buf.text + _PARA_JOIN + p.text, buf.char_start, p.char_end)
    if buf:
        out.append(buf)
    return out


def _spans_to_pages(
    char_start: int, char_end: int, page_segments: Sequence[TextSegment]
) -> tuple[int | None, int | None]:
    page_start: int | None = None
    page_end: int | None = None
    for seg in page_segments:
        if seg.char_end <= char_start or seg.char_start >= char_end:
            continue
        page_no = seg.index + 1
        if page_start is None or page_no < page_start:
            page_start = page_no
        if page_end is None or page_no > page_end:
            page_end = page_no
    return page_start, page_end
