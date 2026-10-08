"""A body the splitter sets aside takes its dimensions with it, and the join says so.

MEASURED 2026-09-24 on 452-260702-100-KS-452 page 2: the reader returned three plates, the
splitter kept the two that touch and set aside a 650 x 20 body -- and left `plate2.w` /
`plate2.h` on the IR, so the joined document carried a hard `dimension_target_missing`
("read off the drawing and not in the solid") for a decision the pipeline had made on
purpose. The join also dropped the child's `multi_body_split` record, so nothing else
said a body had been set aside.
"""
from __future__ import annotations

from factory_kernel.multi_body import split_disjoint_bodies
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.standing_notes import standing_notes


def _page_two() -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "plate1", "corner": [0, 0], "width": 50.3, "height": 125.0},
            {"kind": "rect", "id": "plate3", "corner": [50.3, 0], "width": 69.7, "height": 128.2},
            {"kind": "rect", "id": "plate2", "corner": [300, 300], "width": 650.0, "height": 20.0},
        ],
        "dimensions": [
            {"type": "linear", "id": "w1", "value": 50.3, "target": "plate1.w", "source": "vlm"},
            {"type": "linear", "id": "w2", "value": 650.0, "target": "plate2.w", "source": "vlm"},
            {"type": "linear", "id": "h2", "value": 20.0, "target": "plate2.h", "source": "vlm"},
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "plate1", "height": 3.2},
            {"kind": "extrude", "profile": "plate3", "height": 3.2},
            {"kind": "extrude", "profile": "plate2", "height": 3.2},
        ],
        "metadata": {},
    }


def test_the_set_aside_bodys_dimensions_go_with_it() -> None:
    out, notes = split_disjoint_bodies(_page_two())
    assert [e["id"] for e in out["entities"]] == ["plate1", "plate3"]
    assert [d["target"] for d in out["dimensions"]] == ["plate1.w"]
    kept = out["metadata"]["multi_body_split"]["set_aside_dimensions"]
    assert [d["target"] for d in kept] == ["plate2.w", "plate2.h"]
    assert [n.code for n in notes] == ["multi_body_split"]


def test_the_join_keeps_the_record_and_the_note() -> None:
    child, _ = split_disjoint_bodies(_page_two())
    joined = combine_page_irs([(2, child)])
    assert joined["metadata"]["multi_body_split"]["set_aside"] == ["plate2"]
    assert "multi_body_split" in [n["code"] for n in standing_notes(joined)]
    assert not any(str(d.get("target", "")).endswith(("plate2.w", "plate2.h"))
                   for d in joined["dimensions"])
