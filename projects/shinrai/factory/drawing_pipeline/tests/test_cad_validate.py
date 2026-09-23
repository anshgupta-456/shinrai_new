"""Stage 8 VERIFY. Numbers on the record, never a gate. Missing OCCT is skipped."""
from __future__ import annotations

from drawing_pipeline.cad import call


def test_validate_always_runs_five_named_checks():
    report = call("cad.validate", {"cad": {}, "ir": {"dimensions": (), "constraints": ()}, "package": {}})
    names = tuple(item["name"] for item in report["checks"])
    assert names == ("topology", "step_roundtrip", "redimension", "mass", "unfold_roundtrip")
    assert report["status"] == "proposed"
    assert report["status"] != "verified"


def test_missing_solid_fails_topology_and_skips_step():
    """CHANGED 2026-09-22 (P6). `topology` used to SKIP when nothing was
    built, which kept it out of `errors` and let a job with no part at all
    report an empty error list. It now fails and owns that fact; the STEP
    round-trip still skips, because round-tripping a part that does not
    exist is a check that could not be asked. See
    `test_nothing_ships_silently_empty.py`."""
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": {}, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["topology"]["ok"] is False
    assert by_name["topology"]["no_solid"] is True
    assert by_name["step_roundtrip"]["ok"] is None
    assert report["errors"] == ("topology",)


def test_unfold_roundtrip_agrees_within_a_tenth():
    cad = call(
        "cad.build",
        {
            "features": (
                {"feature_type": "outline", "params": {"flanges_mm": (50.0, 80.0)}},
                {"feature_type": "bend", "params": {"angle_deg": 90.0, "radius_mm": 3.2}},
            ),
            "dimensions": (),
            "constraints": (),
        },
        package={"thickness_mm": 3.2, "material": "SPHC"},
    )
    report = call("cad.validate", {"cad": cad, "ir": {}, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["unfold_roundtrip"]["ok"] is True
    assert abs(by_name["unfold_roundtrip"]["delta_mm"]) < 0.1


def test_redimension_names_a_wrong_span():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0)},
            {"id": "h2", "feature_type": "hole", "center": (100.0, 0.0)},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "143",
                "value_mm": 143.0,
                "driving": True,
                "geometry_refs": ("h1", "h2"),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]
    assert "redimension" in report["errors"]


def test_redimension_agrees_within_iso_2768():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0)},
            {"id": "h2", "feature_type": "hole", "center": (100.15, 0.0)},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "100",
                "value_mm": 100.0,
                "driving": True,
                "geometry_refs": ("h1", "h2"),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is True
    assert by_name["redimension"]["failed"] == ()


def test_redimension_ignores_reference_dimensions():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0)},
            {"id": "h2", "feature_type": "hole", "center": (100.0, 0.0)},
        ),
        "dimensions": (
            {
                "id": "d_ref",
                "original_text": "(46)",
                "value_mm": 46.0,
                "driving": False,
                "geometry_refs": ("h1", "h2"),
            },
            {
                "id": "d_drv",
                "original_text": "100",
                "value_mm": 100.0,
                "driving": True,
                "geometry_refs": ("h1", "h2"),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is True
    assert "d_ref" not in by_name["redimension"]["failed"]
    assert by_name["redimension"]["count"] == 1


def test_mass_is_blank_volume_times_density():
    cad = {
        "sheetmetal": {"width_mm": 100.0, "length_mm": 446.0, "thickness_mm": 9.0, "material": "SPHC"},
        "solids": (),
    }
    report = call("cad.validate", {"cad": cad, "ir": {}, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    mass = by_name["mass"]
    assert mass["ok"] is True
    assert abs(mass["area_mm2"] - 44600.0) < 1e-6
    assert abs(mass["volume_mm3"] - 401400.0) < 1e-6
    assert abs(mass["mass_g"] - 401400.0 * 0.00785) < 1e-6


def test_mass_disagrees_with_a_stated_weight():
    cad = {
        "sheetmetal": {"width_mm": 100.0, "length_mm": 446.0, "thickness_mm": 9.0, "material": "SPHC"},
        "solids": (),
    }
    report = call(
        "cad.validate",
        {"cad": cad, "ir": {}, "package": {"weight_g": 1.0}},
    )
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["mass"]["ok"] is False
    assert "mass" in report["errors"]


def test_redimension_names_a_wrong_diameter():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (10.0, 10.0), "params": {"diameter_mm": 10.0}},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "φ12",
                "value_mm": 12.0,
                "driving": True,
                "geometry_refs": ("h1",),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]


def test_redimension_names_a_wrong_outline_extent():
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "params": {"width_mm": 80.0, "height_mm": 50.0}},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "100",
                "value_mm": 100.0,
                "driving": True,
                "geometry_refs": ("o1",),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": ()}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]


def test_redimension_uses_iso_286_when_the_fit_is_resolved():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0), "params": {"diameter_mm": 12.15}},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "φ12H7",
                "value_mm": 12.0,
                "driving": True,
                "geometry_refs": ("h1",),
            },
        ),
    }
    std = call("cad.standards", ir["dimensions"])
    report = call(
        "cad.validate",
        {"cad": {"solids": (), "standards": {"resolved": std}}, "ir": ir, "package": {}},
    )
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]


