"""Stage 8 DFM. Named findings, versioned rules, silent on a clean part."""
from __future__ import annotations

from drawing_pipeline.cad import call


def test_hole_smaller_than_thickness_is_named():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "h1", "feature_type": "hole", "params": {"diameter_mm": 2.0}},
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 40.0, "height_mm": 40.0}},
                )
            },
            "cad": {"sheetmetal": {"thickness_mm": 3.2, "bends": (), "material": "SPHC"}},
            "package": {},
        },
    )
    codes = tuple(item["code"] for item in out["findings"])
    assert "hole_smaller_than_material" in codes
    hit = next(item for item in out["findings"] if item["code"] == "hole_smaller_than_material")
    assert hit["feature_id"] == "h1"


def test_clean_plate_is_silent():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "h1", "feature_type": "hole", "center": (20.0, 20.0), "params": {"diameter_mm": 8.0}},
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 80.0}},
                )
            },
            "cad": {"sheetmetal": {"thickness_mm": 3.2, "bends": (), "material": "SPHC"}},
            "package": {},
        },
    )
    assert out["findings"] == ()


def test_hole_too_close_to_a_stated_bend():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "h1", "feature_type": "hole", "center": (10.0, 25.0), "params": {"diameter_mm": 8.0}},
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
                )
            },
            "cad": {
                "sheetmetal": {
                    "thickness_mm": 3.2,
                    "bends": ({"angle_deg": 90.0, "radius_mm": 3.2, "position_mm": 11.0},),
                    "material": "SPHC",
                }
            },
            "package": {},
        },
    )
    hit = next(item for item in out["findings"] if item["code"] == "hole_to_bend")
    assert hit["feature_id"] == "h1"
    assert hit["need_mm"] == 2.5 * 3.2 + 3.2


def test_bend_without_position_does_not_invent_hole_to_bend():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "h1", "feature_type": "hole", "center": (10.0, 25.0), "params": {"diameter_mm": 8.0}},
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
                )
            },
            "cad": {
                "sheetmetal": {
                    "thickness_mm": 3.2,
                    "bends": ({"angle_deg": 90.0, "radius_mm": 3.2},),
                    "material": "SPHC",
                }
            },
            "package": {},
        },
    )
    assert all(item["code"] != "hole_to_bend" for item in out["findings"])


def test_interrupted_bend_without_relief_is_named():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
                    {
                        "id": "s1",
                        "feature_type": "slot",
                        "params": {"width_mm": 20.0, "height_mm": 8.0, "offset_x_mm": 40.0, "offset_y_mm": 25.0},
                    },
                )
            },
            "cad": {
                "sheetmetal": {
                    "thickness_mm": 3.2,
                    "bends": ({"angle_deg": 90.0, "radius_mm": 3.2, "position_mm": 40.0},),
                    "material": "SPHC",
                }
            },
            "package": {},
        },
    )
    assert any(item["code"] == "bend_relief" for item in out["findings"])


def test_interrupted_bend_with_relief_is_silent():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
                    {
                        "id": "s1",
                        "feature_type": "slot",
                        "params": {"width_mm": 20.0, "height_mm": 8.0, "offset_x_mm": 40.0, "offset_y_mm": 25.0},
                    },
                    {
                        "id": "r1",
                        "feature_type": "bend_relief",
                        "params": {"width_mm": 4.0, "offset_x_mm": 40.0},
                    },
                )
            },
            "cad": {
                "sheetmetal": {
                    "thickness_mm": 3.2,
                    "bends": ({"angle_deg": 90.0, "radius_mm": 3.2, "position_mm": 40.0},),
                    "material": "SPHC",
                }
            },
            "package": {},
        },
    )
    assert all(item["code"] != "bend_relief" for item in out["findings"])


def test_slot_too_close_to_a_stated_bend():
    out = call(
        "cad.dfm",
        {
            "ir": {
                "features": (
                    {
                        "id": "s1",
                        "feature_type": "slot",
                        "params": {"width_mm": 17.0, "height_mm": 8.0, "offset_x_mm": 10.0, "offset_y_mm": 25.0},
                    },
                    {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
                )
            },
            "cad": {
                "sheetmetal": {
                    "thickness_mm": 3.2,
                    "bends": ({"angle_deg": 90.0, "radius_mm": 3.2, "position_mm": 11.0},),
                    "material": "SPHC",
                }
            },
            "package": {},
        },
    )
    hit = next(item for item in out["findings"] if item["code"] == "hole_to_bend")
    assert hit["feature_id"] == "s1"


def test_short_harvested_flange_is_named():
    ir = {
        "features": (
            {"feature_type": "outline", "params": {"flanges_mm": (10.0, 80.0)}},
            {"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}},
        ),
        "dimensions": (),
        "constraints": (),
    }
    cad = call("cad.build", ir, package={"thickness_mm": 3.2, "material": "SPHC"})
    assert cad["sheetmetal"]["flanges_mm"] == (10.0, 80.0)
    out = call("cad.dfm", {"ir": ir, "cad": cad, "package": {}})
    hit = next(item for item in out["findings"] if item["code"] == "minimum_flange_length")
    assert hit["length_mm"] == 10.0
