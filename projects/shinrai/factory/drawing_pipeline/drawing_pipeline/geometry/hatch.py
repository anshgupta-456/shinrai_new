"""§6.1 hatch: parallel equally spaced segments. Fewer than three → empty."""
from __future__ import annotations

import numpy as np


def _angle(seg):
    pts = np.asarray(seg["points"], dtype=float)
    return float(np.degrees(np.arctan2(pts[-1, 1] - pts[0, 1], pts[-1, 0] - pts[0, 0]))) % 180.0


def _offset(seg):
    pts = np.asarray(seg["points"], dtype=float)
    mid = pts.mean(axis=0)
    ang = np.radians(_angle(seg))
    normal = np.array((-np.sin(ang), np.cos(ang)))
    return float(np.dot(mid, normal))


def _group(segments):
    bins = {}
    for seg in segments:
        key = round(_angle(seg) / 5.0) * 5
        bins.setdefault(key, []).append(seg)
    return tuple(tuple(group) for group in bins.values() if len(group) >= 3)


def _equal(group):
    offs = np.array(sorted(_offset(seg) for seg in group), dtype=float)
    gaps = np.diff(offs)
    return {True: float(np.std(gaps) / max(float(np.mean(gaps)), 1e-9)) < 0.25, False: False}[
        len(gaps) > 0 and float(np.mean(gaps)) > 1.0
    ]


def measure(segments=()):
    groups = tuple(group for group in _group(segments) if _equal(group))
    return tuple(
        {
            "type": "hatch",
            "segments": len(group),
            "spacing_px": float(np.mean(np.diff(sorted(_offset(seg) for seg in group)))),
            "producer": "hatch",
        }
        for group in groups
    )
