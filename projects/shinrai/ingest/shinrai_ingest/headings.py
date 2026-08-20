"""Heuristic heading sniff for formats with no style information.

PDF / OCR / plain-text / pptx emit ``parsed.sections == []``, which leaves
``section_path`` NULL and turns off section-aware chunking, identity-header
trails, and parent expansion on the formats we actually sell (audit B2b).

Deterministic, no LLM, no coordinates. Conservative: a false negative is
today's behavior; a false positive would fragment the section tree, so we
only accept short numbered / 第N章 / ALL-CAPS lines followed by a blank.
"""
from __future__ import annotations

import re

from shinrai_ingest.sections import HeadingMarker
from shinrai_ingest.types import TextSegment

_NUMBERED = re.compile(
    r"^(\d+(?:\.\d+)*)[.、．)）]?\s+(\S.{0,80})$"
)
_JP_CHAPTER = re.compile(
    r"^(第[0-9０-９一二三四五六七八九十]+[章節条項編])\s*(.{0,80})$"
)
_ALLCAPS = re.compile(r"^[A-Z][A-Z0-9][A-Z0-9 &/,'\-.]{1,60}$")
_SENTENCE_END = re.compile(r"[.。．!?？！；;]$")
_TABLEISH = re.compile(r"\t|\S {2,}\S")
_MAX_LEN = 80
_MIN_LEN = 2


def detect_headings(
    text: str,
    page_segments: list[TextSegment] | None = None,  # noqa: ARG001 — reserved for page-aware sniff
) -> list[HeadingMarker]:
    """Line-level heading sniff. ``page_segments`` is unused today (line offsets
    already sit in ``ParsedDocument.text`` space)."""
    markers: list[HeadingMarker] = []
    pos = 0
    lines = text.splitlines(keepends=True)
    for i, raw in enumerate(lines):
        line = raw.rstrip("\r\n")
        stripped = line.strip()
        lead = len(line) - len(line.lstrip()) if stripped else 0
        start = pos + lead
        pos += len(raw)
        if not stripped:
            continue
        if not _followed_by_blank(lines, i):
            continue
        marker = _classify(stripped, start)
        if marker is not None:
            markers.append(marker)
    return markers


def _followed_by_blank(lines: list[str], i: int) -> bool:
    if i + 1 >= len(lines):
        return True
    return lines[i + 1].strip() == ""


def _classify(stripped: str, start: int) -> HeadingMarker | None:
    if not (_MIN_LEN <= len(stripped) <= _MAX_LEN):
        return None
    if _SENTENCE_END.search(stripped):
        return None
    if _TABLEISH.search(stripped):
        return None
    jp = _JP_CHAPTER.match(stripped)
    if jp:
        return HeadingMarker(start, 1, stripped)
    num = _NUMBERED.match(stripped)
    if num:
        rest = num.group(2)
        if len(rest) > 40:
            return None
        if rest[:1].islower() and rest.isascii():
            return None
        level = 1 + num.group(1).count(".")
        return HeadingMarker(start, level, stripped)
    if _ALLCAPS.match(stripped) and " " in stripped:
        # Require a space so a single token like "Q2" or "USD" is not a heading.
        return HeadingMarker(start, 1, stripped)
    return None
