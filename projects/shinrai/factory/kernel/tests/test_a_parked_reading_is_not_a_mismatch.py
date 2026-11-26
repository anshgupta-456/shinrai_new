"""A dimension parked by a chain lane (`*_superseded`, its target cleared) disagrees with nothing.

MEASURED 2026-11-26 on normaldrawing_2 ①: every corner and hole of the plate was placed by its printed chains and the
model's nine hole dimensions were parked -- and the verifier counted them as "9 dimension(s) do not match resolved
geometry". A reading that names no shape has nothing to disagree with.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def _plate(dims: list[dict]) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 110, "height": 110}],
        "features": [{"kind": "hole", "id": "hc1", "center": [20, 90], "diameter": 8.2,
                      "position_source": "margin_pitch_chain"}],
        "dimensions": [{"type": "linear", "id": "w", "value": 110, "target": "plate.w", "source": "chain_sum"},
                       {"type": "linear", "id": "h", "value": 110, "target": "plate.h", "source": "chain_sum"},
                       *dims],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1.6, "op": "add"}],
    }


def _codes(dims: list[dict]) -> list[str]:
    ir = parse_sketch_ir(_plate(dims)).ir
    return [i.code for i in verify_sketch_ir(ir).issues]


def test_parked_readings_are_not_mismatches() -> None:
    parked = [{"type": "linear", "id": f"d{i}_superseded", "value": 10, "target": ""} for i in range(9)]
    assert "dimension_mismatch" not in _codes(parked)


def test_a_reading_that_names_a_shape_still_must_agree_with_it() -> None:
    """A chamfered outline cannot be re-sized by a number, so a width it does not have is a real disagreement."""
    ir = _plate([{"type": "linear", "id": "w2", "value": 121, "target": "plate.h", "source": "vlm"}])
    ir["entities"] = [{"kind": "polygon", "id": "plate",
                       "points": [[90, 110], [0, 110], [0, 0], [110, 0], [110, 90]]}]
    ir["dimensions"] = [d for d in ir["dimensions"] if d["id"] != "h"]
    codes = [i.code for i in verify_sketch_ir(parse_sketch_ir(ir).ir).issues]
    assert "dimension_mismatch" in codes, codes
