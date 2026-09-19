"""§6.1.1 M-LSD — segment endpoints are a proposal. TLS owns the line."""
from __future__ import annotations


def propose(*, segments=(), weights=None, **_discarded):
    del weights
    return tuple(
        {"kind": "line", "points": _as_points(seg), "producer": "mlsd"} for seg in segments
    )


def _as_points(seg):
    import numpy as np

    return np.asarray(seg, dtype=float)
