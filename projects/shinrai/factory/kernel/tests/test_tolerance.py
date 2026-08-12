"""Tolerance report tests."""
from __future__ import annotations

import json
from pathlib import Path

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report

FIXTURES = Path(__file__).parent / "fixtures"


def test_plate_with_hole_tolerance_matches():
    raw = json.loads((FIXTURES / "plate_with_hole.json").read_text(encoding="utf-8"))
    result = parse_sketch_ir(raw)
    assert result.ok and result.ir is not None

    rows = build_tolerance_report(result.ir)
    by_id = {r["id"]: r for r in rows}

    assert by_id["d1"]["ok"] is True
    assert by_id["d1"]["resolved"] == 120
    assert by_id["d2"]["ok"] is True
    assert by_id["d2"]["resolved"] == 80
    assert "extrude_height" in by_id


def test_unresolved_dimension_not_ok():
    raw = json.loads((FIXTURES / "plate_with_hole.json").read_text(encoding="utf-8"))
    raw["dimensions"].append({"type": "linear", "id": "bad", "value": 50, "target": "missing.w"})
    result = parse_sketch_ir(raw)
    assert result.ok and result.ir is not None

    rows = build_tolerance_report(result.ir)
    bad = next(r for r in rows if r["id"] == "bad")
    assert bad["ok"] is False
    assert bad["note"] == "unresolved"
    assert bad["resolved"] is None
