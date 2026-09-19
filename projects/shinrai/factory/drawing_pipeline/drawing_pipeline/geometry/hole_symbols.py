"""§6.5 hole-symbol producer. A mark proposes a location; Taubin owns the number."""
from __future__ import annotations

from drawing_pipeline.geometry.components import measure as components_measure


def _is_plus(comp):
    x0, y0, x1, y1 = comp["bbox"]
    width, height = (x1 - x0, y1 - y0)
    square = abs(width - height) / max(width, height, 1.0) < 0.35
    open_plus = 0.15 < comp["solidity"] < 0.75
    sized = 20.0 < comp["area"] < 1200.0
    no_void = int(comp["euler_number"]) == 1
    return square and open_plus and sized and no_void


def _points(comp):
    import numpy as np

    x0, y0, x1, y1 = comp["bbox"]
    cx, cy = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    radius = 0.25 * min(x1 - x0, y1 - y0)
    t = np.linspace(0.0, 2 * np.pi, 24, endpoint=False)
    return np.column_stack((cx + radius * np.cos(t), cy + radius * np.sin(t)))


def _one(comp):
    return {
        "kind": "circle",
        "points": _points(comp),
        "producer": "symbol",
        "bbox": comp["bbox"],
    }


def measure(binary=None, holes=()):
    del holes
    return tuple(_one(comp) for comp in components_measure(binary) if _is_plus(comp))
