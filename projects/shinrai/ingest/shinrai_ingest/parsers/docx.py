"""DOCX → ParsedDocument via python-docx (native; no LibreOffice funnel).

The TEXT lane for ``.docx``. Walks the document body in reading order
(paragraphs + tables) via ``iter_inner_content`` — the same primitive
``office_preview`` already uses — so Japanese text and structure survive
instead of being flattened through LO→PDF→OCR.

Fail-closed: an unreadable ``.docx`` raises ``GuardRejection(422)`` — we never
silently fall back to another engine, which would mask a corrupt upload.
bbox is null (office docs have no rendered page; INGEST-PLAN TRUST law).
"""
from __future__ import annotations

import io

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.sections import HeadingMarker, build_sections
from shinrai_ingest.types import ParsedDocument, StructuredTable, TextSegment

# The chunker splits paragraphs on a blank line (``\n\s*\n``); joining logical
# blocks with a blank line keeps each block a chunkable paragraph.
BLOCK_JOIN = "\n\n"


def _cell_text(text: str | None) -> str:
    """One table cell → single clean line (internal breaks collapse to spaces
    so the tab-separated row structure survives)."""
    return scrub_nul((text or "").strip()).replace("\n", " ").replace("\t", " ")


def _heading_level(paragraph: Paragraph) -> int | None:
    """A docx heading paragraph's level from its style name (deterministic):
    ``Heading 1``..``Heading 9`` → 1..9; ``Title`` → 1. Non-heading → None."""
    style = getattr(getattr(paragraph, "style", None), "name", "") or ""
    if style.startswith("Heading "):
        try:
            return int(style.split()[-1])
        except ValueError:
            return None
    if style == "Title":
        return 1
    return None


class DocxParser:
    """interfaces.TextParser for ``.docx`` (python-docx, MIT)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        try:
            doc = Document(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001 — any read error is a bad upload
            raise GuardRejection(
                422,
                "could not read the .docx file",
                "docx ファイルを読み込めませんでした",
            ) from exc

        blocks: list[str] = []
        markers: list[HeadingMarker] = []
        tables: list[StructuredTable] = []
        pos = 0  # running char offset into the BLOCK_JOIN-joined text
        for elem in doc.iter_inner_content():
            if isinstance(elem, Paragraph):
                t = scrub_nul((elem.text or "").strip())
                if not t:
                    continue
                if blocks:  # BLOCK_JOIN precedes every block after the first
                    pos += len(BLOCK_JOIN)
                block_start = pos
                blocks.append(t)
                pos += len(t)
                level = _heading_level(elem)
                if level is not None:
                    markers.append(HeadingMarker(block_start, level, t))
            elif isinstance(elem, Table):
                grid: list[list[str]] = []
                rows: list[str] = []
                for row in elem.rows:
                    cells = [_cell_text(c.text) for c in row.cells]
                    grid.append(cells)
                    if any(cells):
                        rows.append("\t".join(cells))
                if rows:
                    if blocks:
                        pos += len(BLOCK_JOIN)
                    block = "\n".join(rows)
                    blocks.append(block)
                    pos += len(block)
                    tables.append(
                        StructuredTable(
                            table_index=len(tables),
                            page_number=1,
                            rows=grid,
                            row_count=len(grid),
                            column_count=max((len(r) for r in grid), default=0),
                            header_rows=[list(grid[0])] if grid else [],
                            col_labels=[str(c) for c in (grid[0] if grid else [])],
                            markdown="",
                            raw_text="",
                        )
                    )

        text = BLOCK_JOIN.join(blocks)
        # A docx has no reliable page boundaries (Word paginates at render
        # time) — treat the whole document as one logical page so chunks
        # resolve to page 1 rather than a null span.
        segments = (
            [TextSegment(kind="page", index=0, char_start=0, char_end=len(text))]
            if text
            else []
        )
        sections = build_sections(markers, len(text), page_segments=segments)
        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="office",
            page_count=1 if text else None,
            ocr_used=False,
            sections=sections,
            tables=tables,
            parser_meta={"parser": "python-docx", "blocks": len(blocks), "headings": len(markers)},
        )
