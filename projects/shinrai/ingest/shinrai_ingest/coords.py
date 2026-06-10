"""THE single coordinate-conversion module (INGEST-PLAN step 3, §6.1).

Canonical bbox everywhere in SHINRAI: **PDF points (1/72"), TOP-LEFT origin,
[x0, y0, x1, y1], displayed-page (rotation/cropbox-applied) space** — exactly
what events/protocol.ts AnswerCitation.bbox carries.

NOTHING else in this tree converts coordinates:
- ODL emits [left, bottom, right, top] with a BOTTOM-LEFT origin → flip here.
- OCR/raster boxes are pixels at a known dpi → scale here (points = px·72/dpi).
- LiteParse TextItems are ALREADY canonical (top-left points, Y-down) →
  validate only, never convert.

A wrong convention renders wrong WITHOUT erroring — only the render-verified
golden overlay fixtures (tests/overlay.py) can see it. Every parser ships one.
"""
from __future__ import annotations

import math

BBox = list[float]


def validate_bbox(bbox: list[float] | tuple[float, ...]) -> BBox:
    """Strict canonical-bbox validator: 4 finite non-negative floats with
    x0 < x1 and y0 < y1. Raises ValueError; callers fail-soft or fail-closed
    per their lane policy."""
    if len(bbox) != 4:
        raise ValueError(f"bbox must have 4 elements, got {len(bbox)}")
    x0, y0, x1, y1 = (float(v) for v in bbox)
    for v in (x0, y0, x1, y1):
        if not math.isfinite(v):
            raise ValueError(f"bbox has non-finite value: {bbox}")
        if v < 0:
            raise ValueError(f"bbox has negative value: {bbox}")
    if not (x0 < x1 and y0 < y1):
        raise ValueError(f"bbox not normalized (x0<x1, y0<y1): {bbox}")
    return [x0, y0, x1, y1]


def odl_to_canonical(odl_bbox: list[float] | tuple[float, ...], page_height_pt: float) -> BBox:
    """ODL [left, bottom, right, top] (bottom-left origin, points) →
    canonical [x0, y0, x1, y1] (top-left origin).

    ``page_height_pt`` is the DISPLAYED page height (rotation applied): for a
    /Rotate 90|270 page that is the MediaBox WIDTH — the caller passes the
    displayed dims, this module never guesses."""
    if len(odl_bbox) != 4:
        raise ValueError(f"ODL bbox must have 4 elements, got {len(odl_bbox)}")
    left, bottom, right, top = (float(v) for v in odl_bbox)
    return validate_bbox([left, page_height_pt - top, right, page_height_pt - bottom])


def pixels_to_points(px_bbox: list[float] | tuple[float, ...], dpi: float) -> BBox:
    """Raster/OCR pixels (top-left origin) at ``dpi`` → canonical points."""
    if dpi <= 0:
        raise ValueError(f"dpi must be positive, got {dpi}")
    scale = 72.0 / float(dpi)
    return validate_bbox([float(v) * scale for v in px_bbox])


def points_to_pixels(pt_bbox: list[float] | tuple[float, ...], dpi: float) -> BBox:
    """Canonical points → pixels at ``dpi`` (for crops / overlay rendering)."""
    if dpi <= 0:
        raise ValueError(f"dpi must be positive, got {dpi}")
    scale = float(dpi) / 72.0
    return [float(v) * scale for v in validate_bbox(pt_bbox)]


def clamp_to_page(bbox: list[float] | tuple[float, ...], page_width_pt: float, page_height_pt: float) -> BBox:
    """Clamp a canonical bbox to the displayed page rect."""
    x0, y0, x1, y1 = validate_bbox(bbox)
    return validate_bbox(
        [
            min(max(x0, 0.0), page_width_pt),
            min(max(y0, 0.0), page_height_pt),
            min(max(x1, 0.0), page_width_pt),
            min(max(y1, 0.0), page_height_pt),
        ]
    )
