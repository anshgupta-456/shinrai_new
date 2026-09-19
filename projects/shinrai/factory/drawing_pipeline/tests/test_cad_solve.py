"""Build-order 17: 2D GCS. Ink is the guess. (46) is not a residual."""
from __future__ import annotations

import math

from drawing_pipeline.cad import call


def test_symmetric_hole_row_solves_to_symmetric():
    points = {"h1": (0.0, 0.4), "h2": (50.0, -0.3), "h3": (100.0, 0.2)}
    constraints = (
        {"type": "horizontal", "members": ("h1", "h2")},
        {"type": "horizontal", "members": ("h2", "h3")},
        {"type": "symmetric", "members": ("h1", "h3", "h2")},
        {"type": "equal", "members": ("h1", "h2", "h2", "h3")},
    )
    out = call("cad.solve", points=points, constraints=constraints)
    p = out["points"]
    assert abs(p["h1"][1] - p["h2"][1]) < 1e-4
    assert abs(p["h2"][1] - p["h3"][1]) < 1e-4
    assert abs((p["h1"][0] + p["h3"][0]) / 2.0 - p["h2"][0]) < 1e-4
    assert abs((p["h2"][0] - p["h1"][0]) - (p["h3"][0] - p["h2"][0])) < 1e-4
    assert out["status"] == "proposed"
    assert "max_point_move_mm" in out
    assert out["max_point_move_mm"] >= 0.0
    assert "solve_residual_mm" in out


def test_dof_remaining_drops_as_constraints_are_added():
    points = {"a": (0.0, 0.0), "b": (10.0, 0.4)}
    none = call("cad.solve", points=points, constraints=())
    one = call(
        "cad.solve",
        points=points,
        constraints=({"type": "horizontal", "members": ("a", "b")},),
    )
    two = call(
        "cad.solve",
        points=points,
        constraints=(
            {"type": "horizontal", "members": ("a", "b")},
            {"type": "distance", "members": ("a", "b"), "value_mm": 10.0},
        ),
    )
    assert none["dof_remaining"] > one["dof_remaining"] > two["dof_remaining"]
    assert none["dof_remaining"] == 4
    assert one["dof_remaining"] == 3
    assert two["dof_remaining"] == 2


