"""Skew runs on every page, at bounded analysis resolution."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import skew as skew_mod


def test_radon_keeps_every_angle_but_bounds_the_analysis_raster(monkeypatch):
    import skimage.transform

    seen = {}

    def fake_radon(image, *, theta, circle):
        seen["shape"] = image.shape
        seen["theta"] = tuple(theta)
        seen["circle"] = circle
        result = np.zeros((8, len(theta)), dtype=float)
        result[:, 37] = 1.0
        return result

    monkeypatch.setattr(skimage.transform, "radon", fake_radon)
    angle = skew_mod._radon_angle(np.full((1024, 768), 255, dtype=np.uint8))
    assert max(seen["shape"]) <= 256
    assert len(seen["theta"]) == 180
    assert seen["circle"] is False
    assert angle == 37.0
