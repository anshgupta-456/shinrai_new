"""A hole-position callout that matches its hole is not a mismatch.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

FOUND ON THE FIRST HEAD RE-SCORE (2026-09-04). Once the resolver put the right plate on
`complex_drawing_1` (495 x 660), the job STILL ended `needs_clarify` on
`dimension_mismatch: 10 dimension(s) do not match resolved geometry` — and the IR has
exactly ten hole-centre dimensions (`x1..y5 -> hN.center.x / .y`), every one of which
equals its hole's centre. `tolerance._resolved_value` resolves dotted targets only as
`<rect>.w/.h/.t`; `h1.center.x` finds no rect called `h1`, returns None, the row is
`unresolved`, and `_hard_dim_row` counts it. Ten correct callouts, ten hard mismatches,
NO-CAD — on every drawing whose vision lane binds hole positions, by construction.

That is the front-most blocker now, and it is a verify defect, not an extraction one.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _plate_with_holes() -> dict:
    """complex_drawing_1's shape, reduced: a plate, two holes, the callouts that place
    them — all consistent with the features."""
    return {
        "units": "mm",
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 495.0, "height": 660.0}
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [180.0, 107.0], "diameter": 8.0},
            {"kind": "hole", "id": "h2", "center": [315.0, 265.0], "diameter": 10.0},
        ],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 495.0, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": 660.0, "target": "plate.h", "source": "vlm"},
            {"type": "linear", "id": "x1", "value": 180.0, "target": "h1.center.x", "source": "vlm"},
            {"type": "linear", "id": "y1", "value": 107.0, "target": "h1.center.y", "source": "vlm"},
            {"type": "linear", "id": "x2", "value": 315.0, "target": "h2.center.x", "source": "vlm"},
            {"type": "linear", "id": "y2", "value": 265.0, "target": "h2.center.y", "source": "vlm"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    }


def _ir(data: dict):
    parsed = parse_sketch_ir(data)
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def test_a_hole_centre_callout_resolves_against_its_hole() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(_ir(_plate_with_holes()))}
    for dim_id, expected in (("x1", 180.0), ("y1", 107.0), ("x2", 315.0), ("y2", 265.0)):
        assert rows[dim_id]["resolved"] == expected, dim_id
        assert rows[dim_id]["ok"] is True, rows[dim_id]
        assert rows[dim_id]["note"] == "match", rows[dim_id]


def test_consistent_hole_centres_are_not_a_dimension_mismatch() -> None:
    report = verify_sketch_ir(_ir(_plate_with_holes()), ocr_text="495 x 660 t6")
    assert not any(i.code == "dimension_mismatch" for i in report.issues), [
        (i.code, i.message_en) for i in report.issues
    ]


def test_a_hole_centre_callout_that_disagrees_with_its_hole_is_still_caught() -> None:
    """The fix must resolve the target, not wave it through: a callout placing h1 at
    x=400 when the feature sits at 180 is a real mismatch and must stay one."""
    data = _plate_with_holes()
    data["dimensions"][2]["value"] = 400.0  # x1 -> h1.center.x
    rows = {r["id"]: r for r in build_tolerance_report(_ir(data))}
    assert rows["x1"]["resolved"] == 180.0
    assert rows["x1"]["ok"] is False
    assert rows["x1"]["note"] == "mismatch"
    report = verify_sketch_ir(_ir(data), ocr_text="495 x 660 t6")
    assert any(i.code == "dimension_mismatch" for i in report.issues)


def test_a_callout_for_a_hole_that_does_not_exist_stays_unresolved() -> None:
    data = _plate_with_holes()
    data["dimensions"].append(
        {"type": "linear", "id": "x9", "value": 50.0, "target": "h9.center.x", "source": "vlm"}
    )
    rows = {r["id"]: r for r in build_tolerance_report(_ir(data))}
    assert rows["x9"]["resolved"] is None
    assert rows["x9"]["ok"] is False
