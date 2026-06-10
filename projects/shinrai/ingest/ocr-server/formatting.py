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
    unknown codes fall through verbatim (Paddle errors → 400 at the route)."""
    aliases = {
        "ja": "japan",
        "jpn": "japan",
        "en": "en",
        "eng": "en",
        "zh": "ch",
        "ko": "korean",
    }
    return aliases.get(language.lower(), language.lower())
