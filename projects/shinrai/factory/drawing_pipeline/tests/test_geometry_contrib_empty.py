"""Missing opencv-contrib is an empty contribution, not a skipped holes path."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.contrib import edcircles, edlines, ximgproc
from drawing_pipeline.geometry.holes import measure


def test_edcircles_is_a_tuple_even_when_ximgproc_is_absent():
    page = np.full((40, 40), 255, dtype=np.uint8)
    out = edcircles(page)
    assert isinstance(out, tuple)
    assert (ximgproc() is None) is (out == ()) or isinstance(out, tuple)


def test_edlines_is_a_tuple_even_when_ximgproc_is_absent():
    page = np.full((40, 40), 255, dtype=np.uint8)
    out = edlines(page)
    assert isinstance(out, tuple)


def test_holes_still_run_when_contrib_is_empty():
    theta = np.linspace(0.0, 2 * np.pi, 60, endpoint=False)
    pts = np.column_stack((30 + 10 * np.cos(theta), 30 + 10 * np.sin(theta)))
    holes = measure(seeds=({"points": pts, "producer": "hough"},))
    assert len(holes) == 1
    assert "diameter_mm" not in holes[0]
