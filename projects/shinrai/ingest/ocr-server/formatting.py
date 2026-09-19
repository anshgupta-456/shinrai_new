"""Pure OCR_API_SPEC formatting — NO engine imports (Mac-testable).

Maps PaddleOCR 2.x ``ocr.ocr()`` page output to the LiteParse OCR_API_SPEC
response items: {text, bbox:[x1,y1,x2,y2] pixels top-left, confidence,
polygon: [[x,y]×4] TL→TR→BR→BL}. The polygon forwards Paddle's raw quad so
LiteParse can recover vertical/sideways JA text (D6).
"""
from __future__ import annotations

from typing import Any


def _to_list(v: Any) -> Any:
    return v.tolist() if hasattr(v, "tolist") else v


def format_paddle2_page(page_result: Any) -> list[dict]:
    """PaddleOCR 2.x page result: ``[[poly(4x2), (text, score)], ...]``
    (or None when nothing detected) → OCR_API_SPEC items."""
    out: list[dict] = []
    if not page_result:
        return out
    for det in page_result:
        try:
            poly_raw, rec = det[0], det[1]
            text = str(rec[0])
            confidence = float(rec[1])
        except (TypeError, IndexError, ValueError):
            continue
        if not text:
            continue
        poly = _to_list(poly_raw)
        if not (isinstance(poly, (list, tuple)) and len(poly) == 4 and all(len(p) == 2 for p in poly)):
            continue
        polygon = [[float(p[0]), float(p[1])] for p in poly]
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        if not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
            continue
        confidence = min(max(confidence, 0.0), 1.0)
        out.append({"text": text, "bbox": bbox, "confidence": confidence, "polygon": polygon})
    return out


def normalize_language(language: str) -> str:
    """ISO 639-1 (the spec) → Paddle lang codes. Our deployment is JA-first;
    ``auto`` is passed through for the route's two-engine selection; unknown
    codes fall through verbatim (Paddle errors → 400 at the route)."""
    aliases = {
        "ja": "japan",
        "jpn": "japan",
        "en": "en",
        "eng": "en",
        "zh": "ch",
        "ko": "korean",
    }
    return aliases.get(language.lower(), language.lower())


# ── auto language selection ──────────────────────────────────────────────
# PaddleOCR-japan does not read Latin text: it transliterates glyphs into
# kana/kanji lookalikes ("macro avg" → "MaCrO コVB", "0.608" → "ō.608") and
# still reports HIGH confidence, so confidence alone cannot pick the engine.
# The reliable signal is the SCRIPT of what came back — a page the JA model
# returned with essentially no kana/kanji was never Japanese.
_CJK_RANGES = (
    (0x3040, 0x30FF),  # hiragana + katakana
    (0x3400, 0x4DBF),  # CJK unified ext A
    (0x4E00, 0x9FFF),  # CJK unified
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0xFF66, 0xFF9F),  # halfwidth katakana
)
# A JA page is overwhelmingly kana/kanji; a Latin page mis-read by the JA model
# still sprinkles lookalikes, hence a floor rather than zero.
#
# 0.05 was far too tight. A real dealer price list came back 0.0506 — six
# THOUSANDTHS over — so the second pass never ran and the user read "エD-!" and
# "12円間" where the page says "HD-1" and blank. The ratio is a cheap hint, not
# the decision: LATIN_MIN_COVERAGE below is what actually protects a Japanese
# page, because the Latin engine cannot read kana and returns far less text,
# which is rejected. So the hint can be generous.
LATIN_PAGE_CJK_MAX = 0.30
# The Latin engine must actually cover the page — a detector that finds far
# less text than the JA pass is a failed read, not a better one.
LATIN_MIN_COVERAGE = 0.6


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES)


def items_text_length(items: list[dict]) -> int:
    """Total recognized characters, whitespace excluded."""
    return sum(len("".join(str(i.get("text", "")).split())) for i in items)


def cjk_ratio(items: list[dict]) -> float:
    """Share of recognized non-space characters that are Japanese script."""
    text = "".join("".join(str(i.get("text", "")).split()) for i in items)
    if not text:
        return 0.0
    return sum(1 for ch in text if _is_cjk(ch)) / len(text)


def prefers_latin_engine(items: list[dict]) -> bool:
    """True when the JA pass returned a page that is not Japanese."""
    if not items or not items_text_length(items):
        return False
    return cjk_ratio(items) < LATIN_PAGE_CJK_MAX


def pick_latin_result(primary: list[dict], latin: list[dict]) -> tuple[list[dict], bool]:
    """Keep the Latin read only when it covers the page. Returns (items, used_latin)."""
    primary_len = items_text_length(primary)
    latin_len = items_text_length(latin)
    if not latin_len:
        return primary, False
    if primary_len and latin_len < primary_len * LATIN_MIN_COVERAGE:
        return primary, False
    return latin, True
