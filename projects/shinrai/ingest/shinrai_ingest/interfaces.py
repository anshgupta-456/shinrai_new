"""Engine seams (Protocols) — server code depends on these, never on a
concrete engine import (INGEST-PLAN D7). The NoOp defaults make every lane
regression-safe: absent engine == the lane contributes nothing, text ingest
still works (fail-soft for tables/OCR; the TEXT lane itself is fail-closed
at the server when it cannot parse).
"""
from __future__ import annotations

from typing import Protocol

from shinrai_ingest.types import ParsedDocument, StructuredTable


class TextParser(Protocol):
    """The primary text+bbox+page-segments lane (LiteParse)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument: ...


class LayoutParser(Protocol):
    """The tables lane (ODL). MUST be fail-soft: errors -> []."""

    def extract_tables(self, pdf_bytes: bytes) -> list[StructuredTable]: ...


class OcrProvider(Protocol):
    """OCR seam. In production OCR rides INSIDE LiteParse via
    ``ocr_server_url`` (OCR_API_SPEC.md); this Protocol exists for direct
    callers (the future Education scan path) and for tests."""

    def ocr_page(self, image_png: bytes, language: str = "ja") -> list[dict]: ...


class NoLayout:
    """Default tables lane: contributes nothing."""

    def extract_tables(self, pdf_bytes: bytes) -> list[StructuredTable]:
        return []


class NoOpOcr:
    """Default OCR: recognizes nothing (a scan that NEEDS OCR is rejected
    fail-closed at the server, not silently ingested empty)."""

    def ocr_page(self, image_png: bytes, language: str = "ja") -> list[dict]:
        return []
