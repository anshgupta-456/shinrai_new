"""A boundary that visits the same point twice is not a boundary.

MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange (4-M8 on P.C.D85, 4-M5, Ø12 centre,
R5 corners). The vision lane emitted an eleven-segment loop in which (62, 40), (80, 40)
and (62, 60.1) each appear three times -- a notch traced back and forth -- and its arcs
could not exist either. The job carried `path_geometry_invalid` and a score of 0.00
through two runs, and the shape the operator was shown is not on the sheet.

The repair chain answers it in two steps, neither of which invents anything: the
impossible arcs become their chords, and a boundary that still crosses itself is
replaced by the rectangle its OWN dimensions state. `outline_rebuilt` stays on the job,
because the corner radii and any real notch are not in that rectangle.

A legitimate profile -- an L, a T, a bracket -- never revisits a vertex, and these
tests hold that: the rule is about self-crossing, never about how many corners a part
is allowed to have.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import repair_ir_from_verify
from factory_kernel.clarify_policy import blocks_geometry, is_blocking
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import path_revisits_a_vertex
from factory_kernel.verify import verify_sketch_ir

THE_LOOP = [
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
THE_L = [
    {"kind": "line", "to": [80.0, 0.0]},
    {"kind": "line", "to": [80.0, 30.0]},
    {"kind": "line", "to": [30.0, 30.0]},
    {"kind": "line", "to": [30.0, 80.0]},
    {"kind": "line", "to": [0.0, 80.0]},
    {"kind": "line", "to": [0.0, 0.0]},
]
OCR = "80 80 R5 t8 SUS304 4-M8 P.C.D85 4-M5 φ12"


def _ir(segments, *, w=80.0, h=80.0):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [
            {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
             "segments": segments},
            {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
        ],
        "features": [{"kind": "hole", "id": "h%d" % i, "center": [10.0 + 20.0 * i, 40.0],
                      "diameter": 8.0} for i in range(4)],
        "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "outline.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "outline.h", "source": "vlm"},
            {"type": "linear", "id": "t", "value": 8.0, "target": "outline.t", "source": "vlm"},
        ],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
    }


def _path(ir_dict):
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None, parsed.errors
    return next(e for e in parsed.ir.entities if e.id == "outline")


# ── the reader ─────────────────────────────────────────────────────────────────────

def test_the_measured_loop_revisits_its_vertices() -> None:
    assert path_revisits_a_vertex(_path(_ir(THE_LOOP))) is True


def test_an_l_profile_does_not() -> None:
    assert path_revisits_a_vertex(_path(_ir(THE_L))) is False


def test_a_closing_point_is_not_a_revisit() -> None:
    closed = [{"kind": "line", "to": [80.0, 0.0]}, {"kind": "line", "to": [80.0, 80.0]},
              {"kind": "line", "to": [0.0, 80.0]}, {"kind": "line", "to": [0.0, 0.0]}]
    assert path_revisits_a_vertex(_path(_ir(closed))) is False


# ── the repair ─────────────────────────────────────────────────────────────────────

def test_the_flange_is_rebuilt_from_the_extent_it_states() -> None:
    before = parse_sketch_ir(_ir(THE_LOOP))
    r0 = verify_sketch_ir(before.ir, ocr_text=OCR)
    assert "path_geometry_invalid" in [i.code for i in r0.issues]

    out = repair_ir_from_verify(_ir(THE_LOOP), OCR)
    after = parse_sketch_ir(out)
    assert after.ir is not None, after.errors
    rect = next(e for e in after.ir.entities if e.id == "outline")
    assert type(rect).__name__ == "RectEntity"
    assert (rect.width, rect.height) == (80.0, 80.0)
    assert (out.get("metadata") or {}).get("outline_rebuilt_from_extent") == ["outline"]

    r1 = verify_sketch_ir(after.ir, ocr_text=OCR)
    assert r1.score > r0.score
    assert "path_geometry_invalid" not in [i.code for i in r1.issues]


def test_the_rebuild_is_declared_and_is_not_quote_ready() -> None:
    out = repair_ir_from_verify(_ir(THE_LOOP), OCR)
    codes = [c.get("code") for c in out.get("clarify") or []]
    assert "outline_rebuilt" in codes
    assert is_blocking(codes) is True            # reviewable, never quote-ready
    assert blocks_geometry(codes) is False       # ...and the solid is still built


def test_an_l_profile_is_never_flattened_into_its_box() -> None:
    """The rule is about self-crossing, not about how complex a part may be."""
    out = repair_ir_from_verify(_ir(THE_L), "80 80 t8 4-M8")
    parsed = parse_sketch_ir(out)
    outline = next(e for e in parsed.ir.entities if e.id == "outline")
    assert type(outline).__name__ == "PathEntity"
    assert "outline_rebuilt_from_extent" not in (out.get("metadata") or {})


def test_without_a_stated_extent_nothing_is_invented() -> None:
    """No W x H on the outline: the crossing loop stands, flagged, rather than becoming
    a rectangle of a size nobody read."""
    ir = _ir(THE_LOOP)
    ir["dimensions"] = [d for d in ir["dimensions"] if d["target"] not in ("outline.w", "outline.h")]
    out = repair_ir_from_verify(ir, OCR)
    parsed = parse_sketch_ir(out)
    outline = next(e for e in parsed.ir.entities if e.id == "outline")
    assert type(outline).__name__ == "PathEntity"
