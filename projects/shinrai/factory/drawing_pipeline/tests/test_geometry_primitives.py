"""§6.6 — line-vs-arc is a residual reduction, not a curvature test."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.primitives import measure


def _segment(p0, p1, n=40):
    t = np.linspace(0.0, 1.0, n)
    return p0 + t[:, None] * (p1 - p0)


def _arc(center, radius, span=(0.0, np.pi / 2), n=80):
    t0, t1 = span
    theta = np.linspace(t0, t1, n)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def test_straight_span_wins_as_a_line():
    pts = _segment(np.array([0.0, 0.0]), np.array([80.0, 10.0]))
    out = measure((pts,))
    assert len(out) == 1
    assert out[0]["ok"] is True
    assert out[0]["kind"] == "line"
    assert out[0]["residual"] < 1e-9


def test_incomplete_arc_wins_as_a_circle():
    pts = _arc(np.array([40.0, 50.0]), 25.0)
    out = measure((pts,))
    assert out[0]["ok"] is True
    assert out[0]["kind"] == "circle"
    assert abs(out[0]["radius"] - 25.0) < 0.5


def test_empty_polylines_are_the_empty_set():
    assert measure(()) == ()


def test_edlines_seeds_are_reduced_the_same_way():
    page = np.full((80, 120), 255, dtype=np.uint8)
    page[40:42, 10:110] = 0
    out = measure((), binary=page)
    assert isinstance(out, tuple)
    kinds = {entity["kind"] for entity in out if entity.get("ok")}
    assert kinds <= {"line", "circle"}
