"""A width the model named in the dimension's id is checked against the outline it traced.

MEASURED 2026-09-25 on 432-260624-3030-HX (full-corpus sweep): a 90-wide SS400 16t part with
an R30 top and a Ø25 hole. The model wrote `{"id": "w", "value": 90, "target": "outline"}`
and traced an outline 52.6 wide; the Ø25 fell on the traced edge, was never cut, and the
job went `quote_ready` at 0.9. The bare target resolved to the extrude height, the extrude
row (also `outline`, matching) marked the width row a conflicting label, and the family
("disk", from R30 / φ25) would have made the mismatch a warning anyway.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir

_TEXT = "SS400 16t R30 φ25 40 90 数量 2\n"


def _tombstone(stated_w: float) -> dict:
    return {
        "units": "mm",
        "entities": [
            {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True, "segments": [
                {"kind": "line", "to": [45.0, 0.0]},
                {"kind": "arc", "to": [45.0, 40.0], "radius": 30.0, "sweep": "ccw", "large": False},
                {"kind": "line", "to": [0.0, 40.0]},
            ]},
            {"kind": "circle", "id": "hole", "center": [22.5, 40.0], "diameter": 25.0},
        ],
        "dimensions": [
            {"type": "linear", "id": "w", "value": stated_w, "target": "outline", "source": "vlm"},
            {"type": "linear", "id": "h", "value": 40.0, "target": "outline", "source": "vlm"},
            {"type": "diameter", "id": "d1", "value": 25.0, "target": "hole", "source": "vlm"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 16.0}],
    }


def test_the_named_width_is_compared_as_the_width() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(parse_sketch_ir(_tombstone(90.0)).ir)}
    assert rows["w"]["target"] == "outline.w" and rows["w"]["ok"] is False
    assert rows["h"]["target"] == "outline.h" and rows["h"]["ok"] is True


def test_a_width_the_outline_contradicts_blocks_the_job() -> None:
    rep = verify_sketch_ir(parse_sketch_ir(_tombstone(90.0)).ir, ocr_text=_TEXT)
    mismatch = [i for i in rep.issues if i.code == "dimension_mismatch"]
    assert mismatch and mismatch[0].severity == "error"
    assert not rep.ok


def test_a_width_the_outline_agrees_with_passes() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(parse_sketch_ir(_tombstone(52.64)).ir)}
    assert rows["w"]["ok"] is True
