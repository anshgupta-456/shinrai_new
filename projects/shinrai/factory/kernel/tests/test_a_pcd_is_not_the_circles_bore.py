"""A pitch-circle diameter is a datum for a hole pattern, not the bore of a circle.

MEASURED 2026-09-12 on an 80 x 80 flange: `P.C.D85` is the bolt circle its 4-M8 sit on.
The vision lane bound it as `{"id": "pcd", "value": 85, "target": "circle_center"}` --
to the Ø12 centre hole, because that was the circle it had -- and the resolver, which
takes any linear on a circle entity as its diameter, made an 85 mm hole in an 80 mm
plate. The tolerance table then compared 85 with the bore and called it a mismatch.

The rule is about the NAME of the dimension, not this sheet: a dimension that says
pcd / P.C.D / bolt circle names a pattern, and no circle entity is resized by it.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _ir(dims):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": 80.0, "height": 80.0},
            {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
        ],
        "features": [],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 8.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _bore(ir) -> float:
    return next(c for c in resolve(ir).circles if c.id == "circle_center").diameter


@pytest.mark.parametrize("dim_id", ["pcd", "P.C.D", "PCD85", "bolt_circle", "bcd"])
def test_a_pitch_circle_does_not_resize_the_circle(dim_id: str) -> None:
    ir = _ir([{"type": "linear", "id": dim_id, "value": 85.0, "target": "circle_center",
               "source": "vlm"}])
    assert _bore(ir) == 12.0


def test_a_real_diameter_still_applies() -> None:
    ir = _ir([{"type": "diameter", "id": "d1", "value": 14.0, "target": "circle_center",
               "source": "ocr_callout"}])
    assert _bore(ir) == 14.0


def test_the_datum_row_is_carried_and_never_gated() -> None:
    ir = _ir([{"type": "linear", "id": "pcd", "value": 85.0, "target": "circle_center",
               "source": "vlm"}])
    row = next(r for r in build_tolerance_report(ir) if r["id"] == "pcd")
    assert row["note"] == "pcd_datum" and row["ok"] is True and row["matched"] is None, row
    report = verify_sketch_ir(ir, ocr_text="80 80 φ12 P.C.D85 4-M8")
    assert "dimension_mismatch" not in [i.code for i in report.issues]
