"""A circle drawn inside the part, that nothing extrudes, is a hole through it.

MEASURED 2026-09-12 on the 80 x 80 flange uploaded from the UI. Its Ø12 centre hole
reached the IR as a CircleEntity — a second profile standing beside the outline — while
the extrude op names only the outline. Every emitter builds geometry for a circle solely
when it IS the extrude profile, so the SCAD declared

    diameter_circle_center = 12;  // entity circle_center

and then cut nothing at all. Eight tapped holes were cut and the bore was a flat patch in
the middle of the render, which is how the operator spotted it.

A closed circle on a part drawing means one of three things: the outline, a separate
body, or a hole through this part. The first two are excluded by construction here — a
circle any op names is left alone, and so is one not wholly inside the extruded profile —
so what remains can only be the third.

The promotion changes what the IR SAYS the circle is, never what it measures: diameter
and centre carry across untouched, and `circles_promoted_to_holes` records it.
"""
from __future__ import annotations

import re

import pytest

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.hole_normalize import promote_inner_circles_to_holes
from factory_kernel.ir import parse_sketch_ir

ROUNDED = [
    {"kind": "line", "to": [75.0, 0.0]}, {"kind": "arc", "to": [80.0, 5.0], "radius": 5.0, "sweep": "ccw"},
    {"kind": "line", "to": [80.0, 75.0]}, {"kind": "arc", "to": [75.0, 80.0], "radius": 5.0, "sweep": "ccw"},
    {"kind": "line", "to": [5.0, 80.0]}, {"kind": "arc", "to": [0.0, 75.0], "radius": 5.0, "sweep": "ccw"},
    {"kind": "line", "to": [0.0, 5.0]}, {"kind": "arc", "to": [5.0, 0.0], "radius": 5.0, "sweep": "ccw"},
]


def _ir(entities, ops=None, features=None):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": entities,
        "features": features if features is not None else [
            {"kind": "hole", "id": "h1", "center": [9.1, 9.4], "diameter": 8.0}],
        "dimensions": [],
        "ops": ops if ops is not None else [
            {"kind": "extrude", "op": "add", "profile": "outline", "height": 8.0}],
        "metadata": {},
    }


def _flange(circle_centre=(40.0, 40.0), d=12.0):
    return _ir([
        {"kind": "path", "id": "outline", "start": [5.0, 0.0], "closed": True,
         "segments": [dict(s) for s in ROUNDED]},
        {"kind": "circle", "id": "circle_center", "center": list(circle_centre), "diameter": d},
    ])


def test_the_centre_bore_becomes_a_hole() -> None:
    out, promoted = promote_inner_circles_to_holes(_flange())
    assert promoted == ["circle_center"]
    holes = {f["id"]: f for f in out["features"] if f["kind"] == "hole"}
    assert holes["circle_center"]["center"] == [40.0, 40.0]
    assert holes["circle_center"]["diameter"] == 12.0
    assert [e["id"] for e in out["entities"]] == ["outline"]
    assert out["metadata"]["circles_promoted_to_holes"] == ["circle_center"]


def test_the_emitter_now_actually_cuts_it() -> None:
    """The whole point: the SCAD used to declare the bore and cut nothing."""
    before = parse_sketch_ir(_flange())
    assert before.ir is not None, before.errors
    assert len(re.findall(r"cylinder", emit_openscad(before.ir))) == 1

    out, _ = promote_inner_circles_to_holes(_flange())
    after = parse_sketch_ir(out)
    assert after.ir is not None, after.errors
    assert len(re.findall(r"cylinder", emit_openscad(after.ir))) == 2


def test_a_circle_outside_the_profile_is_a_separate_body() -> None:
    ir = _ir([
        {"kind": "path", "id": "outline", "start": [5.0, 0.0], "closed": True,
         "segments": [dict(s) for s in ROUNDED]},
        {"kind": "circle", "id": "other", "center": [200.0, 40.0], "diameter": 12.0},
    ])
    assert promote_inner_circles_to_holes(ir)[1] == []


def test_a_circle_straddling_the_edge_is_left_alone() -> None:
    """Wholly inside, or not at all — a circle hanging over the boundary is not a bore."""
    assert promote_inner_circles_to_holes(_flange(circle_centre=(2.0, 40.0)))[1] == []


def test_the_outline_of_a_disk_is_never_promoted() -> None:
    """On a flange the profile IS a circle, and it must stay the part."""
    ir = _ir(
        [{"kind": "circle", "id": "disk", "center": [40.0, 40.0], "diameter": 80.0}],
        ops=[{"kind": "extrude", "op": "add", "profile": "disk", "height": 8.0}],
    )
    assert promote_inner_circles_to_holes(ir)[1] == []


def test_a_circle_an_op_names_is_left_alone() -> None:
    """It is somebody's profile, whatever the op does with it."""
    ir = _ir([
        {"kind": "path", "id": "outline", "start": [5.0, 0.0], "closed": True,
         "segments": [dict(s) for s in ROUNDED]},
        {"kind": "circle", "id": "cut1", "center": [40.0, 40.0], "diameter": 12.0},
    ], ops=[
        {"kind": "extrude", "op": "add", "profile": "outline", "height": 8.0},
        {"kind": "extrude", "op": "cut", "profile": "cut1", "height": 8.0},
    ])
    assert promote_inner_circles_to_holes(ir)[1] == []


@pytest.mark.parametrize("ops", [[], [{"kind": "revolve", "profile": "outline", "angle": 360}]])
def test_without_an_extruded_profile_there_is_nothing_to_be_inside_of(ops) -> None:
    ir = _flange()
    ir["ops"] = ops
    assert promote_inner_circles_to_holes(ir)[1] == []


def test_a_model_with_no_circles_is_returned_untouched() -> None:
    ir = _ir([{"kind": "rect", "id": "outline", "corner": [0.0, 0.0],
               "width": 80.0, "height": 80.0}])
    out, promoted = promote_inner_circles_to_holes(ir)
    assert promoted == [] and out is ir


def test_a_rect_outline_holds_its_bore_too() -> None:
    ir = _ir([
        {"kind": "rect", "id": "outline", "corner": [0.0, 0.0], "width": 80.0, "height": 80.0},
        {"kind": "circle", "id": "bore", "center": [40.0, 40.0], "diameter": 12.0},
    ])
    assert promote_inner_circles_to_holes(ir)[1] == ["bore"]
