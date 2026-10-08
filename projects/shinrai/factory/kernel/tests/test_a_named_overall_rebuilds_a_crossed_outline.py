"""A self-crossing outline is rebuilt from an overall the model named, not only a dotted one.

MEASURED 2026-09-24 on 182-260302-NAM page 1, the 80 x 80 x 8 flange
`_repair_self_crossing_outline` was written for. The vision model traced the same loop
that visits (62, 40), (80, 40) and (62, 60.1) three times, and wrote the overall as
`{"id": "p1_w", "target": "p1_outline"}` / `p1_h` -- the axis in the dimension's NAME,
not its target -- so the rebuild found no W x H and the job shipped 0.0 with no solid.
Once it did rebuild, the corners took page 2's R3, the first radius in the joined text,
where page 1 says `R5 (all four corners)`.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import (
    _own_page_text,
    _repair_self_crossing_outline,
    repair_ir_from_verify,
)

#: The traced loop, as the joined document carried it (page-prefixed id).
_LOOP = [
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

_TEXT = (
    "[page 1]\n*   **Outer Dimensions:** 80 x 80 mm.\n*   **Corner Radius:** R5 (all four corners).\n"
    "\n\n[page 2]\nR3 x 4\n72 x 54\n"
)


def _joined(dims: list[dict]) -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "path", "id": "p1_outline", "start": [0.0, 0.0], "closed": True, "segments": _LOOP},
            {"kind": "rect", "id": "p2_plate", "corner": [100.0, 0.0], "width": 72.0, "height": 54.0},
        ],
        "dimensions": dims,
        "features": [
            {"kind": "hole", "id": "p1_h1", "center": [9.0, 9.0], "diameter": 8.0},
            {"kind": "hole", "id": "p1_h2", "center": [71.0, 71.0], "diameter": 8.0},
        ],
        "ops": [
            {"kind": "extrude", "profile": "p1_outline", "height": 8.0},
            {"kind": "extrude", "profile": "p2_plate", "height": 8.0},
        ],
        "metadata": {"keep_all_bodies": True},
    }


_NAMED = [
    {"type": "linear", "id": "p1_w", "value": 80.0, "target": "p1_outline", "source": "vlm"},
    {"type": "linear", "id": "p1_h", "value": 80.0, "target": "p1_outline", "source": "vlm"},
]


def _outline(out: dict) -> dict:
    return next(e for e in out["entities"] if e["id"] == "p1_outline")


def test_an_overall_named_in_the_id_rebuilds_the_outline() -> None:
    out = _repair_self_crossing_outline(_joined(_NAMED), _TEXT)
    assert out is not None
    assert out["metadata"]["outline_rebuilt_from_extent"] == ["p1_outline"]
    assert [e["id"] for e in out["entities"]] == ["p1_outline", "p2_plate"]


def test_the_corners_come_from_the_parts_own_page() -> None:
    out = _repair_self_crossing_outline(_joined(_NAMED), _TEXT)
    assert out["metadata"]["outline_rebuilt_corner_radius"] == {"p1_outline": 5.0}


def test_a_dimension_that_names_no_axis_is_not_an_overall() -> None:
    dims = [{"type": "linear", "id": "p1_d1", "value": 62.0, "target": "p1_outline", "source": "vlm"},
            {"type": "linear", "id": "p1_d3", "value": 40.0, "target": "p1_outline", "source": "vlm"}]
    assert _repair_self_crossing_outline(_joined(dims), _TEXT) is None


def test_a_dotted_overall_still_wins() -> None:
    dims = _NAMED + [
        {"type": "linear", "id": "ow", "value": 78.0, "target": "p1_outline.w", "source": "ocr_callout"},
        {"type": "linear", "id": "oh", "value": 78.0, "target": "p1_outline.h", "source": "ocr_callout"},
    ]
    out = _repair_self_crossing_outline(_joined(dims), _TEXT)
    xs = [s["to"][0] for s in _outline(out)["segments"]]
    assert max(xs) == 78.0


def test_the_repair_loop_now_builds_the_flange() -> None:
    out = repair_ir_from_verify(_joined(_NAMED), _TEXT)
    assert out["metadata"]["cad_j_repair"]["applied"][-1] == "self_crossing_outline"
    assert len([f for f in out["features"] if f["kind"] == "hole"]) == 2


def test_a_part_read_alone_gets_the_text_it_was_given() -> None:
    assert _own_page_text("outline", _TEXT) == _TEXT
    assert "R5" in _own_page_text("p1_outline", _TEXT) and "R3" not in _own_page_text("p1_outline", _TEXT)
    assert _own_page_text("p3_plate", _TEXT) == _TEXT
