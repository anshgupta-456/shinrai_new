"""§6.6 — each polyline gets a line fit and a circle fit; lower residual wins.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A reduction, not a test. No curvature threshold. The empty set if neither
fit is ok. EDLines, when opencv-contrib is present, is one more producer
of polylines — not a second number.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.contrib import edlines
from drawing_pipeline.geometry.fitting import fit


def _empty(_pts=None):
    return {"kind": "none", "ok": False, "residual": np.inf}


def _winner(ok_fits):
    return min(ok_fits, key=lambda entity: entity["residual"])


_PICK = {True: _winner, False: lambda _ok: _empty()}


def _one(points):
    both = (fit("line", points), fit("circle", points))
    ok = tuple(filter(lambda entity: entity["ok"], both))
    chosen = _PICK[len(ok) > 0](ok)
    return {**chosen, "producer": "line-vs-arc"}


def _points_of(seed):
    return np.asarray(seed["points"], dtype=float)


def measure(polylines=(), binary=None):
    extra = tuple(_points_of(seed) for seed in edlines(binary))
    return tuple(_one(np.asarray(poly, dtype=float)) for poly in tuple(polylines) + extra)