def test_redimension_honours_fine_grade_over_medium():
    ir = {
        "features": (
            {"id": "h1", "feature_type": "hole", "center": (0.0, 0.0)},
            {"id": "h2", "feature_type": "hole", "center": (12.15, 0.0)},
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "12 精級",
                "value_mm": 12.0,
                "driving": True,
                "geometry_refs": ("h1", "h2"),
            },
        ),
    }
    std = call("cad.standards", ir["dimensions"])
    report = call(
        "cad.validate",
        {"cad": {"solids": (), "standards": {"resolved": std}}, "ir": ir, "package": {}},
    )
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]


def test_mass_disagrees_with_a_stated_blank_size():
    cad = {
        "sheetmetal": {"width_mm": 100.0, "length_mm": 446.0, "thickness_mm": 9.0, "material": "SPHC"},
        "solids": (),
    }
    report = call(
        "cad.validate",
        {"cad": cad, "ir": {}, "package": {"blank_width_mm": 90.0, "blank_length_mm": 446.0}},
    )
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["mass"]["ok"] is False
    assert "mass" in report["errors"]


def _plate_tree():
    return call(
        "cad.features",
        {
            "features": (
                {
                    "id": "o1",
                    "feature_type": "outline",
                    "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2},
                },
            )
        },
    )


def test_flag_only_solid_is_constructed_not_skipped():
    report = call(
        "cad.validate",
        {"cad": {"solids": ({"solid": True, "volume": 1.0},)}, "ir": {}, "package": {}},
    )
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["topology"]["ok"] is True
    assert by_name["topology"].get("skipped") != "no_solid"


def test_topology_runs_brepcheck_on_a_shape():
    tree = _plate_tree()
    report = call("cad.validate", {"cad": {"solids": tree["solids"]}, "ir": {}, "package": {}})
    topo = {item["name"]: item for item in report["checks"]}["topology"]
    assert topo["ok"] is True
    assert topo["is_valid"] is True
    assert topo["n_faces"] == 6
    assert topo["n_edges"] == 12


def test_step_roundtrip_compares_volume_and_faces():
    tree = _plate_tree()
    report = call("cad.validate", {"cad": {"solids": tree["solids"]}, "ir": {}, "package": {}})
    step = {item["name"]: item for item in report["checks"]}["step_roundtrip"]
    assert step["ok"] is True
    assert abs(step["imported_volume_mm3"] - 640.0) < 1e-3
    assert abs(step["volume_delta_mm3"]) < 1e-3
    assert step["n_faces"] == 6
    assert step["n_edges"] == 12


def test_mass_prefers_solid_volume_over_blank():
    tree = _plate_tree()
    cad = {
        "sheetmetal": {"width_mm": 100.0, "length_mm": 446.0, "thickness_mm": 9.0, "material": "SPHC"},
        "solids": tree["solids"],
    }
    report = call("cad.validate", {"cad": cad, "ir": {}, "package": {}})
    mass = {item["name"]: item for item in report["checks"]}["mass"]
    assert mass["ok"] is True
    assert abs(mass["volume_mm3"] - 640.0) < 1e-3
    assert abs(mass["mass_g"] - 640.0 * 0.00785) < 1e-6


def test_redimension_measures_the_brep_bbox_not_ir_params():
    tree = _plate_tree()
    ir = {
        "features": (
            {
                "id": "o1",
                "feature_type": "outline",
                "params": {"width_mm": 80.0, "height_mm": 50.0, "thickness_mm": 3.2},
            },
        ),
        "dimensions": (
            {
                "id": "d1",
                "original_text": "80",
                "value_mm": 80.0,
                "driving": True,
                "geometry_refs": ("o1",),
            },
        ),
    }
    report = call("cad.validate", {"cad": {"solids": tree["solids"]}, "ir": ir, "package": {}})
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["redimension"]["ok"] is False
    assert "d1" in by_name["redimension"]["failed"]
