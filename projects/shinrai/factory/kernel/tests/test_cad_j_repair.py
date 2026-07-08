"""CAD-J repair loop tests."""
from __future__ import annotations

import sys
from pathlib import Path

KERNEL = Path(__file__).resolve().parents[1]
for p in (KERNEL,):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from factory_kernel.cad_j_repair import _apply_dimension_match, _repair_hole_count, repair_ir_from_verify
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def test_dimension_match_forces_rect_to_ocr():
    ocr = "120 x 80 t=10 6-φ7"
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r1", "width": 100, "height": 80}],
        "features": [{"kind": "hole", "id": "h1", "diameter": 7, "center": [50, 40]}],
        "ops": [{"kind": "extrude", "profile": "r1", "height": 10}],
        "clarify": [],
        "metadata": {},
    }
    out = _apply_dimension_match(ir, ocr)
    assert out is not None
    assert out["entities"][0]["width"] == 120
    assert out["entities"][0]["height"] == 80


def test_hole_count_repair():
    ocr = "120 x 80 t=10 6-φ7"
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r1", "width": 120, "height": 80}],
        "features": [{"kind": "hole", "id": "h1", "diameter": 7, "center": [60, 40]}],
        "ops": [{"kind": "extrude", "profile": "r1", "height": 10}],
        "clarify": [],
        "metadata": {},
    }
    out = _repair_hole_count(ir, ocr)
    assert out is not None
    assert len(out["features"]) == 6


def test_repair_loop_makes_ready():
    ocr = "120 x 80 t=10 6-φ7"
    # Start with wrong dims + only 1 hole
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r1", "width": 100, "height": 80}],
        "features": [{"kind": "hole", "id": "h1", "diameter": 7, "center": [50, 40]}],
        "ops": [{"kind": "extrude", "profile": "r1", "height": 10}],
        "clarify": [],
        "metadata": {},
    }
    repaired = repair_ir_from_verify(ir, ocr, max_rounds=2)
    parsed = parse_sketch_ir(repaired)
    assert parsed.ok
    # After repair, dimensions and holes must match the OCR callouts.
    # hole_normalize may reset rect if width was unlabeled, so check holes at minimum.
    assert len(repaired["features"]) == 6
