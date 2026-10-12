"""Document quality report (W2.4).

Surfaces OCR / table / empty-page honesty at ingest. Never mutates cited
``content`` or geometry (TRUST). Confidence is copied onto chunk meta only
when the parser actually produced scores.
"""
from __future__ import annotations

from shinrai_ingest.chunker import Chunk

# A page OCR read with a mean item confidence below this is one whose text should not be relied on. Measured 2026-10-12 through the
# real engine: printed pages OCR read score 0.957–0.971, a handwritten deck 0.755–0.806 (its text came back as "Heuard" for
# "Reward"), so the line sits between them; it used to be 0.6, which handwriting never reached.
LOW_OCR = 0.85
# The document is flagged when weak pages hold this share of the OCR items, even if the mean is fine (one handwritten page in
# four is a document a reader should be warned about).
LOW_OCR_WEAK_SHARE = 0.25
# A page is called weak only when at least this many OCR items back its score: a caption or a logo read at 0.83 is not evidence
# (three such pages were named next to the one genuinely weak page of a printed brochure). Unknown counts do not exempt a page.
LOW_OCR_MIN_ITEMS = 3
# A picture page (it carries an image) with less text than this, that OCR never read, is a page that was not read.
SPARSE_PAGE_CHARS = 150
# A page with fewer characters than this is blank, whatever else is on it.
BLANK_PAGE_CHARS = 5
_WARN_MAX = 16
_PAGE_CAP = 64
# Confidence is read for every page (a 78-page deck must not be judged on its first 64); only the LISTS in the card are capped.
_CONF_CAP = 5000
# Every weak page is listed (a 78-page handwritten deck lost 14 of them to the 64 cap above): the Core BE re-reads exactly these pages
# with the vision model. `low_confidence_page_count` still states the true number.
_LOW_LIST_CAP = 1000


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
    # One confidence per page (None where OCR read nothing), weighed by how many OCR items it rests on: a cover page read at
    # 0.85 from three items must not outvote a page read at 0.96 from forty.
    scored = [(i, c) for i, c in enumerate(_page_confidences(meta)) if c is not None]
    weights = _page_ocr_items(meta)
    total_weight = sum(_weight(weights, i) for i, _ in scored)
    mean = sum(_weight(weights, i) * c for i, c in scored) / total_weight if total_weight else None
    weak = [(i, c) for i, c in scored if c < LOW_OCR and _evidence(weights, i) >= LOW_OCR_MIN_ITEMS]
    low = [i + 1 for i, _ in weak]
    weak_weight = sum(_weight(weights, i) for i, _ in weak)
    chars = _chars_per_page(meta, page_segments, text, page_count)
    empty = _empty_pages(meta, chars)
    detected, structured = _table_counts(chunks, tables)

    out: dict = {
        "ocr_used": bool(ocr_used),
        "tables_detected": detected,
        "tables_with_structure": structured,
        "empty_pages": empty[:_PAGE_CAP],
        "low_confidence_pages": low[:_LOW_LIST_CAP],
        "warnings": [],
    }
    if mean is not None:
        out["mean_confidence"] = round(mean, 2)
    if low:
        out["low_confidence_page_count"] = len(low)  # the list above is capped; this is the true number
    if not ocr_used:
        out["reading_order_confidence"] = 1.0

    warns: list[str] = []
    if ocr_used:
        warns.append("ocr_used")
    if empty:
        warns.append("sparse_pages")
    if mean is not None and (mean < LOW_OCR or weak_weight / total_weight >= LOW_OCR_WEAK_SHARE):
        warns.append("low_ocr_confidence")
    # The OCR server could not be reached, so image-only pages were never read: not a verdict on the document — it should
    # be read again when OCR is back (the Core BE does that from the stored original).
    if meta.get("ocr_unavailable") is True:
        out["ocr_unavailable"] = True
        warns.append("ocr_unavailable")
    # Pages the first OCR pass dropped and a second, single-page read recovered (kept so the log and the card agree).
    rescued = [v for v in (meta.get("rescued_pages") or []) if isinstance(v, int) and not isinstance(v, bool) and v >= 1]
    if rescued:
        out["rescued_pages"] = rescued[:_PAGE_CAP]
    # Pages whose PICTURES (a certificate, a poster, a banner) were read on their own and added text the text layer lacked.
    image_text_pages = [v for v in (meta.get("image_text_pages") or []) if isinstance(v, int) and not isinstance(v, bool) and v >= 1]
    if image_text_pages:
        out["image_text_pages"] = image_text_pages[:_PAGE_CAP]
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
    pages = _page_confidences(meta)  # None entries: pages OCR read nothing on, whose chunks get no score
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


def _page_confidences(meta: dict) -> list[float | None]:
    """The parser's confidence per page, positions kept: index = page - 1, None where OCR read nothing on that page."""
    raw = meta.get("ocr_page_confidence")
    if raw is None:
        raw = meta.get("page_confidence")
    if not isinstance(raw, list):
        one = meta.get("ocr_confidence")
        if isinstance(one, (int, float)) and not isinstance(one, bool):
            return [max(0.0, min(1.0, float(one)))]
        return []
    out: list[float | None] = []
    for v in raw[:_CONF_CAP]:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(max(0.0, min(1.0, float(v))))
        else:
            out.append(None)
    return out


def _page_ocr_items(meta: dict) -> list[int | None]:
    """How many OCR items each page's confidence rests on (index = page - 1); empty when the parser did not say."""
    raw = meta.get("ocr_page_items")
    if not isinstance(raw, list):
        return []
    return [v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None for v in raw[:_CONF_CAP]]


def _evidence(weights: list[int | None], index: int) -> float:
    """How many OCR items stand behind a page's confidence; infinite when the parser did not say (never exempts a page)."""
    return weights[index] if index < len(weights) and weights[index] else float("inf")


def _weight(weights: list[int | None], index: int) -> int:
    """The evidence behind one page's confidence: its OCR item count, or 1 when the parser gave none."""
    return weights[index] if index < len(weights) and weights[index] else 1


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


def _page_set(raw: object) -> set[int]:
    if not isinstance(raw, list):
        return set()
    return {v for v in raw[:_PAGE_CAP * 8] if isinstance(v, int) and not isinstance(v, bool) and v >= 1}


def _empty_pages(meta: dict, chars: list[int]) -> list[int]:
    """1-based pages that were not read: practically blank, or a PICTURE page that OCR never read and that has little text.

    Measured 2026-10-11 on a real store: "under 150 characters" called ten ordinary short documents — a one-slide deck, a short
    contract, a small spreadsheet — empty. Being short is not being unread. What marks an unread page is a picture with nothing
    read off it: the brochure's chart pages carried only a 24-character title. `image_pages` (pages holding an image) and
    `ocr_pages` (pages OCR read) come from the parser; a format without them is judged on blank pages alone.
    """
    images = _page_set(meta.get("image_pages"))
    read = _page_set(meta.get("ocr_pages"))
    out: list[int] = []
    for i, n in enumerate(chars):
        page = i + 1
        if n < BLANK_PAGE_CHARS or (n < SPARSE_PAGE_CHARS and page in images and page not in read):
            out.append(page)
    return out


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
