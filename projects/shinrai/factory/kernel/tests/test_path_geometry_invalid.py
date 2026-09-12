"""An impossible arc must reach the operator as a worklist item, not as a traceback.

MEASURED 2026-09-09, easy_drawing_1 on the Phase-0 box, once the OCR lane was repaired
and the drawing could actually be read. The pipeline got as far as `dimension_assignment`
with both pages read at confidence 1.0, and then died:

    factory_kernel.paths.PathGeometryError: arc radius 5.0 cannot span a chord of 40.0000
      paths.py:57 arc_centre <- path_points <- resolve.py:642
      <- tolerance.py:58 build_tolerance_report <- verify.py:472 <- factory_pipeline.py:262

`status` came back `failed` with an EMPTY clarify list, so the operator was told nothing
about a drawing the pipeline had otherwise understood. Refusing the arc is right — an arc
grown to fit is a fillet the drawing never called for — but the refusal has to be an
answer, not an exception.
"""
from __future__ import annotations

import pytest

from factory_kernel.clarify_policy import blocks_geometry, is_hard
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import PathGeometryError, path_geometry_problem
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _arc_ir(radius: float, chord: float = 40.0) -> dict:
    """A closed profile whose top edge is a single arc of ``radius`` across ``chord``."""
    return {
        "units": "mm",
        "entities": [{
            "kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
            "segments": [
                {"kind": "line", "to": [chord, 0.0]},
                {"kind": "line", "to": [chord, 10.0]},
                {"kind": "arc", "to": [0.0, 10.0], "radius": radius, "sweep": "ccw"},
                {"kind": "line", "to": [0.0, 0.0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 3.0, "op": "add"}],
    }


def _ir_obj(ir_dict: dict):
    """`verify_sketch_ir` reads `ir.ops` before it parses, so it wants the object."""
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    return parsed.ir


def _path_of(ir_dict: dict):
    return _ir_obj(ir_dict).entities[0]


def test_the_measured_case_is_reported() -> None:
    """r=5.0 across a 40 mm chord — the exact easy_drawing_1 numbers."""
    problem = path_geometry_problem(_path_of(_arc_ir(5.0)))
    assert problem is not None
    assert "5.0" in problem and "40.0" in problem


def test_an_arc_that_can_span_its_chord_is_not_reported() -> None:
    """Half the chord is the floor, and a radius above it is ordinary geometry."""
    assert path_geometry_problem(_path_of(_arc_ir(25.0))) is None


def test_the_crash_this_guard_prevents_is_real() -> None:
    """Mutation proof: the STRICT flattener still raises, so the guard still guards.

    Since 2026-09-12 the geometric consumers -- resolve, the tolerance table, the spec
    text, the STEP source -- take the chord for an arc that describes no circle (an
    80 x 80 flange reached the API with a flagged model and then died in the spec
    text). The strict question is where the flag comes from; if `path_points` ever
    stops raising, `path_geometry_problem` answers None for every arc and the guard has
    become decorative.
    """
    from factory_kernel.paths import path_points

    parsed = parse_sketch_ir(_arc_ir(5.0))
    assert parsed.ir is not None
    with pytest.raises(PathGeometryError):
        path_points(parsed.ir.entities[0])
    # ...and the table, which used to be the crash site, now answers.
    assert build_tolerance_report(parsed.ir) is not None


def test_verify_answers_instead_of_raising() -> None:
    report = verify_sketch_ir(_ir_obj(_arc_ir(5.0)))
    assert report.ok is False
    codes = [i.code for i in report.issues]
    assert "path_geometry_invalid" in codes
    issue = next(i for i in report.issues if i.code == "path_geometry_invalid")
    # The operator gets the offending entity and the numbers, in both languages.
    assert "outline" in issue.message_en and "outline" in issue.message_ja
    assert issue.severity == "error"


def test_a_readable_arc_does_not_trip_the_guard() -> None:
    """The guard must not fire on geometry that resolves — otherwise it blocks everything."""
    codes = [i.code for i in verify_sketch_ir(_ir_obj(_arc_ir(25.0))).issues]
    assert "path_geometry_invalid" not in codes


def test_policy_is_hard_but_no_longer_refuses_the_build() -> None:
    """Hard, yes. Unbuildable, no — not since `arc_to_chord`.

    This asserted `blocks_geometry` was True when the code shipped, on the reasoning
    that resolve() cannot flatten such a path so every emitter would raise anyway. The
    repair changed that: it replaces the impossible segment with its own chord and the
    part builds. Refusing up front pre-empts the repair and costs the whole sheet —
    easy_drawing_1, an 80 x 80 x 8 flange, returned NO-CAD over one bad segment.

    If the path truly cannot be built the emitter still raises and `emit_failed` says so.
    That is the honest order: try, then refuse on what actually happened.
    """
    assert is_hard("path_geometry_invalid")
    assert blocks_geometry(["path_geometry_invalid"]) is False
    # The real refusal is still there, downstream, where it can be earned.
    assert blocks_geometry(["emit_failed"]) is True
