"""cad.build joins solve, standards, sheetmetal, and the feature tree."""
from __future__ import annotations

from drawing_pipeline.cad import call


def test_build_joins_the_four_collections():
    ir = {
        "features": (
            {"id": "h1", "center": (0.0, 0.0), "feature_type": "hole"},
            {"id": "h2", "center": (100.0, 0.0), "feature_type": "hole"},
            {"id": "f1", "center": (1.0, 1.0), "feature_type": "weld_stud_boss"},
        ),
        "dimensions": (
            {
                "id": "d_ref",
                "original_text": "(46)",
                "driving": False,
                "value_mm": 46.0,
                "geometry_refs": ("h1", "h2"),
            },
            {
                "id": "d_drv",
                "original_text": "M8",
                "driving": True,
                "geometry_refs": ("h1",),
            },
        ),
        "constraints": (
            {
                "type": "dimension",
                "members": ("h1", "h2"),
                "dimension_id": "d_ref",
                "driving": False,
                "value_mm": 46.0,
            },
        ),
    }
    cad = call("cad.build", ir, package={"material": "SPHC", "thickness_mm": 3.2})
    assert set(cad) >= {"solve", "standards", "sheetmetal", "tree", "solids", "dof"}
    assert cad["solve"]["points"]["h1"] == (0.0, 0.0)
    assert 46.0 not in (cad["solve"].get("residual_values") or ())
    assert "(46)" not in (cad["solve"].get("residual_callouts") or ())
    assert cad["standards"]["resolved"]
    assert any(row.get("tap_drill_mm") == 6.75 for row in cad["standards"]["resolved"])
    assert cad["sheetmetal"]["k_factor"]
    types = tuple(item["feature_type"] for item in cad["tree"]["ops"])
    assert "weld_stud_boss" not in types
    assert "hole" in types
    assert cad["solids"] == ()
    assert "cam_records" not in cad


def test_thread_cut_is_tap_drill_not_major_diameter():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "thread", "params": {"nominal_mm": 8.0}},
        ),
        "dimensions": ({"original_text": "M8", "driving": True},),
        "constraints": (),
    }
    cad = call("cad.build", ir, package={})
    by_id = {item["id"]: item for item in cad["tree"]["ops"]}
    assert by_id["h1"]["mode"] == "cut"
    assert by_id["h1"]["params"]["tap_drill_mm"] == 6.75
    assert by_id["h1"]["params"]["diameter_mm"] == 6.75
    assert not any(item.get("kind") == "helix" for item in cad["tree"]["ops"])
    assert by_id["h1"]["params"].get("annotation") == "M8"


def test_hole_with_m8_callout_is_cut_at_tap_drill():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0), "params": {"diameter_mm": 8.0}},
            {"id": "h2", "feature_type": "hole", "center": (100.0, 0.0)},
        ),
        "dimensions": (
            {"id": "d1", "original_text": "M8", "driving": True, "geometry_refs": ("h1",)},
            {"id": "d2", "original_text": "143", "driving": True},
        ),
        "constraints": (
            {"type": "dimension", "members": ("h1", "h2"), "dimension_id": "d2", "driving": True},
        ),
    }
    cad = call("cad.build", ir, package={})
    by_id = {item["id"]: item for item in cad["tree"]["ops"]}
    assert by_id["h1"]["mode"] == "cut"
    assert by_id["h1"]["params"]["diameter_mm"] == 6.75
    assert by_id["h1"]["params"]["tap_drill_mm"] == 6.75
    assert by_id["h1"]["params"]["annotation"] == "M8"
    assert (by_id["h2"].get("params") or {}).get("diameter_mm") != 6.75
    dist = (
        (by_id["h2"]["center"][0] - by_id["h1"]["center"][0]) ** 2
        + (by_id["h2"]["center"][1] - by_id["h1"]["center"][1]) ** 2
    ) ** 0.5
    assert abs(dist - 143.0) < 0.1


def test_build_standards_are_a_resolved_collection():
    cad = call(
        "cad.build",
        {"features": (), "dimensions": ({"original_text": "M8"},), "constraints": ()},
        package={},
    )
    assert isinstance(cad["standards"], dict)
    rows = cad["standards"]["resolved"]
    assert rows[0]["tap_drill_mm"] == 6.75
