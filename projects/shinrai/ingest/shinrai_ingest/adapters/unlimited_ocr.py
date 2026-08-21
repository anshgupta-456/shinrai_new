"""Unlimited-OCR markdown helpers — PURE text processing, no egress.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The HTTP call to the on-prem Unlimited-OCR MCP lives in the BE (the sidecar is
no-egress by doctrine D1). This module only splits the VLM's structured
markdown (with <PAGE> markers) into page segments the chunker understands —
pure stdlib, no network imports, compliant with the banned-deps guard.
"""
from __future__ import annotations

import re

# Unlimited-OCR markdown uses <PAGE> markers between pages.
_PAGE_SPLIT = "<PAGE>"

# Handwritten ``?`` in ``(b > c) ? b : c`` is often read as ``2.``.
_TERNARY_OCR = re.compile(
    r"(\([^()]{0,48}[<>]=?[^()]{0,48}\))\s*2\.\s*([A-Za-z_]\w*)\s*:\s*([A-Za-z_]\w*)"
)


def repair_ocr_glyphs(text: str) -> str:
    """Deterministic OCR substitutions. Geometry is unchanged (no bboxes here)."""
    if not text:
        return text
    return _TERNARY_OCR.sub(r"\1 ? \2 : \3", text)


def markdown_to_page_segments(md: str) -> tuple[str, list]:
    """Split Unlimited-OCR markdown into page segments.

    Strips <PAGE> markers and returns (text_without_markers, [TextSegment(kind=
    "page", index=page-1, char_start, char_end)]). Page numbering is 1-based via
    segment.index (0-based), matching the chunker's _spans_to_pages contract.

    If no <PAGE> markers are present, the whole document is treated as page 1
    (the BE still anchors citations to deterministic regions on page_number=1).
    """
    from shinrai_ingest.types import TextSegment

    blocks = md.split(_PAGE_SPLIT)
    # The split's first element is whatever precedes the first <PAGE> marker
    # (often empty / a header). Drop a leading empty block.
    if blocks and not blocks[0].strip():
        blocks = blocks[1:]

    if not blocks:
        return repair_ocr_glyphs(md), []

    text_parts: list[str] = []
    segments: list[TextSegment] = []
    pos = 0
    for i, block in enumerate(blocks):
        body = repair_ocr_glyphs(block.strip("\n"))
        if not body:
            continue
        # join pages with a blank line so the chunker's paragraph splitter works
        if text_parts:
            text_parts.append("\n\n")
            pos += 2
        start = pos
        text_parts.append(body)
        pos += len(body)
        segments.append(TextSegment(kind="page", index=i, char_start=start, char_end=pos))

    text = "".join(text_parts)
    if not segments:
        # No usable blocks → single page covering the whole text.
        text = repair_ocr_glyphs(md.replace(_PAGE_SPLIT, "").strip())
        if text:
            segments = [TextSegment(kind="page", index=0, char_start=0, char_end=len(text))]
    return text, segments
