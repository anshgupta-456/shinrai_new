"""Document quality report (W2.4).

Surfaces OCR / table / empty-page honesty at ingest. Never mutates cited
``content`` or geometry (TRUST). Confidence is copied onto chunk meta only
when the parser actually produced scores.
"""
from __future__ import annotations

from shinrai_ingest.chunker import Chunk

LOW_OCR = 0.6
SPARSE_PAGE_CHARS = 150
_WARN_MAX = 16
_PAGE_CAP = 64


def build_quality_report(
    *,
    ocr_used: bool = False,
    page_count: int | None = None,
    parser_meta: dict | None = None,
    chunks: list | None = None,
    tables: list | None = None,
    page_segments: list | None = None,
    text: str = "",
) -> dict:
    """Deterministic quality card. Always a dict (never None)."""
    meta = parser_meta if isinstance(parser_meta, dict) else {}
    confs = _page_confidences(meta)
    chars = _chars_per_page(meta, page_segments, text, page_count)
    empty = _empty_pages(meta, chars)
    low = [i + 1 for i, c in enumerate(confs) if c < LOW_OCR]
    detected, structured = _table_counts(chunks, tables)

    out: dict = {
        "ocr_used": bool(ocr_used),
        "tables_detected": detected,
        "tables_with_structure": structured,
        "empty_pages": empty[:_PAGE_CAP],
        "low_confidence_pages": low[:_PAGE_CAP],
        "warnings": [],
    }
    if confs:
        out["mean_confidence"] = round(sum(confs) / len(confs), 2)
    if not ocr_used:
        out["reading_order_confidence"] = 1.0

    warns: list[str] = []
    if ocr_used:
        warns.append("ocr_used")
    if empty:
        warns.append("sparse_pages")
    if out.get("mean_confidence") is not None and out["mean_confidence"] < LOW_OCR:
        warns.append("low_ocr_confidence")
    if detected > structured:
        warns.append("unparsed_tables")
    out["warnings"] = warns[:_WARN_MAX]
    return out


def stamp_ocr_confidence(
    chunks: list[Chunk],
    quality: dict | None = None,
    parser_meta: dict | None = None,
) -> list[Chunk]:
    """Copy parser OCR scores onto chunk meta. No-op without scores. Content untouched."""
    meta = parser_meta if isinstance(parser_meta, dict) else {}
    pages = _page_confidences(meta)
    mean = None
    if quality and isinstance(quality.get("mean_confidence"), (int, float)):
        mean = float(quality["mean_confidence"])
    if not pages and mean is None:
        return chunks
    for ch in chunks:
        page = ch.page_start if isinstance(ch.page_start, int) else 1
        conf = pages[page - 1] if 1 <= page <= len(pages) else mean
        if conf is None:
            continue
        ch.meta = {**(ch.meta or {}), "ocr_confidence": max(0.0, min(1.0, float(conf)))}
    return chunks


def _page_confidences(meta: dict) -> list[float]:
    raw = meta.get("ocr_page_confidence")
    if raw is None:
        raw = meta.get("page_confidence")
    if not isinstance(raw, list):
        one = meta.get("ocr_confidence")
        if isinstance(one, (int, float)) and not isinstance(one, bool):
            return [max(0.0, min(1.0, float(one)))]
        return []
    out: list[float] = []
    for v in raw[:_PAGE_CAP]:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(max(0.0, min(1.0, float(v))))
    return out


def _chars_per_page(
    meta: dict,
    page_segments: list | None,
    text: str,
    page_count: int | None,
) -> list[int]:
    raw = meta.get("chars_per_page")
    if isinstance(raw, list):
        out: list[int] = []
        for v in raw[:_PAGE_CAP]:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(max(0, int(v)))
        return out
    if not page_segments:
        return []
    pages = [s for s in page_segments if getattr(s, "kind", None) == "page"]
    if not pages:
        return []
    body = text or ""
    out = []
    for s in sorted(pages, key=lambda p: getattr(p, "index", 0)):
        lo = max(0, int(getattr(s, "char_start", 0) or 0))
        hi = max(lo, int(getattr(s, "char_end", lo) or lo))
        out.append(len(body[lo:hi].strip()))
        if len(out) >= _PAGE_CAP:
            break
    if page_count and len(out) < page_count:
        out.extend([0] * (min(page_count, _PAGE_CAP) - len(out)))
    return out


def _empty_pages(meta: dict, chars: list[int]) -> list[int]:
    raw = meta.get("low_density_pages")
    if isinstance(raw, list) and raw:
        pages: list[int] = []
        for v in raw[:_PAGE_CAP]:
            if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
                pages.append(v)
        return pages
    return [i + 1 for i, n in enumerate(chars) if n < SPARSE_PAGE_CHARS]


def _table_counts(chunks: list | None, tables: list | None) -> tuple[int, int]:
    from_payload = len(tables) if isinstance(tables, list) else 0
    detected: set[int] = set()
    structured: set[int] = set()
    next_anon = -1
    for meta in _chunk_metas(chunks):
        bt = meta.get("block_type")
        tid = meta.get("table_id")
        has_tid = isinstance(tid, int) and not isinstance(tid, bool) and tid >= 0
        if bt == "table_row" and has_tid:
            detected.add(tid)
            structured.add(tid)
        elif bt == "table":
            if has_tid:
                detected.add(tid)
            else:
                detected.add(next_anon)
                next_anon -= 1
    n_detected = max(from_payload, len(detected))
    return n_detected, len(structured)


def _chunk_metas(chunks: list | None) -> list[dict]:
    out: list[dict] = []
    for ch in chunks or []:
        meta = getattr(ch, "meta", None)
        if meta is None and isinstance(ch, dict):
            meta = ch.get("meta")
        if isinstance(meta, dict):
            out.append(meta)
    return out
