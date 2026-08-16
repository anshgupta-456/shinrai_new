"""SketchIR validation and dimension resolution tests."""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve


def test_dimension_overrides_rect_width() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 10, "height": 10}],
        "dimensions": [{"type": "linear", "id": "d1", "value": 99, "target": "r.w"}],
    }
    ir = parse_sketch_ir(data).ir
    model = resolve(ir)
    assert model.rects[0].width == 99


@pytest.mark.parametrize(
    "width,height",
    [(10, 10), (25.5, 12.3), (100, 200), (1, 1), (500, 50)],
)
def test_rect_emit_dimensions(width: float, height: float) -> None:
    from factory_kernel.emit_openscad import emit_openscad

    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": width, "height": height}],
    }
    ir = parse_sketch_ir(data).ir
    scad = emit_openscad(ir)
    assert f"width_r = {int(width) if width == int(width) else width}" in scad


@pytest.mark.parametrize("diameter", [5, 10, 20, 33.3])
def test_circle_emit_diameter(diameter: float) -> None:
    from factory_kernel.emit_openscad import emit_openscad

    data = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "c", "center": [0, 0], "diameter": diameter}],
        "ops": [{"kind": "extrude", "profile": "c", "height": 4}],
    }
    ir = parse_sketch_ir(data).ir
    scad = emit_openscad(ir)
    val = int(diameter) if diameter == int(diameter) else diameter
    assert f"diameter_c = {val}" in scad


def test_2d_only_profile_gets_preview_extrude() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 50, "height": 30}],
        "ops": [],
    }
    ir = parse_sketch_ir(data).ir
    model = resolve(ir)
    assert model.preview_solidified is True
    assert model.extrude_profile == "r"
    assert model.extrude_height == 5.4


def test_hole_diameter_dimension_override() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 50, "height": 50}],
        "features": [{"kind": "hole", "id": "h1", "center": [25, 25], "diameter": 5}],
        "dimensions": [{"type": "diameter", "id": "d1", "value": 12, "target": "h1"}],
        "ops": [{"kind": "extrude", "profile": "r", "height": 5}],
    }
    ir = parse_sketch_ir(data).ir
    model = resolve(ir)
    assert model.holes[0].diameter == 12


def test_materialize_writes_labeled_circle_diameter() -> None:
    from factory_kernel.resolve import materialize_dimensions

    data = {
        "units": "mm",
        "entities": [
            {"kind": "circle", "id": "outer_circle", "center": [0, 0], "diameter": 2},
            {"kind": "circle", "id": "inner_circle", "center": [0, 0], "diameter": 62},
        ],
        "dimensions": [
            {"type": "diameter", "id": "d1", "value": 100, "target": "outer_circle"},
            {"type": "linear", "id": "t1", "value": 0.5, "target": "plate_thickness"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 2}],
        "ops": [{"kind": "extrude", "profile": "outer_circle", "height": 0.75}],
    }
    out = materialize_dimensions(data)
    by_id = {e["id"]: e for e in out["entities"]}
    assert by_id["outer_circle"]["diameter"] == 100
    assert out["ops"][0]["height"] == 0.5


def test_annotations_round_trip() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 50, "height": 50}],
        "ops": [{"kind": "extrude", "profile": "r", "height": 5}],
        "annotations": [
            {
                "kind": "material",
                "text": "SS400",
                "confidence": 0.9,
            },
            {
                "kind": "correction",
                "text": "t=12 (crossed out t=10)",
                "supersedes": "d_thickness",
            },
        ],
    }
    result = parse_sketch_ir(data)
    assert result.ok
    assert result.ir is not None
    assert len(result.ir.annotations) == 2
    assert result.ir.annotations[0].kind == "material"
    assert result.ir.annotations[1].supersedes == "d_thickness"
