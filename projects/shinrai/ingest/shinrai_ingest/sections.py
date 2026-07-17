"""Deterministic section tree — heading hierarchy → per-chunk scoping.

NO LLM, NO coordinates. Parsers extract ordered heading MARKERS
((char_pos, level, heading_text) in ``ParsedDocument.text`` space);
``build_sections`` turns them into a nested ``Section`` tree with a
deterministic ``section_path`` trail; ``assign_sections`` tags each chunk with
the deepest section it STARTS in.

The assignment rule is "the last heading at-or-before the chunk's char_start
whose span still contains it" — which, because a new heading (of any level)
opens the new current-deepest section, is exactly the innermost active
section. A chunk before the first heading (preamble) or in the appended-tables
tail maps to no section (``section_id=None``) — honest and additive. Stage 3
(structure-aware chunking) makes a chunk never cross a heading, so this tag
becomes exact.
"""
from __future__ import annotations

from dataclasses import dataclass

from shinrai_ingest.chunker import Chunk, _spans_to_pages
from shinrai_ingest.types import Section, TextSegment

PATH_SEP = " › "


@dataclass
class HeadingMarker:
    """One heading occurrence in ``ParsedDocument.text`` (parser-supplied)."""

    char_pos: int
    level: int
    text: str


def build_sections(
    markers: list[HeadingMarker],
    total_len: int,
    page_segments: list[TextSegment] | None = None,
) -> list[Section]:
    """Ordered heading markers → nested ``Section`` tree.

    ``char_end`` of a section = the char_start of the next heading at the same
    or a shallower level (else ``total_len``) — so a parent's span nests its
    children's. ``page_segments`` (``kind=="page"``) are optional; when present
    each section gets its page span via the same mapping chunks use.
    """
    ordered = sorted(markers, key=lambda m: m.char_pos)
    sections: list[Section] = []
    stack: list[Section] = []  # currently-open ancestors
    for i, m in enumerate(ordered):
        heading = m.text.strip()
        while stack and stack[-1].level >= m.level:
            stack.pop()
        parent = stack[-1] if stack else None
        path = f"{parent.section_path}{PATH_SEP}{heading}" if parent else heading
        sec = Section(
            section_id=f"s{i}",
            parent_id=parent.section_id if parent else None,
            level=m.level,
            heading=heading,
            section_path=path,
            char_start=m.char_pos,
            char_end=total_len,  # provisional; tightened below
        )
        sections.append(sec)
        stack.append(sec)

    for i, sec in enumerate(sections):
        end = total_len
        for nxt in sections[i + 1 :]:
            if nxt.level <= sec.level:
                end = nxt.char_start
                break
        sec.char_end = end
        if page_segments:
            sec.page_start, sec.page_end = _spans_to_pages(
                sec.char_start, sec.char_end, page_segments
            )
    return sections


def section_for_span(
    sections: list[Section], char_start: int, char_end: int
) -> Section | None:
    """The deepest section whose span contains ``char_start`` (the innermost
    active heading where the chunk BEGINS). None if before the first heading or
    beyond the last section (appended-tables tail)."""
    best: Section | None = None
    for s in sections:
        if s.char_start <= char_start < s.char_end:
            if best is None or s.char_start > best.char_start:
                best = s
    return best


def assign_sections(chunks: list[Chunk], sections: list[Section]) -> None:
    """Tag each chunk in place with its section id + deterministic path.
    No-op when there are no sections (unstructured document)."""
    if not sections:
        return
    for ch in chunks:
        sec = section_for_span(sections, ch.char_start, ch.char_end)
        if sec is not None:
            ch.section_id = sec.section_id
            ch.section_path = sec.section_path
