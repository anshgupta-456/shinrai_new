"""An impossible arc costs one corner, not the whole part.

MEASURED 2026-09-10, easy_drawing_1. The sheet is an 80 x 80 x 8 flange. One path segment
claimed R5 across a 40 mm chord -- no circle under half the chord can span it -- and
`path_points` refused it, correctly: an arc grown to fit is a fillet the drawing never
called for. But refusing the segment refused the PART, and the operator got NO-CAD for a
drawing the pipeline had otherwise read.

ALWAYS EMIT, NEVER CLAIM. The chord is the one substitution that adds nothing -- the
shortest path between the endpoints the reader already gave -- so the corner comes out
square instead of rounded and no material is invented. The blocker stays on the job.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_impossible_arc_to_chord
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import path_geometry_problem


def _ir(radius: float, chord: float = 40.0) -> dict:
    return {
        "units": "mm",
        "entities": [{
            "kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
            "segments": [
                {"kind": "line", "to": [chord, 0.0]},
                {"kind": "arc", "to": [chord, 20.0], "radius": radius, "sweep": "ccw"},
                {"kind": "line", "to": [0.0, 20.0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0, "op": "add"}],
    }


def test_the_measured_case_becomes_buildable() -> None:
    """R5 across a 40 mm chord: refused before, a line now."""
    bad = _ir(5.0, chord=40.0)
    # The arc really is impossible as written.
    parsed = parse_sketch_ir(bad)
    assert parsed.ir is not None
    assert path_geometry_problem(parsed.ir.entities[0]) is not None

    out = _repair_impossible_arc_to_chord(bad, "")
    assert out is not None
    fixed = parse_sketch_ir(out)
    assert fixed.ir is not None
    assert path_geometry_problem(fixed.ir.entities[0]) is None


def test_the_endpoints_are_untouched_so_no_material_is_invented() -> None:
    out = _repair_impossible_arc_to_chord(_ir(5.0), "")
    seg = out["entities"][0]["segments"][1]
    assert seg["kind"] == "line"
    assert seg["to"] == [40.0, 20.0]          # exactly where the arc was going
    assert "radius" not in seg and "sweep" not in seg


def test_a_possible_arc_is_left_alone() -> None:
    """The repair must not straighten curves the drawing really does call for."""
    assert _repair_impossible_arc_to_chord(_ir(25.0), "") is None


def test_it_says_what_it_touched() -> None:
    out = _repair_impossible_arc_to_chord(_ir(5.0), "")
    assert out["metadata"]["arc_chord_repair"] == ["outline"]


def test_it_is_registered_and_gated_on_the_code() -> None:
    """Wired into the repair loop, and only run when verify asked for it."""
    import inspect

    from factory_kernel import cad_j_repair as m

    assert any(n == "arc_to_chord" for n, _ in m._REPAIR_OPERATORS)
    src = inspect.getsource(m.repair_ir_from_verify)
    assert 'name == "arc_to_chord" and ("path_geometry_invalid" not in codes)' in src


def test_a_path_with_no_arcs_is_a_no_op() -> None:
    flat = {
        "units": "mm",
        "entities": [{
            "kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
            "segments": [
                {"kind": "line", "to": [10.0, 0.0]},
                {"kind": "line", "to": [10.0, 10.0]},
                {"kind": "line", "to": [0.0, 10.0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 2.0, "op": "add"}],
    }
    assert _repair_impossible_arc_to_chord(flat, "") is None


def test_the_repair_loop_can_actually_be_REACHED_for_this_code() -> None:
    """Registering an operator is not the same as being able to run it.

    MEASURED 2026-09-10: arc_to_chord was in _REPAIR_OPERATORS and correctly gated on
    path_geometry_invalid inside the loop, and still never ran once — the loop's only
    entry point in factory_pipeline demanded `bend_geometry`, which easy_drawing_1 does
    not have. The job shipped NO-CAD with `cad_j_repair: None` on its metadata, proving
    the loop was never entered at all.
    """
    import io as _io
    from pathlib import Path

    pipeline = Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py"
    src = _io.open(pipeline, encoding="utf-8").read()
    # The set moved to module scope on 2026-09-12, when the SECOND instance of this same
    # miss was measured: the degraded-VLM and OCR-fallback branches return through
    # `finalize_verified` and never reach the Mechanical Review stage, so an 80 x 80
    # flange whose VLM lane failed could not be repaired at all. One set, two entry
    # points -- the review stage and the shared tail -- and this test holds both.
    assert '"bend_geometry", "path_geometry_invalid"' in src
    assert "_REPAIRABLE = REPAIRABLE_CODES" in src
    assert "any(i.code in _REPAIRABLE for i in report.issues)" in src
    assert "def repair_unbuildable_geometry(" in src
    assert "repaired = repair_unbuildable_geometry(" in src
    # The old bend-only gate must not come back.
    assert 'any(i.code == "bend_geometry" for i in report.issues)' not in src
