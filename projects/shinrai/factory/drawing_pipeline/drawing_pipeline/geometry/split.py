"""§6.6 Fletcher–Kasturi text/graphics split. Empty → two empty tuples."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.components import measure as components_measure


def _aspect(comp):
    x0, y0, x1, y1 = comp["bbox"]
    w = max(x1 - x0, 1e-9)
    h = max(y1 - y0, 1e-9)
    return max(w, h) / min(w, h), w, h


def _is_text(comp, items):
    areas = np.array([item["area"] for item in items], dtype=float)
    median = float(np.median(areas)) if len(areas) else 0.0
    _aspect_ratio, width, height = _aspect(comp)
    tall_stroke = height > 40.0 and width < 8.0
    wide_stroke = width > 40.0 and height < 8.0
    small = comp["area"] < max(0.4 * max(median * 4.0, 1.0), 1.0) and comp["area"] < 200.0
    return small and not tall_stroke and not wide_stroke


def measure(binary=None, components=None):
    """`components` lets a caller hand over the pass it already paid for.

    MEASURED 2026-09-21: `page.measure` computes the connected components and
    then this recomputed them on the same pixels — 18 s of a 28 s call, and
    the third place the same duplication was found (see `arrows.measure`)."""
    items = _ITEMS[components is not None](components, binary)
    return {
        "text": tuple(item for item in items if _is_text(item, items)),
        "graphics": tuple(item for item in items if not _is_text(item, items)),
    }


_ITEMS = {True: lambda given, _b: given, False: lambda _g, binary: components_measure(binary)}
