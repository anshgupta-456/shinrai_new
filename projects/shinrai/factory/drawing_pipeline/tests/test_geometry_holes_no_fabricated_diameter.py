"""Test 5 — visible circles, unreadable dimension: pixel geometry, no mm."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.holes import _ring_near, measure


def _ring(center, radius, n=80):
    theta = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def test_visible_circle_has_pixel_geometry_and_no_fabricated_diameter():
    center = np.array([30.0, 40.0])
    radius = 12.0
    holes = measure(seeds=({"points": _ring(center, radius), "producer": "hough"},))
    assert len(holes) == 1
    hole = holes[0]
    assert hole["status"] == "proposed"
    assert "radius_px" in hole
    assert abs(hole["radius_px"] - radius) < 1e-6
    assert np.linalg.norm(hole["center"] - center) < 1e-6
    assert "diameter_mm" not in hole
    assert "radius_mm" not in hole
    assert "px_per_mm" not in hole


def test_ink_circle_is_fitted_from_the_page_without_seeds():
    import cv2

    page = np.full((200, 200), 255, dtype=np.uint8)
    cv2.circle(page, (100, 100), 28, 0, 3)
    holes = measure(gray=page)
    assert len(holes) >= 1
    hole = min(holes, key=lambda item: item["residual"])
    assert hole["status"] == "proposed"
    assert abs(hole["radius_px"] - 28.0) < 4.0
    assert np.linalg.norm(hole["center"] - np.array([100.0, 100.0])) < 4.0
    assert "diameter_mm" not in hole


def test_hough_ring_fit_only_distances_edges_in_its_local_window(monkeypatch):
    ring = _ring(np.array([50.0, 60.0]), 12.0)
    far = np.column_stack(
        (
            np.linspace(1000.0, 2000.0, 100_000),
            np.linspace(1000.0, 2000.0, 100_000),
        )
    )
    cloud = np.vstack((ring, far))
    original = np.hypot
    seen = {}

    def measured_hypot(x, y):
        seen["count"] = len(x)
        return original(x, y)

    monkeypatch.setattr(np, "hypot", measured_hypot)
    candidate = _ring_near(cloud, (50.0, 60.0, 12.0))
    assert seen["count"] <= 100
    assert len(candidate["points"]) == len(ring)
