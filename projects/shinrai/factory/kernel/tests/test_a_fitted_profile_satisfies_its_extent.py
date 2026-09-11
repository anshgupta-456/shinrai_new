"""A dimension the profile already measures was not thrown away.

`resolve` applies `<id>.w` / `<id>.h` only to a rectangle: scaling a path to fit a
number would deform its arcs, so it deliberately does not try. The verifier then
reported every such dimension as "not applied -- check the profile is the shape it
should be", at error severity.

That is right for a path carrying its own geometry and wrong for a MEASURED PROFILE,
which is fitted onto the extent that was read: `plate.w = 38` on that polygon is the
number the polygon was built from. MEASURED 2026-09-11 on the HX blank -- a six-corner
profile whose bounding box was exactly the sheet's stated size, and whose operator was
sent to check a shape that already matched.

What the gate reports is DISAGREEMENT. Inapplicability is not disagreement.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir

# An L, fitted to 300 x 120 -- its bounding box measures exactly that.
L_POINTS = [[0.0, 0.0], [300.0, 0.0], [300.0, 40.0],
            [120.0, 40.0], [120.0, 120.0], [0.0, 120.0]]


def _ir(points, w, h):
    data = {
        "schema_version": 2,
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "polygon", "id": "plate", "points": points}],
        "dimensions": [
            {"type": "linear", "id": "ocr_w", "value": w, "target": "plate.w",
             "source": "ocr_callout"},
            {"type": "linear", "id": "ocr_h", "value": h, "target": "plate.h",
             "source": "ocr_callout"},
        ],
        "features": [],
        "ops": [],
    }
    parsed = parse_sketch_ir(data)
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _codes(ir, text="300 x 120"):
    return [i.code for i in verify_sketch_ir(ir, ocr_text=text).issues]


def test_a_profile_fitted_to_the_read_extent_is_not_reported() -> None:
    assert "dimension_target_not_a_rect" not in _codes(_ir(L_POINTS, 300.0, 120.0))


def test_a_profile_that_really_disagrees_is_still_reported() -> None:
    """The gate keeps the failure it exists for: a number the shape does not measure."""
    codes = _codes(_ir(L_POINTS, 70.0, 150.0), text="70 x 150")
    assert "dimension_target_not_a_rect" in codes, codes


def test_one_axis_agreeing_does_not_excuse_the_other() -> None:
    codes = _codes(_ir(L_POINTS, 300.0, 150.0), text="300 x 150")
    assert "dimension_target_not_a_rect" in codes, codes


def test_the_check_is_shape_blind() -> None:
    """Any profile whose box measures the number passes; the shape is never consulted."""
    shapes = {
        "T": [[90.0, 0.0], [210.0, 0.0], [210.0, 80.0], [300.0, 80.0],
              [300.0, 120.0], [0.0, 120.0], [0.0, 80.0], [90.0, 80.0]],
        "trapezoid": [[0.0, 0.0], [300.0, 0.0], [240.0, 120.0], [60.0, 120.0]],
        "two_notches": [[0.0, 0.0], [90.0, 0.0], [90.0, 30.0], [210.0, 30.0],
                        [210.0, 0.0], [300.0, 0.0], [300.0, 120.0], [0.0, 120.0]],
    }
    for name, points in shapes.items():
        assert "dimension_target_not_a_rect" not in _codes(_ir(points, 300.0, 120.0)), name
