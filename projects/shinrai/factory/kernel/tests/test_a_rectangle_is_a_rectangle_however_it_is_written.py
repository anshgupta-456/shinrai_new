"""A rectangle is a rectangle, however the model wrote it.

MEASURED 2026-11-26 on 182-260302-1823-NAM page 1: the same model wrote the same 80 x 80 flange plate as a
`rect` on one GPU (192.168.30.206) and as a closed `path` of four lines on another (192.168.30.53). Every
plate step after the model asks for one `rect`, so on the second machine the stated-hole search and the corner
radii stepped aside: four Ø5 holes were never looked for, the R5 corners never fitted (14 holes -> 11).
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.outline_rect import canonical_rects, rect_from_outline

SQUARE_PATH = {"kind": "path", "id": "p1_outline", "start": [0.0, 0.0], "closed": True, "segments": [
    {"kind": "line", "to": [80.0, 0.0]}, {"kind": "line", "to": [80.0, 80.0]},
    {"kind": "line", "to": [0.0, 80.0]}, {"kind": "line", "to": [0.0, 0.0]}]}


def _plate(outline: dict) -> dict:
    return {"units": "mm", "view": "front", "entities": [outline],
            "ops": [{"kind": "extrude", "profile": outline["id"], "height": 8.0, "op": "add"}],
            "features": [{"kind": "hole", "id": "h1", "center": [40.0, 40.0], "diameter": 12.0}],
            "dimensions": [], "clarify": [], "metadata": {}}


def test_the_1823_square_written_as_a_path_is_a_rect_with_the_same_id() -> None:
    r = rect_from_outline(SQUARE_PATH)
    assert r == {"id": "p1_outline", "kind": "rect", "corner": [0.0, 0.0], "width": 80.0, "height": 80.0}


def test_a_path_that_does_not_repeat_its_start_and_a_polygon_are_rects_too() -> None:
    open_end = dict(SQUARE_PATH, segments=SQUARE_PATH["segments"][:3])
    assert rect_from_outline(open_end)["width"] == 80.0
    poly = {"kind": "polygon", "id": "o", "points": [[10, 5], [10, 59], [82, 59], [82, 5]]}
    assert rect_from_outline(poly) == {"id": "o", "kind": "rect", "corner": [10.0, 5.0], "width": 72.0, "height": 54.0}


@pytest.mark.parametrize("outline", [
    # rounded corners (the .206 reading after its corner step): not four lines
    {"kind": "path", "id": "o", "start": [5, 0], "closed": True, "segments": [
        {"kind": "line", "to": [75, 0]}, {"kind": "arc", "to": [80, 5], "radius": 5, "sweep": "ccw"},
        {"kind": "line", "to": [80, 80]}, {"kind": "line", "to": [0, 80]}, {"kind": "line", "to": [0, 0]}]},
    # a notch: six corners
    {"kind": "polygon", "id": "o", "points": [[0, 0], [80, 0], [80, 80], [40, 80], [40, 60], [0, 60]]},
    # tilted: four corners that are not its bounding box's
    {"kind": "polygon", "id": "o", "points": [[10, 0], [80, 10], [70, 80], [0, 70]]},
    # the bounding box's corners in a crossing order: a bow tie, not a rectangle
    {"kind": "polygon", "id": "o", "points": [[0, 0], [80, 80], [80, 0], [0, 80]]},
    # an open path
    dict(SQUARE_PATH, closed=False),
    # a flat sliver
    {"kind": "polygon", "id": "o", "points": [[0, 0], [80, 0], [80, 0], [0, 0]]},
])
def test_anything_but_an_axis_aligned_rectangle_is_left_alone(outline) -> None:
    assert rect_from_outline(outline) is None


def test_the_ir_keeps_its_ops_and_parses_and_records_what_was_rewritten() -> None:
    ir = _plate(SQUARE_PATH)
    out = canonical_rects(ir)
    assert out is not ir and out["entities"][0]["kind"] == "rect"
    assert out["ops"][0]["profile"] == "p1_outline" and out["features"] == ir["features"]
    assert out["metadata"]["outline_as_rect"] == ["p1_outline"]
    assert parse_sketch_ir(out).ir is not None
    assert ir["entities"][0]["kind"] == "path"                  # the input is not modified


def test_an_ir_with_no_rectangle_to_rewrite_is_returned_as_it_is() -> None:
    ir = _plate({"kind": "circle", "id": "c", "center": [0, 0], "radius": 40})
    assert canonical_rects(ir) is ir
