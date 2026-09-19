"""§6.9 views — projection method, registration, depth transfer. Never a Qwen number."""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import call


def test_third_angle_from_ocr_text():
    out = call(
        "views.measure",
        ocr_regions=({"id": "t1", "normalized_text": "第三角法", "bbox": (10, 10, 80, 24)},),
    )
    assert out["projection_method"]["value"] == "third_angle"
    assert out["projection_method"]["source"] == "text"
    assert out["projection_method"]["confidence"] > 0.8


def test_first_angle_from_ocr_text():
    out = call(
        "views.measure",
        ocr_regions=({"normalized_text": "FIRST ANGLE", "bbox": (0, 0, 40, 10)},),
    )
    assert out["projection_method"]["value"] == "first_angle"
    assert out["projection_method"]["source"] == "text"


def test_jis_prior_when_the_sheet_is_silent():
    out = call("views.measure")
    assert out["projection_method"]["value"] == "third_angle"
    assert out["projection_method"]["source"] == "regional_prior"
    assert out["projection_method"]["confidence"] < 0.5
    assert out["views"] == ()
    assert out["transfers"] == ()


def test_stacked_frames_share_the_x_axis():
    out = call(
        "views.measure",
        frames=(
            {"id": "front", "bbox": (10.0, 80.0, 90.0, 160.0)},
            {"id": "top", "bbox": (10.0, 10.0, 90.0, 70.0)},
        ),
        ocr_regions=({"normalized_text": "第三角法", "bbox": (100, 4, 140, 16)},),
    )
    roles = {view["id"]: view for view in out["views"]}
    assert set(roles) == {"front", "top"}
    shared = tuple(view for view in out["views"] if view.get("shares_axis_with"))
    assert len(shared) >= 1
    assert shared[0]["axis"] == "x"


def test_side_span_transfers_pixels_not_a_guessed_millimetre():
    out = call(
        "views.measure",
        frames=(
            {"id": "front", "bbox": (10.0, 10.0, 90.0, 90.0)},
            {"id": "side", "bbox": (110.0, 10.0, 160.0, 90.0)},
        ),
        spans=({"id": "span_012", "ends": ((120.0, 20.0), (150.0, 20.0)), "view": "side"},),
    )
    assert len(out["transfers"]) >= 1
    xfer = out["transfers"][0]
    assert xfer["from"] == "side"
    assert "value_px" in xfer
    assert abs(xfer["value_px"] - 30.0) < 1e-6
    assert xfer.get("value_mm") is None
