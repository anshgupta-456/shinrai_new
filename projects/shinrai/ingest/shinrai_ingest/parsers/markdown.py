"""Markdown → ParsedDocument (native seam).

Stage 1: byte-identical to the plain-text lane — the RAW markdown is preserved
verbatim (heading markers ``#`` kept) so citations quote the source exactly and
``chunks[0].content`` still starts with the first heading. Existing behavior is
unchanged; this exists so Stage 2 can attach a deterministic section tree as
ADDITIVE metadata (heading hierarchy) WITHOUT touching text/segments.
"""
from __future__ import annotations

import re

from shinrai_ingest.guards import scrub_nul
from shinrai_ingest.sections import HeadingMarker, build_sections
from shinrai_ingest.types import ParsedDocument, TextSegment

# ATX headings only ("# ", "## ", … up to 6, space required per CommonMark);
# an optional closing run of #'s is stripped. Setext (===/---) is out of scope
# for Stage 1/2. Positions are in the FINAL (stripped) text.
_ATX = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)


def _md_headings(text: str) -> list[HeadingMarker]:
    return [
        HeadingMarker(m.start(), len(m.group(1)), m.group(2).strip())
        for m in _ATX.finditer(text)
    ]


class MarkdownParser:
    """interfaces.TextParser for ``.md`` / ``.markdown``."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        # errors="replace" mirrors the plain-text lane: a non-UTF-8 note never
        # 500s; it degrades to replacement chars, same as today.
        text = scrub_nul(data.decode("utf-8", errors="replace")).strip()
        # text/segments are UNCHANGED from the plain-text lane; the section tree
        # is ADDITIVE metadata built from the ATX heading hierarchy.
        sections = build_sections(_md_headings(text), len(text))
        return ParsedDocument(
            text=text,
            segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
            source_kind="text",
            page_count=None,
            ocr_used=False,
            sections=sections,
            parser_meta={"parser": "markdown", "headings": len(sections)},
        )
