"""Build-order 13: K-factor unfold. Arithmetic, no OCCT."""
from __future__ import annotations

import math

from drawing_pipeline.cad import call


def _ba(angle_deg, radius_mm, thickness_mm, k):
    return (math.pi / 180.0) * angle_deg * (radius_mm + k * thickness_mm)


def _ossb(angle_deg, radius_mm, thickness_mm):
    return (radius_mm + thickness_mm) * math.tan(math.radians(angle_deg / 2.0))


def _bd(angle_deg, radius_mm, thickness_mm, k):
    return 2.0 * _ossb(angle_deg, radius_mm, thickness_mm) - _ba(angle_deg, radius_mm, thickness_mm, k)


def test_l_unfold_refold_agrees_within_a_tenth():
    thickness = 3.2
    radius = 3.2
    angle = 90.0
    outside = (50.0, 80.0)
    out = call(
        "cad.sheetmetal",
        thickness_mm=thickness,
        material="SPHC",
        flanges_mm=outside,
        bends=({"angle_deg": angle, "radius_mm": radius},),
    )
    k = out["k_factor"]
    bd = _bd(angle, radius, thickness, k)
    assert abs(out["flat_length_mm"] - (sum(outside) - bd)) < 0.1
    formed = out["flat_length_mm"] + bd
    assert abs(formed - sum(outside)) < 0.1
    assert abs(out["bends"][0]["ba_mm"] - _ba(angle, radius, thickness, k)) < 1e-6


def test_z_unfold_refold_agrees_within_a_tenth():
    thickness = 3.2
    radius = 3.2
    angle = 90.0
    outside = (40.0, 60.0, 40.0)
    bends = (
        {"angle_deg": angle, "radius_mm": radius},
        {"angle_deg": angle, "radius_mm": radius},
    )
    out = call(
        "cad.sheetmetal",
        thickness_mm=thickness,
        material="SPHC",
        flanges_mm=outside,
        bends=bends,
    )
    k = out["k_factor"]
    bd = 2.0 * _bd(angle, radius, thickness, k)
    assert abs(out["flat_length_mm"] - (sum(outside) - bd)) < 0.1
    formed = out["flat_length_mm"] + bd
    assert abs(formed - sum(outside)) < 0.1


def test_blank_note_9t_by_100_by_446_reproduces():
    out = call("cad.sheetmetal", blank_note="9t × 100 × 446")
    assert out["thickness_mm"] == 9.0
    assert {out["width_mm"], out["length_mm"]} == {100.0, 446.0}
    assert out["flat_length_mm"] == 446.0


def test_k_is_read_from_the_table(monkeypatch):
    from drawing_pipeline.cad import k_factor as table

    monkeypatch.setattr(table, "TABLE", {"SPHC": ((99.0, 0.99),)})
    thickness = 3.2
    radius = 3.2
    angle = 90.0
    out = call(
        "cad.sheetmetal",
        thickness_mm=thickness,
        material="SPHC",
        flanges_mm=(40.0, 40.0),
        bends=({"angle_deg": angle, "radius_mm": radius},),
    )
    expected = _ba(angle, radius, thickness, 0.99)
    assert abs(out["bends"][0]["ba_mm"] - expected) < 1e-6
    assert out["k_factor"] == 0.99


def test_aluminium_k_is_lower_than_sphc_at_r_equals_t():
    kwargs = dict(
        thickness_mm=3.2,
        flanges_mm=(40.0, 40.0),
        bends=({"angle_deg": 90.0, "radius_mm": 3.2},),
    )
    steel = call("cad.sheetmetal", material="SPHC", **kwargs)
    alu = call("cad.sheetmetal", material="AL", **kwargs)
    assert alu["k_factor"] < steel["k_factor"]


def test_unstated_bend_direction_is_recorded_not_invented():
    out = call(
        "cad.sheetmetal",
        thickness_mm=3.2,
        flanges_mm=(40.0, 40.0),
        bends=({"angle_deg": 90.0, "radius_mm": 3.2},),
    )
    assert "direction" in out["bends"][0]
    assert out["bends"][0]["direction"] is None
    assert abs(out["formed_length_mm"] - 80.0) < 1e-9
    assert out["flat_length_mm"] < out["formed_length_mm"]


def test_stated_yama_bend_is_harvested_not_invented():
    package = {
        "pages": (
            {
                "page_notes": ({"text": "t3.2 山曲げ"},),
                "ocr": (),
            },
        )
    }
    ir = {
        "features": (
            {"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}},
            {"feature_type": "outline", "params": {"flanges_mm": (40.0, 40.0)}},
        )
    }
    out = call("cad.sheetmetal", ir, package=package)
    assert out["bends"][0]["direction"] == "山曲げ"


def test_stated_tani_bend_is_harvested_not_invented():
    package = {
        "pages": (
            {
                "page_notes": ({"text": "t3.2 谷曲げ"},),
                "ocr": (),
            },
        )
    }
    ir = {
        "features": (
            {"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}},
            {"feature_type": "outline", "params": {"flanges_mm": (40.0, 40.0)}},
        )
    }
    out = call("cad.sheetmetal", ir, package=package)
    assert out["bends"][0]["direction"] == "谷曲げ"


def test_harvests_gauge_material_bends_and_flanges_from_ir_and_package():
    package = {
        "pages": (
            {
                "page_notes": (
                    {"id": "n1", "text": "t3.2"},
                    {"id": "n2", "text": "材質 SPHC"},
                    {"id": "n3", "text": "L曲げ"},
                ),
                "ocr": (),
                "scale": {},
            },
        )
    }
    ir = {
        "features": (
            {"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}},
            {"feature_type": "outline", "params": {"flanges_mm": (50.0, 80.0)}},
        )
    }
    out = call("cad.sheetmetal", ir, package=package)
    assert out["thickness_mm"] == 3.2
    assert out["material"] == "SPHC"
    assert len(out["bends"]) == 1
    bd = out["bends"][0]["bd_mm"]
    assert abs(out["flat_length_mm"] - (130.0 - bd)) < 0.1
    assert out["flanges_mm"] == (50.0, 80.0)


def test_harvests_t_equals_from_ocr():
    package = {"pages": ({"page_notes": (), "ocr": ({"text": "t=10"},)},)}
    out = call("cad.sheetmetal", {"features": ()}, package=package)
    assert out["thickness_mm"] == 10.0


def test_harvests_aluminium_from_notes():
    package = {"pages": ({"page_notes": ({"text": "材質 アルミ t3.2"},), "ocr": ()},)}
    out = call(
        "cad.sheetmetal",
        {"features": ({"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}}, {"feature_type": "outline", "params": {"flanges_mm": (40.0, 40.0)}})},
        package=package,
    )
    steel = call("cad.sheetmetal", material="SPHC", thickness_mm=3.2, flanges_mm=(40.0, 40.0), bends=({"angle_deg": 90.0, "radius_mm": 3.2},))
    assert out["material"] in {"AL", "アルミ", "アルミニウム"}
    assert out["k_factor"] < steel["k_factor"]


def test_harvests_blank_note_from_page_notes():
    package = {"pages": ({"page_notes": ({"text": "9t × 100 × 446"},), "ocr": ()},)}
    out = call("cad.sheetmetal", {}, package=package)
    assert out["thickness_mm"] == 9.0
    assert {out["width_mm"], out["length_mm"]} == {100.0, 446.0}
    assert out["flat_length_mm"] == 446.0
