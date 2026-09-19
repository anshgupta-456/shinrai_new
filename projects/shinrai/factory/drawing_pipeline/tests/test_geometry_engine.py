"""§4.3 — many producers propose; one exact fit is kept.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry.engine import measure, tag_restored_only


def _ring(center, radius, n=120, span=(0.0, 2 * np.pi)):
    t0, t1 = span
    theta = np.linspace(t0, t1, n, endpoint=False)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def test_two_seeds_on_the_same_ring_keep_the_cleaner_fit():
    rng = np.random.default_rng(0)
    center = np.array([40.0, 55.0])
    radius = 18.0
    clean = _ring(center, radius)
    dirty = clean + rng.normal(0.0, 1.2, clean.shape)
    out = measure(
        (
            {"kind": "circle", "points": dirty, "producer": "hough"},
            {"kind": "circle", "points": clean, "producer": "ink"},
        )
    )
    assert len(out) == 1
    kept = out[0]
    assert kept["ok"] is True
    assert kept["producer"] == "ink"
    assert kept["residual"] < 1e-9
    assert np.linalg.norm(kept["center"] - center) < 1e-6
    assert set(kept["sources"]) == {"hough", "ink"}
    assert kept["model_only"] is False


def test_collinear_circle_candidate_is_dropped():
    pts = np.column_stack((np.linspace(0, 10, 20), np.zeros(20)))
    out = measure(({"kind": "circle", "points": pts, "producer": "hough"},))
    assert out == ()


def test_unknown_kind_is_keyerror():
    pts = _ring((0.0, 0.0), 5.0, n=20)
    with pytest.raises(KeyError):
        measure(({"kind": "ellipse", "points": pts, "producer": "x"},))


def test_empty_candidates_are_the_empty_set():
    assert measure(()) == ()


def test_sam_only_circle_is_model_only():
    pts = _ring((40.0, 55.0), 18.0)
    out = measure(({"kind": "circle", "points": pts, "producer": "sam"},))
    assert len(out) == 1
    assert out[0]["model_only"] is True
    assert out[0]["sources"] == ("sam",)


def test_classical_and_sam_is_not_model_only():
    pts = _ring((40.0, 55.0), 18.0)
    out = measure(
        (
            {"kind": "circle", "points": pts, "producer": "hough"},
            {"kind": "circle", "points": pts, "producer": "sam"},
        )
    )
    assert out[0]["model_only"] is False
    assert set(out[0]["sources"]) == {"hough", "sam"}


def test_restored_only_flags_entities_the_original_did_not_see():
    original = measure(({"kind": "circle", "points": _ring((10.0, 10.0), 5.0), "producer": "hough"},))
    extra = measure(({"kind": "circle", "points": _ring((80.0, 80.0), 7.0), "producer": "restore"},))
    tagged = tag_restored_only(original=original, restored=original + extra)
    flags = {round(float(entity["radius"])): entity["restored_only"] for entity in tagged}
    assert flags[5] is False
    assert flags[7] is True