def test_15_reference_dimension_is_not_in_the_residual_set():
    ir = {
        "features": (
            {"id": "h1", "center": (0.0, 0.0)},
            {"id": "h2", "center": (100.0, 0.0)},
        ),
        "dimensions": (
            {
                "id": "d_ref",
                "original_text": "(46)",
                "driving": False,
                "geometry_refs": ("h1", "h2"),
                "value_mm": 46.0,
            },
            {
                "id": "d_drv",
                "original_text": "143",
                "driving": True,
                "geometry_refs": ("h1", "h2"),
                "value_mm": 143.0,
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
            {
                "type": "dimension",
                "members": ("h1", "h2"),
                "dimension_id": "d_drv",
                "driving": True,
                "value_mm": 143.0,
            },
        ),
    }
    out = call("cad.solve", ir)
    p = out["points"]
    dist = math.hypot(p["h2"][0] - p["h1"][0], p["h2"][1] - p["h1"][1])
    assert abs(dist - 143.0) < 0.1
    assert abs(dist - 46.0) > 50.0
    assert "(46)" not in tuple(out.get("residual_callouts") or ())
    assert 46.0 not in tuple(out.get("residual_values") or ())


def test_5_unbound_hole_does_not_fabricate_a_diameter():
    ir = {
        "features": ({"id": "h1", "center": (8.0, 9.0), "feature_type": "hole"},),
        "constraints": (),
    }
    out = call("cad.solve", ir)
    assert out["points"]["h1"] == (8.0, 9.0)
    assert "diameter_mm" not in out
    assert isinstance(out["points"]["h1"], tuple)
    assert len(out["points"]["h1"]) == 2


def test_unknown_constraint_type_contributes_no_residual():
    points = {"a": (0.0, 0.0), "b": (4.0, 0.0)}
    none = call("cad.solve", points=points, constraints=())
    noise = call(
        "cad.solve",
        points=points,
        constraints=({"type": "weld_group", "members": ("a", "b")},),
    )
    assert noise["dof_remaining"] == none["dof_remaining"]
    assert noise["points"]["a"] == (0.0, 0.0)
    assert noise["solve_residual_mm"] == 0.0


def test_driving_original_text_becomes_value_mm():
    ir = {
        "features": (
            {"id": "h1", "center": (0.0, 0.0)},
            {"id": "h2", "center": (100.0, 0.0)},
        ),
        "dimensions": ({"id": "d1", "original_text": "143", "driving": True},),
        "constraints": (
            {"type": "dimension", "members": ("h1", "h2"), "dimension_id": "d1", "driving": True},
        ),
    }
    out = call("cad.solve", ir)
    p = out["points"]
    dist = math.hypot(p["h2"][0] - p["h1"][0], p["h2"][1] - p["h1"][1])
    assert abs(dist - 143.0) < 0.1
    assert 143.0 in tuple(out.get("residual_values") or ())


def test_package_scale_converts_when_pages_have_none():
    ir = {"features": ({"id": "h1", "center": (20.0, 40.0), "feature_type": "hole"},), "constraints": ()}
    out = call("cad.solve", ir, package={"scale": {"px_per_mm": 2.0}, "pages": ({"scale": {}},)})
    assert out["points"]["h1"] == (10.0, 20.0)
    assert out["space"] == "mm"


def test_dof_is_a_named_function():
    out = call("cad.dof", points={"a": (0.0, 0.0), "b": (1.0, 0.0)}, constraints=())
    assert out["dof_remaining"] == 4


def test_solve_move_is_recorded_disagreement():
    ir = {
        "features": (
            {"id": "h1", "center": (0.0, 0.0)},
            {"id": "h2", "center": (100.0, 0.0)},
        ),
        "dimensions": ({"id": "d1", "original_text": "143", "driving": True},),
        "constraints": (
            {"type": "dimension", "members": ("h1", "h2"), "dimension_id": "d1", "driving": True},
        ),
    }
    out = call("cad.solve", ir)
    assert out["max_point_move_mm"] > 1.0
    assert out["disagreement"]
    assert out["status"] == "proposed"


def test_unmoved_ink_is_not_a_disagreement():
    out = call("cad.solve", points={"a": (0.0, 0.0)}, constraints=())
    assert out["max_point_move_mm"] == 0.0
    assert out["disagreement"] == ()


def test_missing_scale_is_pixel_space_and_recorded():
    ir = {"features": ({"id": "h1", "center": (80.0, 90.0), "feature_type": "hole"},), "constraints": ()}
    out = call("cad.solve", ir, package={"pages": ({"scale": {}},)})
    assert out["points"]["h1"] == (80.0, 90.0)
    assert out["space"] == "px"


def test_px_per_mm_converts_ir_centres_to_mm():
    ir = {"features": ({"id": "h1", "center": (20.0, 40.0), "feature_type": "hole"},), "constraints": ()}
    out = call("cad.solve", ir, package={"pages": ({"scale": {"px_per_mm": 2.0}},)})
    assert out["points"]["h1"] == (10.0, 20.0)
    assert out["space"] == "mm"


def test_explicit_points_are_not_rescaled():
    out = call(
        "cad.solve",
        points={"h1": (20.0, 40.0)},
        constraints=(),
        package={"pages": ({"scale": {"px_per_mm": 2.0}},)},
    )
    assert out["points"]["h1"] == (20.0, 40.0)


def test_solve_has_no_ifexp():
    import ast
    import inspect

    from drawing_pipeline.cad import solve as mod

    tree = ast.parse(inspect.getsource(mod))
    hits = [node for node in ast.walk(tree) if isinstance(node, ast.IfExp)]
    assert hits == []
