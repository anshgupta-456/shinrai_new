"""A dimension that resolves to nothing is one fact, and gets reported once.

MEASURED 2026-09-13 across the ten-drawing corpus. `_dimensioned_but_unmodelled` counts
"dimensions whose target names no entity or feature" as features the reader saw and did
not place, and it was counting two things that are not that:

  * `ocr_thickness -> thickness` on EIGHT of the ten drawings, and `t -> thickness` on
    the ninth. A sheet states its thickness against a name no shape carries; `resolve`
    applies it from there. It is a fully bound number, and it was being read as a
    missing hole. On 596-260702-3147-BIN that one phantom was the difference between
    "3 modelled" and "~5 expected", and the job was blocked for it.
  * `d1 -> "h1,h2"` on 225-260702-100-KS -- a pitch, naming BOTH holes it spans. Both
    exist; the joined string does not.

The same over-count then arrived a second time as `dimension_mismatch`, whose wording --
"N dimension(s) do not match resolved geometry" -- describes a number that disagrees,
and these are numbers with nothing to disagree with. `_dimensioned_but_unmodelled`'s own
docstring makes exactly that complaint. Counting it in both places also gated on the
wrong one: the feature gate deliberately allows one unplaced feature of slack, and a
hard mismatch silently overrode that.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import names_the_sheet
from factory_kernel.verify import _dimensioned_but_unmodelled, verify_sketch_ir

PLATE = {
    "units": "mm",
    "view": "front",
    "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 40.0,
                  "height": 50.0}],
    "features": [
        {"kind": "hole", "id": "h1", "center": [10.0, 10.0], "diameter": 5.0},
        {"kind": "hole", "id": "h2", "center": [30.0, 10.0], "diameter": 5.0},
    ],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0}],
}


def _ir(dims):
    return parse_sketch_ir({**PLATE, "dimensions": dims}).ir


def test_the_sheet_targets_are_named_in_one_place() -> None:
    for target in ("thickness", "t", "depth", "extrude", "height", "plate.t", "THICKNESS"):
        assert names_the_sheet(target), target
    for target in ("plate.w", "h1", "outline", "h4", ""):
        assert not names_the_sheet(target), target


def test_a_stated_thickness_is_not_a_missing_hole() -> None:
    dims = [{"type": "linear", "id": "ocr_thickness", "value": 3.0, "target": "thickness"}]
    assert _dimensioned_but_unmodelled(_ir(dims)) == 0


def test_a_pitch_naming_both_its_holes_is_not_a_missing_hole() -> None:
    dims = [{"type": "linear", "id": "d1", "value": 20.0, "target": "h1,h2"}]
    assert _dimensioned_but_unmodelled(_ir(dims)) == 0


def test_a_pitch_naming_a_hole_that_is_absent_still_counts() -> None:
    dims = [{"type": "linear", "id": "d1", "value": 20.0, "target": "h1,h9"}]
    assert _dimensioned_but_unmodelled(_ir(dims)) == 1


def test_a_real_phantom_feature_still_counts() -> None:
    dims = [{"type": "linear", "id": "y4", "value": 4.5, "target": "h4"}]
    assert _dimensioned_but_unmodelled(_ir(dims)) == 1


def test_a_phantom_feature_is_not_also_a_dimension_mismatch() -> None:
    """One unplaced feature is inside the feature gate's own slack. Reporting it as a
    hard mismatch here overrode that decision from the side."""
    dims = [
        {"type": "linear", "id": "ocr_thickness", "value": 3.0, "target": "thickness"},
        {"type": "linear", "id": "y4", "value": 4.5, "target": "h4"},
    ]
    codes = {i.code for i in verify_sketch_ir(_ir(dims), ocr_text="").issues}
    assert "dimension_mismatch" not in codes, codes
    assert "feature_count_underfit" not in codes, codes


def test_a_number_that_genuinely_disagrees_is_still_a_mismatch() -> None:
    """The gate keeps its teeth.

    A dimension can never disagree with a target it can resolve AND apply -- `resolve`
    simply applies it, so asking for `plate.w = 260` on a 38 mm plate returns a 260 mm
    plate. The real disagreement is a number that resolves and CANNOT be applied: a
    path's span is measurable, and scaling a path would deform its arcs, so the reader
    is told rather than obeyed. That is 596-260702-3147-BIN before its outline was
    re-seated, and it still has to be reported.
    """
    strip = {
        "units": "mm",
        "view": "front",
        "entities": [{
            "kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
            "segments": [
                {"kind": "line", "to": [9.0, 0.0]},
                {"kind": "line", "to": [9.0, 30.0]},
                {"kind": "arc", "to": [0.0, 30.0], "radius": 4.5, "sweep": "ccw"},
                {"kind": "line", "to": [0.0, 0.0]},
            ],
        }],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 9.0, "target": "outline.w"},
            {"type": "linear", "id": "h", "value": 30.0, "target": "outline.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 2.0}],
    }
    report = verify_sketch_ir(parse_sketch_ir(strip).ir, ocr_text="")
    assert "dimension_mismatch" in {i.code for i in report.issues}, report.issues
