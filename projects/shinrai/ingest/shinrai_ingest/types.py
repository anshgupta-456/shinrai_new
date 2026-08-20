"""Types for the ingest sidecar.

Dataclass shapes ported from IDEABOX internal-rag
backend/app/domain/document_ingestion/types.py @ 8b90cc7 (production-proven
on a 102-doc/8,868-chunk JP corpus), trimmed to the sidecar's scope.

COORDINATE LAW (INGEST-PLAN, binding): every ``bbox`` on these types is
canonical — **PDF points (1/72"), TOP-LEFT origin, [x0, y0, x1, y1],
displayed-page (rotation/cropbox-applied) space** — exactly what
events/protocol.ts AnswerCitation.bbox carries. All conversion happens in
``coords.py`` and nowhere else. bbox is nullable and never gates a citation.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TextSegment:
    """A logical contiguous span of ``ParsedDocument.text``.

    ``kind == "page"`` segments (index = 0-based page number) are what give
    chunks their page spans in the chunker.
    """

    kind: str
    index: int
    char_start: int
    char_end: int


@dataclass
class StructuredTable:
    table_index: int
    page_number: int | None = None
    bbox: list[float] | None = None
    rows: list[list[str]] = field(default_factory=list)
    row_count: int = 0
    column_count: int = 0
    markdown: str = ""
    raw_text: str = ""

    header_rows: list[list[str]] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "table_index": self.table_index,
            "page_number": self.page_number,
            "bbox": self.bbox,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "cells": self.rows,
            "header_rows": self.header_rows,
            "col_labels": self.col_labels,
            "markdown": self.markdown,
            "raw_text": self.raw_text,
        }


@dataclass
class LayoutRegion:
    region_index: int
    element_type: str
    page_number: int | None = None
    bbox: list[float] | None = None
    content: str = ""

    def to_dict(self) -> dict:
        return {
            "region_index": self.region_index,
            "element_type": self.element_type,
            "page_number": self.page_number,
            "bbox": self.bbox,
            "content": self.content,
        }


@dataclass
class DocumentAsset:
    asset_index: int
    asset_type: str = "figure"
    page_number: int | None = None
    bbox: list[float] | None = None
    caption: str = ""
    mime_type: str = "image/png"
    image_bytes: bytes | None = None

    def to_dict(self) -> dict:
        # image_bytes never serializes into /ingest JSON (size); the caller
        # crops on demand via the stored bbox instead.
        return {
            "asset_index": self.asset_index,
            "asset_type": self.asset_type,
            "page_number": self.page_number,
            "bbox": self.bbox,
            "caption": self.caption,
            "mime_type": self.mime_type,
        }


@dataclass
class Section:
    """A node in the document's heading hierarchy — DETERMINISTIC, no LLM.

    ``section_path`` is the heading trail from the top-level ancestor down to
    THIS node (e.g. "第1章 概要 › 1.1 目的"), joined by " › ". It carries the
    document's structure to each chunk. A Section has **no bbox** on purpose:
    a section is prose scoping, never a rectangle — coordinates stay
    extractor-owned (TRUST law). ``char_start``/``char_end`` are the section's
    span in ``ParsedDocument.text``; ranges are NESTED (a parent's span covers
    its children's). ``level`` is 1 for a top heading, 2 for a subheading, …
    """

    section_id: str
    parent_id: str | None
    level: int
    heading: str
    section_path: str
    char_start: int
    char_end: int
    page_start: int | None = None
    page_end: int | None = None

    def to_dict(self) -> dict:
        return {
            "section_id": self.section_id,
            "parent_id": self.parent_id,
            "level": self.level,
            "heading": self.heading,
            "section_path": self.section_path,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "page_start": self.page_start,
            "page_end": self.page_end,
        }


@dataclass
class ParsedDocument:
    text: str
    segments: list[TextSegment] = field(default_factory=list)
    source_kind: str = "text"
    page_count: int | None = None
    ocr_used: bool = False
    tables: list[StructuredTable] = field(default_factory=list)
    layout_regions: list[LayoutRegion] = field(default_factory=list)
    assets: list[DocumentAsset] = field(default_factory=list)
    # The deterministic heading hierarchy (additive; empty when a format has no
    # headings — e.g. csv, or a docx with no heading styles). Chunks are tagged
    # with their section AFTER chunking, in server.py.
    sections: list[Section] = field(default_factory=list)
    # Per-page analytics (chars/page etc.) — additive, never load-bearing.
    parser_meta: dict = field(default_factory=dict)
