"""When the join moves a part along x, the coordinates that locate its features move too.

MEASURED 2026-09-24 on 143-260302-5738-NGN: the join placed page 2's parts at x = 428 and
452.5, and every hole coordinate the reader had dimensioned (`h1.x = 7`) stayed in the
part's own frame -- verify compared 7 with 443 and raised `dimension_mismatch` three
times, and `resolve`, which writes a cut-out's `corner.x`, would have put a window back
on the first part.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.verify import build_tolerance_report


def _page(width: float, *, hole_x: float, window_x: float | None = None) -> dict:
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": 94.0}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": width, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "x1", "value": hole_x, "target": "h1.x", "source": "vlm"},
            {"type": "linear", "id": "y1", "value": 20.0, "target": "h1.y", "source": "vlm"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [hole_x, 20.0], "diameter": 4.5}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0}],
        "metadata": {},
    }
    if window_x is not None:
        ir["features"].append({"kind": "rect_cutout", "id": "win", "corner": [window_x, 40.0],
                               "width": 10.0, "height": 10.0})
        ir["dimensions"].append(
            {"type": "linear", "id": "wx", "value": window_x, "target": "win.corner.x", "source": "vlm"})
    return ir


def _joined() -> dict:
    return combine_page_irs([(1, _page(400.0, hole_x=50.0)), (2, _page(30.0, hole_x=7.0, window_x=12.0))])


def _dim(joined: dict, did: str) -> float:
    return next(d["value"] for d in joined["dimensions"] if d["id"] == did)


def test_the_hole_coordinate_moves_with_its_part() -> None:
    joined = _joined()
    hole = next(f for f in joined["features"] if f["id"] == "p2_h1")
    assert _dim(joined, "p2_x1") == hole["center"][0]
    assert _dim(joined, "p1_x1") == 50.0                     # the first part did not move


def test_a_length_and_a_y_coordinate_do_not_move() -> None:
    joined = _joined()
    assert _dim(joined, "p2_w") == 30.0
    assert _dim(joined, "p2_y1") == 20.0


def test_the_window_stays_on_its_own_part() -> None:
    joined = _joined()
    window = next(f for f in joined["features"] if f["id"] == "p2_win")
    assert _dim(joined, "p2_wx") == window["corner"][0]
    assert window["corner"][0] > 400.0


def test_the_joined_document_verifies_its_coordinates() -> None:
    parsed = parse_sketch_ir(_joined())
    bad = [r["id"] for r in build_tolerance_report(parsed.ir)
           if not r.get("ok") and r.get("target", "").endswith((".x", "corner.x"))]
    assert bad == []
