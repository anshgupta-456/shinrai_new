"""Document IR adapter (W2.1 / W2.5).

Builds a typed block list from the existing parse — headings, tables, KV
lines, captions, page numbers — without a layout model and without an LLM.
Serialized as the additive ``document_ir`` key on ``/ingest``. Frozen
``chunks[].{index,content}`` and ``source_kind`` are untouched (TRUST).
"""
from __future__ import annotations

import re

from shinrai_ingest.chunker import (
    _looks_like_boilerplate,
    _looks_like_caption,
    _looks_like_kv,
    _looks_like_table,
)
from shinrai_ingest.types import ParsedDocument, StructuredTable, TextSegment

_BLOCK_TEXT_MAX = 2000
_BLOCK_CAP = 2000
_PARA = re.compile(r"\n\s*\n")
_ATX = re.compile(r"^#{1,6}\s+\S")


def classify_block(text: str) -> str:
    """Closed kind for one paragraph. Conservative: unknown → paragraph."""
    body = (text or "").strip()
    if not body:
        return "paragraph"
    if _looks_like_boilerplate(body):
        return "page_num"
    if _looks_like_caption(body):
        return "caption"
    if "\n" not in body and _ATX.match(body) and len(body) <= 120:
        return "heading"
    if _looks_like_table(body):
        return "table"
    if _looks_like_kv(body):
        return "kv"
    return "paragraph"


def build_document_ir(
    parsed: ParsedDocument,
    identity: dict | None = None,
    profile: str = "prose",
    tables: list[StructuredTable] | None = None,
) -> dict:
    """JSON-serializable IR. Always a dict. Never mutates ``parsed.text``."""
    ident = identity if isinstance(identity, dict) else {}
    grids = tables if tables is not None else list(parsed.tables or [])
    blocks = _blocks_from_text(parsed.text or "", parsed.segments or [], parsed.sections or [])
    return {
        "profile": profile or "prose",
        "lang": ident.get("lang") if ident.get("lang") in ("ja", "en") else None,
        "page_count": parsed.page_count,
        "identity": ident or None,
        "blocks": blocks,
        "tables": [_table_dict(t, i) for i, t in enumerate(grids[:64])],
    }


def _blocks_from_text(text: str, segments: list[TextSegment], sections: list) -> list[dict]:
    if not text.strip():
        return []
    out: list[dict] = []
    pos = 0
    order = 0
    for m in _PARA.finditer(text):
        order = _emit_span(out, text, pos, m.start(), segments, sections, order)
        pos = m.end()
        if len(out) >= _BLOCK_CAP:
            return out
    _emit_span(out, text, pos, len(text), segments, sections, order)
    return out[:_BLOCK_CAP]


def _emit_span(
    out: list[dict],
    text: str,
    start: int,
    end: int,
    segments: list[TextSegment],
    sections: list,
    order: int,
) -> int:
    raw = text[start:end]
    if not raw.strip():
        return order
    lead = len(raw) - len(raw.lstrip())
    body = raw.strip()
    char_start = start + lead
    char_end = char_start + len(body)
    kind = classify_block(body)
    heading = _heading_at(char_start, sections)
    if heading and kind in ("paragraph", "heading") and _same_heading(body, heading):
        kind = "heading"
    out.append(
        {
            "block_id": f"b{len(out)}",
            "kind": kind,
            "text": body[:_BLOCK_TEXT_MAX],
            "page_number": _page_for(char_start, segments),
            "reading_order": order,
            "parent_id": None,
            "char_start": char_start,
            "char_end": char_end,
            "bbox": None,
            "confidence": None,
            "lane": "adapter",
        }
    )
    return order + 1


def _heading_at(char_start: int, sections: list) -> str | None:
    for s in sections:
        if getattr(s, "char_start", None) == char_start:
            h = getattr(s, "heading", None)
            return h if isinstance(h, str) else None
    return None


def _same_heading(body: str, heading: str) -> bool:
    a = (body or "").strip()
    b = (heading or "").strip()
    if not b:
        return False
    if a == b:
        return True
    if a.lstrip("#").strip() == b:
        return True
    return False


def _page_for(offset: int, segments: list[TextSegment]) -> int | None:
    pages = [s for s in segments if s.kind == "page"]
    for s in pages:
        if s.char_start <= offset < s.char_end:
            return s.index + 1
        if s.char_start <= offset <= s.char_end and s.char_start == offset:
            return s.index + 1
    return None


def _table_dict(table: StructuredTable, index: int) -> dict:
    rows = [list(r) for r in (table.rows or [])]
    headers = list(getattr(table, "header_rows", None) or [])
    labels = list(getattr(table, "col_labels", None) or [])
    if not headers and rows:
        headers = [rows[0]]
    if not labels and headers:
        labels = [str(c) for c in headers[0]]
    return {
        "table_id": f"t{getattr(table, 'table_index', index)}",
        "page_number": table.page_number,
        "bbox": table.bbox,
        "header_rows": headers,
        "rows": rows,
        "col_labels": labels,
        "cells": rows,
        "caption": "",
    }
