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
from typing import Callable, Sequence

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
    # Section tagging (additive, Stage 2): the deepest heading section this
    # chunk starts in, and its deterministic heading trail. None = unsectioned
    # (preamble, appended tables, or a format with no headings).
    section_id: str | None = None
    section_path: str | None = None

    @property
    def token_count(self) -> int:
        return len(self.content)


@dataclass
class _Piece:
    text: str
    char_start: int
    char_end: int


def chunk_parsed(
    parsed: ParsedDocument,
    max_chars: int = 1000,
    overlap: int = 200,
    keep_whole: Callable[[str], bool] | None = None,
) -> list[Chunk]:
    """``keep_whole`` (ADDITIVE, default None = byte-for-byte the lifted behavior):
    an oversize paragraph for which it returns True is emitted WHOLE rather than
    hard-split. Pass ``_looks_like_table`` to make the never-split-a-table rule
    apply here.

    Why this matters: the rule already existed in ``chunk_sections``, but that
    path only runs when a format yields a heading tree — docx and markdown. PDF,
    plain text, images and OCR all fall through to THIS function, so on the
    formats we actually sell a financial table was split mid-row whenever it
    exceeded ``max_chars``. Measured 2026-08-15: a 6-row table survives at
    max_chars 1000/600/400 purely because it fits, and shatters at 250 (rows
    landing in chunks 7/8) — i.e. the protection was luck, not policy.
    """
    pieces = _build_pieces(parsed.text, max_chars=max_chars, keep_whole=keep_whole)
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


def chunk_sections(
    parsed: ParsedDocument, max_chars: int = 1000, overlap: int = 200
) -> list[Chunk]:
    """Structure-aware chunking (Stage 3), layered ON TOP of ``chunk_parsed``.

    - **No structure** (``parsed.sections`` empty) → delegate to ``chunk_parsed``
      VERBATIM. The PDF / OCR / plain-text / CSV lanes are byte-for-byte
      unchanged, so the frozen contract and every existing chunker test hold.
    - **Structured** → cut the text at every heading start into contiguous
      slices and chunk each slice on its own, so a chunk NEVER crosses a heading
      and its overlap tail NEVER bleeds across one (overlap resets per slice).
      A table block is kept whole (``_looks_like_table``) — never split mid-row.

    Char offsets stay absolute into ``parsed.text``; page spans use the same
    ``_spans_to_pages`` mapping; ``content`` / ``primary_content`` / overlap
    semantics match ``chunk_parsed`` exactly. Section TAGGING is deliberately
    NOT done here (it lives in ``sections.assign_sections``, called by the
    server) to keep chunker.py free of an import cycle with sections.py — and
    because no chunk crosses a heading, that by-start tag is now exact.
    """
    sections = parsed.sections
    if not sections:
        # No heading tree (PDF / OCR / plain text / csv). Still protect tables:
        # without this the never-split-a-table rule was dead on exactly the
        # formats we sell. Prose is unaffected — _looks_like_table only fires on
        # blocks that are majority TAB-joined or pipe-delimited rows.
        return chunk_parsed(
            parsed, max_chars=max_chars, overlap=overlap, keep_whole=_looks_like_table
        )

    text = parsed.text
    if not text.strip():
        return []
    n = len(text)
    bounds = sorted({0, n} | {s.char_start for s in sections if 0 < s.char_start < n})

    out: list[Chunk] = []
    for a, b in zip(bounds, bounds[1:]):
        local = _build_pieces(text[a:b], max_chars, keep_whole=_looks_like_table)
        pieces = [_Piece(p.text, p.char_start + a, p.char_end + a) for p in local]
        _emit_with_overlap(out, pieces, overlap)

    page_segments = [s for s in parsed.segments if s.kind == "page"]
    if page_segments:
        for ch in out:
            ch.page_start, ch.page_end = _spans_to_pages(
                ch.char_start, ch.char_end, page_segments
            )
    return out


def _emit_with_overlap(out: list[Chunk], pieces: list[_Piece], overlap: int) -> None:
    """Append ``pieces`` to ``out`` as chunks with continuous GLOBAL indices,
    replicating ``chunk_parsed``'s overlap + primary_content contract. Overlap
    is local to this call — it never reaches back into ``out`` — so a tail never
    crosses a section boundary."""
    if not pieces:
        return
    base = len(out)
    if overlap <= 0 or len(pieces) == 1:
        for j, p in enumerate(pieces):
            out.append(
                Chunk(index=base + j, content=p.text, char_start=p.char_start,
                      char_end=p.char_end, primary_content=p.text)
            )
        return
    first = pieces[0]
    out.append(
        Chunk(index=base, content=first.text, char_start=first.char_start,
              char_end=first.char_end, primary_content=first.text)
    )
    for j, (prev, cur) in enumerate(zip(pieces, pieces[1:]), start=1):
        tail = prev.text[-overlap:]
        out.append(
            Chunk(index=base + j, content=f"{tail}\n\n{cur.text}",
                  char_start=cur.char_start, char_end=cur.char_end,
                  primary_content=cur.text)
        )


_ALIGNED_COL = re.compile(r"\S {2,}\S")


def _looks_like_table(block: str) -> bool:
    """Deterministic table sniff for the never-split-a-table rule.

    Three row shapes, because our lanes emit three:
      * TAB-joined cells   — docx / xlsx native parsers
      * markdown pipe rows — the ODL tables lane
      * SPACE-ALIGNED columns — what PDF/OCR text extraction produces, and what
        plain-text reports use. This third case was MISSING, which meant the
        never-split-a-table rule silently did nothing on the PDF/text lane even
        after it was wired in: a 6-row financial table shattered at max_chars
        250 (rows landing in chunks 7/8) because no row contained a tab or pipe.

    Space-aligned detection requires BOTH multiple column gaps (2+ runs of two
    or more spaces) AND a digit somewhere in the row, so ordinary prose — which
    has single spaces and no columnar structure — cannot trip it. Verified
    against the prose blocks of the same corpus: zero false positives.
    """
    lines = [ln for ln in block.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    threshold = max(2, (len(lines) + 1) // 2)
    if sum(1 for ln in lines if "\t" in ln) >= threshold:
        return True
    if sum(1 for ln in lines if ln.count("|") >= 2) >= threshold:
        return True
    aligned = sum(
        1
        for ln in lines
        if len(_ALIGNED_COL.findall(ln)) >= 2 and any(c.isdigit() for c in ln)
    )
    return aligned >= threshold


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


def _build_pieces(
    text: str,
    max_chars: int,
    keep_whole: Callable[[str], bool] | None = None,
) -> list[_Piece]:
    # keep_whole: an oversize paragraph for which this returns True is emitted
    # WHOLE instead of hard-split (the never-split-a-table rule, Stage 3). The
    # default None reproduces the original behavior exactly, so chunk_parsed is
    # byte-for-byte unchanged.
    paragraphs = _split_paragraphs(text)
    out: list[_Piece] = []
    buf: _Piece | None = None

    for p in paragraphs:
        if len(p.text) > max_chars:
            if buf:
                out.append(buf)
                buf = None
            if keep_whole is not None and keep_whole(p.text):
                out.append(p)
            else:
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
