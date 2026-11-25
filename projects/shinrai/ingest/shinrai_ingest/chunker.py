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
from typing import Callable, Iterable, Sequence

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
    meta: dict | None = None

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
            out.append(
                Chunk(
                    index=i,
                    content=_overlap_content(prev.text, cur.text, overlap),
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
    parsed: ParsedDocument,
    max_chars: int = 1000,
    overlap: int = 200,
    extra_bounds: Iterable[int] | None = None,
) -> list[Chunk]:
    """Structure-aware chunking (Stage 3), layered ON TOP of ``chunk_parsed``.

    - **No structure** (``parsed.sections`` empty) → delegate to ``chunk_parsed``
      VERBATIM. The PDF / OCR / plain-text / CSV lanes are byte-for-byte
      unchanged, so the frozen contract and every existing chunker test hold.
    - **Structured** → cut the text at every heading start into contiguous
      slices and chunk each slice on its own, so a chunk NEVER crosses a heading
      and its overlap tail NEVER bleeds across one (overlap resets per slice).
      A table block is kept whole (``_keep_atomic``) — never split mid-row.
      KV lines (``合計: 1,234``) stay one piece each and do not take overlap.

    Char offsets stay absolute into ``parsed.text``; page spans use the same
    ``_spans_to_pages`` mapping; ``content`` / ``primary_content`` / overlap
    semantics match ``chunk_parsed`` exactly. Section TAGGING is deliberately
    NOT done here (it lives in ``sections.assign_sections``, called by the
    server) to keep chunker.py free of an import cycle with sections.py — and
    because no chunk crosses a heading, that by-start tag is now exact.
    """
    text = parsed.text
    if not (text or "").strip():
        return []
    n = len(text)
    sections = parsed.sections
    cuts = {int(x) for x in (extra_bounds or []) if isinstance(x, (int, float)) and 0 < int(x) < n}
    heading_cuts = {s.char_start for s in (sections or []) if 0 < s.char_start < n}
    if not heading_cuts and not cuts:
        # No heading tree and no page cuts (PDF / OCR / plain text / csv).
        # Still protect tables + KV via keep_whole.
        return chunk_parsed(
            parsed, max_chars=max_chars, overlap=overlap, keep_whole=_keep_atomic
        )
    bounds = sorted({0, n} | heading_cuts | cuts)

    out: list[Chunk] = []
    for a, b in zip(bounds, bounds[1:]):
        local = _build_pieces(text[a:b], max_chars, keep_whole=_keep_atomic)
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
        out.append(
            Chunk(
                index=base + j,
                content=_overlap_content(prev.text, cur.text, overlap),
                char_start=cur.char_start,
                char_end=cur.char_end,
                primary_content=cur.text,
            )
        )


def _overlap_content(prev: str, cur: str, overlap: int) -> str:
    """Overlap is retrieval glue. A KV line stays the indexed unit — do not
    prepend a prose tail onto ``合計: 1,234``."""
    if overlap <= 0 or _looks_like_kv(cur):
        return cur
    tail = prev[-overlap:]
    return f"{tail}\n\n{cur}"


_ALIGNED_COL = re.compile(r"\S {2,}\S")
# Reply-quote markers at the start of a line: "> ", ">>", "> >", each optionally followed by one space or tab.
_QUOTE_MARK = re.compile(r"^[ \t]*(?:>[ \t]?)+")
# Same shape as chunk_meta: key ≤40 chars, colon, space, value. Times like
# ``12:30`` do not match (no space after the colon).
_KV = re.compile(r"^[^:\n]{1,40}[:：]\s+\S")
_CAPTION = re.compile(
    r"^(?:図|表)\s*[\d０-９]+(?:\s+\S.*)?$|"
    r"^(?:Figure|Fig\.|Table|Caption)\s+\d+(?:[.:]\s*\S.*|\s+\S.*)?$",
    re.IGNORECASE,
)
_PAGE_NUM_BLOCK = re.compile(
    r"^(?:[-–—]\s*)?\d{1,3}(?:\s*[-–—])?$|"
    r"^(?:page|ページ)\s*\d{1,4}(?:\s*(?:/|of|／)\s*\d{1,4})?$|"
    r"^\d{1,4}\s*(?:/|of|／)\s*\d{1,4}$",
    re.IGNORECASE,
)


def _column_starts(line: str) -> list[int]:
    """Start offsets of cells split on 2+ spaces. Empty when the line is not columnar."""
    stripped = line.rstrip()
    parts = [p for p in re.split(r" {2,}", stripped.strip()) if p]
    if len(parts) < 2:
        return []
    starts: list[int] = []
    pos = 0
    for p in parts:
        idx = stripped.find(p, pos)
        if idx < 0:
            return []
        starts.append(idx)
        pos = idx + len(p)
    return starts


def _has_aligned_columns(lines: list[str], min_cols: int = 2, tolerance: int = 2) -> bool:
    """True when ≥2 lines share a second-column start (OCR/LiteParse 2-col tables)."""
    starts = [s for ln in lines if len(s := _column_starts(ln)) >= min_cols]
    if len(starts) < 2:
        return False
    col1 = [s[1] for s in starts]
    med = sorted(col1)[len(col1) // 2]
    aligned = sum(1 for x in col1 if abs(x - med) <= tolerance)
    return aligned >= max(2, (len(starts) + 1) // 2)


def _kv_line(line: str) -> bool:
    return bool(_KV.match(line.strip()))


def _looks_like_kv(block: str) -> bool:
    """True when the block is one KV line, or a majority of lines are KV.

    W3.2: ``合計: 1,234`` stays an atomic retrieval unit — never packed into
    surrounding prose, never hard-split through the value.
    """
    lines = [ln for ln in block.splitlines() if ln.strip()]
    if not lines or _looks_like_email_header(block):
        return False
    n = sum(1 for ln in lines if _kv_line(ln))
    if len(lines) == 1:
        return n == 1
    return n >= max(2, (len(lines) + 1) // 2)


# An e-mail header block (From: / Sent: / To: / Subject:) introduces the message under it. W3.2's
# one-chunk-per-KV-line rule was written for form and invoice lines (合計: 1,234); applied to a header
# it indexed "Sent: Wednesday, November 14, 2001 3:22 PM" as a 40-character chunk with no sender and no
# message, so neither could be found from the other (Corporate RAG eval 2026-11-06: 21 of 37 wrong
# answers; testdata/evals/corporate_rag_result.md). A header block is packed like prose instead.
# Deliberately narrow: it needs a SENDER line and a SENT/DATE/SUBJECT line — or, the way Lotus Notes writes a
# forward (the sender on a bare line above), a TO line and a SUBJECT line — and e-mail keys must be most of the
# block's KV lines. So "Date: / To: / 合計:" on an invoice and "From: / To:" on a shipping form keep the W3.2 behavior.
_EMAIL_KEYS = (
    r"from|sender|sent|date|to|cc|bcc|subject|reply-to|recipients|importance|attachments?"
    r"|差出人|送信者|送信日時|日付|日時|宛先|件名|添付ファイル"
)
_EMAIL_LINE = re.compile(rf"^\s*(?:{_EMAIL_KEYS})\s*[:：]\s+\S", re.IGNORECASE)
_EMAIL_SENDER = re.compile(r"^\s*(?:from|sender|差出人|送信者)\s*[:：]\s+\S", re.IGNORECASE)
_EMAIL_WHEN_OR_WHAT = re.compile(r"^\s*(?:sent|date|subject|送信日時|日付|日時|件名)\s*[:：]\s+\S", re.IGNORECASE)
_EMAIL_RECIPIENT = re.compile(r"^\s*(?:to|宛先)\s*[:：]\s+\S", re.IGNORECASE)
_EMAIL_SUBJECT = re.compile(r"^\s*(?:subject|件名)\s*[:：]\s+\S", re.IGNORECASE)
# A copy line with nobody on it ("cc:"): part of a header, never a KV line of its own.
_EMAIL_EMPTY_COPY = re.compile(r"^\s*(?:cc|bcc)\s*[:：]\s*$", re.IGNORECASE)


def _looks_like_email_header(block: str) -> bool:
    kv = [ln for ln in (block or "").splitlines() if ln.strip() and _kv_line(ln)]
    email = [ln for ln in kv if _EMAIL_LINE.match(ln)]
    sent_by = any(_EMAIL_SENDER.match(ln) for ln in email) and any(_EMAIL_WHEN_OR_WHAT.match(ln) for ln in email)
    sent_to = any(_EMAIL_RECIPIENT.match(ln) for ln in email) and any(_EMAIL_SUBJECT.match(ln) for ln in email)
    # Either pair is two lines at least.
    return (sent_by or sent_to) and len(email) * 2 > len(kv)


def _glue_email_headers(paragraphs: list[_Piece], text: str) -> list[_Piece]:
    """Header lines exported one per paragraph (.docx, some .eml renderings) become one block, so the
    header rule sees the whole header instead of one ``From:`` line at a time. The glued piece is the
    exact source slice, so its span still cites the source."""
    def header_only(p: _Piece) -> bool:
        lines = [ln for ln in p.text.splitlines() if ln.strip()]
        return bool(lines) and all(
            (_kv_line(ln) and _EMAIL_LINE.match(ln)) or _EMAIL_EMPTY_COPY.match(ln) for ln in lines
        )

    out: list[_Piece] = []
    i = 0
    while i < len(paragraphs):
        j = i
        while j < len(paragraphs) and header_only(paragraphs[j]):
            j += 1
        if j - i >= 2:
            a, b = paragraphs[i], paragraphs[j - 1]
            glued = _Piece(text[a.char_start : b.char_end], a.char_start, b.char_end)
            if _looks_like_email_header(glued.text):
                out.append(glued)
                i = j
                continue
        out.append(paragraphs[i])
        i += 1
    return out


def _keep_atomic(block: str) -> bool:
    return _looks_like_table(block) or _looks_like_kv(block) or _looks_like_caption(block)


def _looks_like_caption(block: str) -> bool:
    """Short figure/table caption. Must be the whole paragraph."""
    lines = [ln.strip() for ln in (block or "").splitlines() if ln.strip()]
    if len(lines) != 1 or len(lines[0]) > 120:
        return False
    return bool(_CAPTION.match(lines[0]))


def _looks_like_boilerplate(block: str) -> bool:
    """True when every non-empty line is a page-number / page-x-of-y marker.

    Running headers are NOT dropped here — too easy to eat a real title.
    """
    lines = [ln.strip() for ln in (block or "").splitlines() if ln.strip()]
    return bool(lines) and all(_PAGE_NUM_BLOCK.match(ln) for ln in lines)


def _line_pieces(piece: _Piece) -> list[_Piece]:
    """Non-empty lines as pieces; offsets stay absolute into the source."""
    out: list[_Piece] = []
    for m in re.finditer(r"[^\n]+", piece.text):
        raw = m.group(0)
        stripped = raw.strip()
        if not stripped:
            continue
        lead = len(raw) - len(raw.lstrip())
        start = piece.char_start + m.start() + lead
        out.append(_Piece(stripped, start, start + len(stripped)))
    return out or [piece]


def _expand_kv_paragraphs(paragraphs: list[_Piece]) -> list[_Piece]:
    """A majority-KV paragraph becomes one piece per line."""
    out: list[_Piece] = []
    for p in paragraphs:
        if _looks_like_kv(p.text):
            out.extend(_line_pieces(p))
        else:
            out.append(p)
    return out


def _glue_captions(paragraphs: list[_Piece]) -> list[_Piece]:
    """Keep a caption with its following (or preceding) table. W3.2 rule 4."""
    out: list[_Piece] = []
    i = 0
    while i < len(paragraphs):
        p = paragraphs[i]
        nxt = paragraphs[i + 1] if i + 1 < len(paragraphs) else None
        if (
            nxt is not None
            and _looks_like_caption(p.text)
            and _looks_like_table(nxt.text)
        ):
            out.append(_Piece(p.text + _PARA_JOIN + nxt.text, p.char_start, nxt.char_end))
            i += 2
            continue
        if (
            nxt is not None
            and _looks_like_table(p.text)
            and _looks_like_caption(nxt.text)
        ):
            out.append(_Piece(p.text + _PARA_JOIN + nxt.text, p.char_start, nxt.char_end))
            i += 2
            continue
        out.append(p)
        i += 1
    return out


def _looks_like_table(block: str) -> bool:
    """Deterministic table sniff for the never-split-a-table rule.

    Three row shapes, because our lanes emit three:
      * TAB-joined cells   — docx / xlsx native parsers
      * markdown pipe rows — the ODL tables lane
      * SPACE-ALIGNED columns — what PDF/OCR text extraction produces, and what
        plain-text reports use. Two-column finance tables (one gap of 2+ spaces)
        are included when column starts agree across lines; a digit on a
        majority of those aligned rows blocks ordinary prose.
    """
    # A reply quoted with ">" markers is judged on what is quoted: the marker is not a first column. Read as one, every
    # quoted paragraph opening ">    Dear Ken:" started its "second column" at the same offset, and a quoted e-mail
    # became one atomic "table" chunk plus a chunk per line (EnronQA, 2026-11-06). A table inside a quote stays a table.
    lines = [ln for ln in (_QUOTE_MARK.sub("", raw) for raw in block.splitlines()) if ln.strip()]
    if len(lines) < 2:
        return False
    threshold = max(2, (len(lines) + 1) // 2)
    # Outlook writes its header as "Sent:\tMonday, …": those tabs are not table cells (an e-mail header block is
    # packed like prose, see _looks_like_email_header), so a header line does not count as a tab-joined row.
    if sum(1 for ln in lines if "\t" in ln and not _EMAIL_LINE.match(ln)) >= threshold:
        return True
    if sum(1 for ln in lines if ln.count("|") >= 2) >= threshold:
        return True
    three_col = sum(
        1
        for ln in lines
        if len(_ALIGNED_COL.findall(ln)) >= 2 and any(c.isdigit() for c in ln)
    )
    if three_col >= threshold:
        return True
    if not _has_aligned_columns(lines):
        return False
    aligned = [ln for ln in lines if len(_column_starts(ln)) >= 2]
    digit_rows = sum(1 for ln in aligned if any(c.isdigit() for c in ln))
    # Header + one numeric row is the usual 2-line finance table. Require two
    # digit rows only once there are three or more aligned lines.
    need = 1 if len(aligned) <= 2 else min(2, (len(aligned) + 1) // 2)
    return digit_rows >= need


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

    def span(a: int, b: int) -> _Piece:
        """The piece covering [a, b) of the ORIGINAL text, so separators between packed sentences survive."""
        return _Piece(piece.text[a - piece.char_start : b - piece.char_start], a, b)

    out: list[_Piece] = []
    buf: _Piece | None = None
    for s in sentences:
        if len(s.text) > max_chars:
            if buf:
                out.append(buf)
                buf = None
            out.extend(_windows(s, max_chars))
            continue
        if buf is None:
            buf = _Piece(s.text, s.char_start, s.char_end)
        elif s.char_end - buf.char_start > max_chars:
            out.append(buf)
            buf = _Piece(s.text, s.char_start, s.char_end)
        else:
            buf = span(buf.char_start, s.char_end)
    if buf:
        out.append(buf)
    return out


def _windows(s: _Piece, max_chars: int) -> list[_Piece]:
    """Last resort for a sentence longer than `max_chars`: windows of at most that size. A window ends at the last whitespace in
    its second half when there is one, so a word is never cut in two; text with no whitespace (CJK) is cut at exactly `max_chars`."""
    out: list[_Piece] = []
    text, i = s.text, 0
    while i < len(text):
        end = min(i + max_chars, len(text))
        if end < len(text):
            ws = max(text.rfind(" ", i, end), text.rfind("\n", i, end), text.rfind("\t", i, end))
            if ws > i + max_chars // 2:
                end = ws + 1
        window = text[i:end]
        trimmed = window.rstrip()
        if trimmed:
            out.append(_Piece(trimmed, s.char_start + i, s.char_start + i + len(trimmed)))
        i = end
    return out


# An English sentence ends at ". " before a capital, quote, bracket or digit — unless the word before it is an abbreviation ("Dr.", "Ltd."),
# an initial ("K. Tanaka"), a dotted abbreviation ("e.g."), or a list number ("1. Overview"). Decimals ("3.5") have no space and never match.
_EN_BOUNDARY = re.compile(r"(?<=\.)\s+(?=[\"\u201c\u2018'(\[]?[A-Z0-9])")
_EN_ABBREV = frozenset(
    "mr mrs ms dr prof sr jr st no vs inc ltd co corp fig figs eq approx dept est vol ref sec al etc cf ca viz mt ft lt col gen sgt capt rev hon".split()
)


def _english_boundary_ok(text: str, at: int) -> bool:
    m = re.search(r"(\S+)$", text[:at])
    if not m:
        return False
    word = m.group(1).lstrip("([\"'\u201c\u2018").lower().rstrip(".")
    if word in _EN_ABBREV or re.fullmatch(r"[a-z]", word) or re.fullmatch(r"(?:[a-z]\.)+[a-z]", word) or re.fullmatch(r"[\d.]+", word):
        return False
    return True


def _split_sentences_with_offsets(text: str, base: int) -> list[_Piece]:
    cuts: list[tuple[int, int]] = []  # (end of sentence, start of next) — the gap between is the consumed whitespace
    for m in _SENT_SPLIT.finditer(text):
        cuts.append((m.start(), m.end()))
    for m in _EN_BOUNDARY.finditer(text):
        if _english_boundary_ok(text, m.start()):
            cuts.append((m.start(), m.end()))
    cuts.sort()
    out: list[_Piece] = []
    pos = 0
    last_end = -1
    for end, nxt in cuts:
        if end <= last_end:
            continue
        if end > pos:
            chunk = text[pos:end]
            out.append(_Piece(chunk, base + pos, base + pos + len(chunk)))
        pos = max(pos, nxt)
        last_end = end
    if pos < len(text):
        chunk = text[pos:]
        if chunk:
            out.append(_Piece(chunk, base + pos, base + pos + len(chunk)))
    return [x for x in out if x.text]


_PARA_JOIN = "\n\n"


def _build_pieces(
    text: str,
    max_chars: int,
    keep_whole: Callable[[str], bool] | None = None,
) -> list[_Piece]:
    # keep_whole: an oversize paragraph for which this returns True is emitted
    # WHOLE instead of hard-split (never-split-a-table). KV lines are always
    # atomic regardless of keep_whole (W3.2). Default None still hard-splits
    # oversize prose and tables exactly as before.
    paragraphs = _glue_captions(_expand_kv_paragraphs(_glue_email_headers(_split_paragraphs(text), text)))
    out: list[_Piece] = []
    buf: _Piece | None = None
    # A lone number is a page number only when it stands alone. Chart tick labels ("30", "25", ..., "5": one per paragraph) are lone numbers
    # too, but they come in runs, and dropping them lost the axis from the index (RL notes p4). A lone number next to another is kept.
    lone = [_looks_like_boilerplate(q.text) for q in paragraphs]

    for i, p in enumerate(paragraphs):
        if lone[i] and not ((i > 0 and lone[i - 1]) or (i + 1 < len(paragraphs) and lone[i + 1])):
            continue
        if _looks_like_kv(p.text):
            if buf:
                out.append(buf)
                buf = None
            out.append(p)
            continue
        if buf and _looks_like_email_header(p.text):
            # A header introduces the message UNDER it: it starts a chunk, like a heading. Packed greedily it closed
            # the previous message's chunk and its own message began the next one (Corporate RAG eval 2026-11-06).
            out.append(buf)
            buf = None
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
