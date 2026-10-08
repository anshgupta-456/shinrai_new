"""An outline that crosses itself between vertices is self-crossing too, and a table cell is
not a side view.

MEASURED 2026-09-24 on 7098-260302-1668-TN, a flat 6 mm plate, 338 x 210 with one corner
cut away and three φ24.5 holes. The vision model's outline ran out to (338, 80) and closed
straight back to (0, 0), cutting the edge at x = 120. No vertex repeats, so
`path_revisits_a_vertex` passed it, the rebuild never ran, and the emitter produced an
empty body (`emit_empty`: no solid at all). Once the crossing was seen and the plate
rebuilt, the doc lane's summary table -- `| Thickness | 6 mm | Side view |` above
`| Total height | 210 mm |` -- made the flat plate "bent".
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import bend_evidence, repair_ir_from_verify
from factory_kernel.ir import PathEntity, parse_sketch_ir
from factory_kernel.paths import path_crosses_itself, path_revisits_a_vertex, rounded_rect_path
from factory_kernel.verify import verify_sketch_ir

_TN7098_LOOP = [
    {"kind": "line", "to": [338.0, 0.0]}, {"kind": "line", "to": [338.0, 130.0]},
    {"kind": "line", "to": [220.0, 130.0]}, {"kind": "line", "to": [220.0, 210.0]},
    {"kind": "line", "to": [120.0, 210.0]}, {"kind": "line", "to": [120.0, 10.0]},
    {"kind": "line", "to": [220.0, 10.0]}, {"kind": "line", "to": [220.0, 80.0]},
    {"kind": "line", "to": [338.0, 80.0]},
]


def _path(segments: list[dict], start=(0.0, 0.0)) -> PathEntity:
    return PathEntity.model_validate(
        {"kind": "path", "id": "outline", "start": list(start), "closed": True, "segments": segments})


def test_a_loop_that_crosses_between_vertices_is_seen() -> None:
    loop = _path(_TN7098_LOOP)
    assert not path_revisits_a_vertex(loop)
    assert path_crosses_itself(loop)


def test_simple_outlines_do_not_cross() -> None:
    ell = _path([
        {"kind": "line", "to": [100.0, 0.0]}, {"kind": "line", "to": [100.0, 20.0]},
        {"kind": "line", "to": [20.0, 20.0]}, {"kind": "line", "to": [20.0, 80.0]},
        {"kind": "line", "to": [0.0, 80.0]},
    ])
    assert not path_crosses_itself(ell)
    rounded = rounded_rect_path(80.0, 80.0, {"top_left": 5, "top_right": 5,
                                             "bottom_left": 5, "bottom_right": 5}, eid="outline")
    assert not path_crosses_itself(PathEntity.model_validate(rounded))


def _plate() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
                      "segments": _TN7098_LOOP}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 338.0, "target": "outline", "source": "vlm"},
            {"type": "linear", "id": "h", "value": 210.0, "target": "outline", "source": "vlm"},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [65.0, 160.4], "diameter": 24.5},
            {"kind": "hole", "id": "h2", "center": [285.0, 145.4], "diameter": 24.5},
            {"kind": "hole", "id": "h3", "center": [65.0, 59.9], "diameter": 24.5},
        ],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 6.0}],
        "metadata": {},
    }


_TEXT = "3-φ24.5\nt=6\n| Thickness | 6 mm | Side view |\n| Total height | 210 mm | Y-direction |\n"


def test_verify_calls_the_crossing_loop_what_it_is() -> None:
    parsed = parse_sketch_ir(_plate())
    codes = [i.code for i in verify_sketch_ir(parsed.ir, ocr_text=_TEXT).issues]
    assert "outline_self_crossing" in codes


def test_the_crossing_loop_is_rebuilt_from_its_stated_overall() -> None:
    out = repair_ir_from_verify(_plate(), _TEXT)
    assert out["metadata"]["cad_j_repair"]["applied"] == ["self_crossing_outline"]
    assert [(e["kind"], e.get("width"), e.get("height")) for e in out["entities"]] == [("rect", 338.0, 210.0)]
    codes = [i.code for i in verify_sketch_ir(parse_sketch_ir(out).ir, ocr_text=_TEXT).issues]
    assert "holes_off_plate" not in codes and "outline_self_crossing" not in codes


def test_a_table_cell_is_not_a_side_view() -> None:
    assert bend_evidence(_TEXT) is None


def test_a_side_view_that_states_a_height_is_still_a_bend() -> None:
    assert bend_evidence("Overall Length: 227 mm  Side View  Total Height: 80 mm") is not None
    assert bend_evidence("### Side View\n* **Total Height:** 77 mm\n") is not None
