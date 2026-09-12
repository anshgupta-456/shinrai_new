"""An arc that describes no circle is flagged, chorded, and built -- never a crash.

MEASURED 2026-09-12 on an 80 x 80 flange (SUS304 t8, R5 corners). The vision lane
emitted this exact outline: a notched loop whose R5 arcs span 40 mm and 18 mm chords.
The verifier flagged it (`path_geometry_invalid`, hard); the `arc_to_chord` repair was
not accepted; and then the API rendered the spec text, which calls `resolve()`, which
flattens the path, which raised -- `pipeline_failed: arc radius 5.0 cannot span a chord
of 40.0000`. The operator got FAILED and no geometry for a part that had a model, a
verify report and a clarify list.

Two questions, two answers. The STRICT one -- "is this arc possible?" -- still says no,
and that is where the flag on the job comes from. The GEOMETRIC ones -- resolve, extent,
spec text, the STEP source -- take the chord, the one substitution that invents
nothing, and the job is emitted under review.
"""
from __future__ import annotations

import pytest

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import (
    PathGeometryError,
    path_extent,
    path_geometry_problem,
    path_points,
)
from factory_kernel.resolve import resolve
from factory_kernel.spec_text import build_spec_text
from factory_kernel.verify import verify_sketch_ir

# The outline as the vision lane wrote it, verbatim.
SEGMENTS = [
    {"kind": "line", "to": [80.0, 0.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "line", "to": [62.0, 60.1]},
    {"kind": "arc", "to": [80.0, 60.1], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 80.0]},
    {"kind": "arc", "to": [62.0, 80.0], "radius": 5.0, "sweep": "ccw", "large": False},
    {"kind": "line", "to": [62.0, 60.1]},
    {"kind": "line", "to": [62.0, 40.0]},
    {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "cw", "large": False},
    {"kind": "line", "to": [80.0, 0.0]},
]


def _ir():
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [
            {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
             "segments": SEGMENTS},
            {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
        ],
        "features": [],
        "dimensions": [{"type": "linear", "id": "w", "value": 80.0, "target": "outline.w",
                        "source": "vlm"}],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _path(ir):
    return next(e for e in ir.entities if e.id == "outline")


def test_the_strict_question_still_says_no() -> None:
    path = _path(_ir())
    problem = path_geometry_problem(path)
    assert problem and "cannot span a chord" in problem, problem
    with pytest.raises(PathGeometryError):
        path_points(path)


def test_the_geometric_answers_take_the_chord() -> None:
    path = _path(_ir())
    pts = path_points(path, on_impossible="chord")
    assert (80.0, 40.0) in pts and len(pts) >= 11
    assert path_extent(path) == (0.0, 0.0, 80.0, 80.0)


def test_the_model_resolves() -> None:
    model = resolve(_ir())
    outline = next(p for p in model.paths if p.id == "outline")
    assert len(outline.points) >= 11
    assert model.extrude_height == 8.0


def test_the_verifier_still_flags_it() -> None:
    report = verify_sketch_ir(_ir(), ocr_text="80 80 R5 t8 SUS304")
    codes = {i.code: i.severity for i in report.issues}
    assert codes.get("path_geometry_invalid") == "error", codes


def test_the_spec_text_and_the_step_source_are_written() -> None:
    ir = _ir()
    spec = build_spec_text(ir)
    assert spec["text"] and "80" in spec["text"]
    src = emit_cadquery(ir)
    # every one of the four arcs is impossible here, so none survives as an arc
    assert "threePointArc" not in src
    assert src.count(".lineTo(") >= len(SEGMENTS)


def test_a_possible_arc_is_still_an_arc() -> None:
    """The chord is for arcs that cannot exist; a real R5 corner keeps its circle."""
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "path", "id": "outline", "start": [5.0, 0.0], "closed": True,
                      "segments": [
                          {"kind": "line", "to": [75.0, 0.0]},
                          {"kind": "arc", "to": [80.0, 5.0], "radius": 5.0, "sweep": "ccw"},
                          {"kind": "line", "to": [80.0, 80.0]},
                          {"kind": "line", "to": [0.0, 80.0]},
                          {"kind": "line", "to": [0.0, 5.0]},
                          {"kind": "arc", "to": [5.0, 0.0], "radius": 5.0, "sweep": "ccw"},
                      ]}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
    })
    assert parsed.ir is not None, parsed.errors
    assert path_geometry_problem(_path(parsed.ir)) is None
    assert emit_cadquery(parsed.ir).count("threePointArc") == 2
