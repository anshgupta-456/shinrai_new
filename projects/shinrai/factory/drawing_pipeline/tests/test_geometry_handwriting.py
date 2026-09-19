"""Handwritten labels stay labels. A mid-row ink run is recorded as struck."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.learned import measure


def test_handwritten_label_is_not_struck_without_ink():
    out = measure(proposals={"handwriting": {"labels": ({"bbox": (2, 2, 20, 12)},)}})
    label = out["handwriting"][0]
    assert label["kind"] == "handwritten"
    assert label["struck"] is False
    assert "diameter_mm" not in label


def test_mid_row_dark_run_is_struck():
    page = np.full((30, 40), 255, dtype=np.uint8)
    page[10, 5:25] = 0
    out = measure(
        proposals={"handwriting": {"labels": ({"bbox": (4, 4, 28, 16)},)}},
        binary=page,
    )
    assert out["handwriting"][0]["struck"] is True
