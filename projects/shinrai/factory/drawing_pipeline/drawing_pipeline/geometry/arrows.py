"""§6.1 arrowheads: small solid elongated components near a line end."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.components import measure as components_measure


def _aspect(comp):
    x0, y0, x1, y1 = comp["bbox"]
    w = max(x1 - x0, 1e-9)
    h = max(y1 - y0, 1e-9)
    return max(w, h) / min(w, h)


def _center(comp):
    x0, y0, x1, y1 = comp["bbox"]
    return np.array(((x0 + x1) / 2.0, (y0 + y1) / 2.0))


def _near_end(comp, segments):
    c = _center(comp)
    ends = tuple(
        np.asarray(seg["points"], dtype=float).reshape(-1, 2)
        for seg in segments
        if "points" in seg
    )
    dists = tuple(float(np.linalg.norm(c - pt)) for pts in ends for pt in pts)
    return {True: min(dists) < 12.0, False: False}[len(dists) > 0]


def _is_arrow(comp, segments):
    small = comp["area"] < 80.0
    elongated = _aspect(comp) > 1.3
    solid = comp["solidity"] > 0.7
    return small and elongated and solid and _near_end(comp, segments)


def measure(binary=None, segments=()):
    return tuple(comp for comp in components_measure(binary) if _is_arrow(comp, segments))
