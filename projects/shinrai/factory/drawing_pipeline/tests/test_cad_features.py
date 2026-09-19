"""Build-order 18: feature tree. Missing OCCT is an empty contribution."""
from __future__ import annotations

import importlib.util

from drawing_pipeline.cad import call


def test_6_unknown_feature_type_is_not_realised():
    out = call(
        "cad.features",
        {
            "features": (
                {"id": "f1", "feature_type": "weld_stud_boss"},
                {"id": "h1", "feature_type": "hole"},
                {"id": "o1", "feature_type": "outline"},
            )
        },
    )
    types = tuple(item["feature_type"] for item in out["ops"])
    assert "weld_stud_boss" not in types
    assert "hole" in types
    assert "outline" in types
    by_id = {item["id"]: item for item in out["ops"]}
    assert by_id["h1"]["mode"] == "cut"
    assert by_id["o1"]["mode"] == "add"


def test_absent_occt_is_an_empty_contribution():
    out = call("cad.features", {"features": ({"id": "h1", "feature_type": "hole"},)})
    cq = importlib.util.find_spec("cadquery")
    b123 = importlib.util.find_spec("build123d")
    missing = cq is None and b123 is None
    assert out["solids"] == ()
    assert {True: lambda: out["emitters"] == (), False: lambda: True}[missing]()


def test_disagreement_is_recorded_when_emitters_diverge(monkeypatch):
    import drawing_pipeline.cad.features as mod

    monkeypatch.setattr(
        mod,
        "EMITTERS",
        (
            ("cadquery", lambda _ops: {"name": "cadquery", "volume": 1.0}),
            ("build123d", lambda _ops: {"name": "build123d", "volume": 2.0}),
        ),
    )
    out = call("cad.features", {"features": ({"id": "o1", "feature_type": "outline"},)})
    assert out["emitters"][0]["name"] == "cadquery"
    assert out["emitters"][1]["name"] == "build123d"
    assert out["disagreement"]


def test_realized_types_are_the_mode_lookup():
    from drawing_pipeline.ir.features import REALIZED_FEATURE_TYPES

    import drawing_pipeline.cad.features as mod

    for name in REALIZED_FEATURE_TYPES:
        assert name in mod.MODE
    assert mod.MODE["outline"] == "add"
    assert "weld_stud_boss" not in mod.MODE
    assert "thickness" not in mod.MODE


def test_n_parts_are_a_nest_not_an_assembly():
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "part_id": "p1"},
            {"id": "h1", "feature_type": "hole", "part_id": "p1"},
            {"id": "o2", "feature_type": "outline", "part_id": "p2"},
            {"id": "h2", "feature_type": "hole", "part_id": "p2"},
        )
    }
    out = call("cad.features", ir, package={"parts": ({"id": "p1"}, {"id": "p2"})})
    assert set(out["nest"]) == {"p1", "p2"}
    assert tuple(item["id"] for item in out["nest"]["p1"]) == ("o1", "h1")
    assert tuple(item["id"] for item in out["nest"]["p2"]) == ("o2", "h2")
    assert all(item.get("mode") != "assemble" for item in out["ops"])


def test_emitters_write_solids_when_they_construct(monkeypatch):
    import drawing_pipeline.cad.features as mod

    monkeypatch.setattr(
        mod,
        "EMITTERS",
        (
            ("cadquery", lambda _ops: {"name": "cadquery", "solid": True, "volume": 1.0}),
            ("build123d", lambda _ops: {"name": "build123d", "solid": True, "volume": 1.0}),
        ),
    )
    out = call("cad.features", {"features": ({"id": "o1", "feature_type": "outline"},)})
    assert len(out["solids"]) == 2
    assert out["solids"][0]["solid"] is True
    assert out["disagreement"] == ()


def test_ops_carry_params_for_emitters():
    out = call(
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
    assert out["ops"][0]["params"]["width_mm"] == 10.0
    assert out["ops"][0]["params"]["height_mm"] == 20.0


def test_emitters_keep_the_occt_shape():
    out = call(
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
    assert out["solids"]
    assert out["solids"][0].get("shape") is not None
    assert abs(out["solids"][0]["volume"] - 640.0) < 1e-3
    assert out["disagreement"] == ()


def test_ops_carry_solved_centres():
    out = call(
        "cad.features",
        {"features": ({"id": "h1", "feature_type": "hole", "center": (0.0, 0.0)},)},
        points={"h1": (12.0, 34.0)},
    )
    assert out["ops"][0]["center"] == (12.0, 34.0)


def test_kiri_callout_stamps_through_drill_diameter():
    out = call(
        "cad.features",
        {
            "features": ({"id": "h1", "feature_type": "hole", "params": {"diameter_mm": 9.0}},),
            "dimensions": ({"original_text": "2-6.6キリ", "geometry_refs": ("h1",)},),
        },
        standards=call("cad.standards", ({"original_text": "2-6.6キリ"},)),
    )
    assert out["ops"][0]["params"]["diameter_mm"] == 6.6
    assert out["ops"][0]["params"]["annotation"] == "2-6.6キリ"


def test_reamer_callout_stamps_through_drill_diameter():
    out = call(
        "cad.features",
        {
            "features": ({"id": "h1", "feature_type": "hole", "params": {"diameter_mm": 9.0}},),
            "dimensions": ({"original_text": "3-8リーマ", "geometry_refs": ("h1",)},),
        },
        standards=call("cad.standards", ({"original_text": "3-8リーマ"},)),
    )
    assert out["ops"][0]["params"]["diameter_mm"] == 8.0
    assert out["ops"][0]["params"]["annotation"] == "3-8リーマ"
