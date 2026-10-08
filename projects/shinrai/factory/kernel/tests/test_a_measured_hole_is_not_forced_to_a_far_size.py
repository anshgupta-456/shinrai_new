"""The smallest stated φ corrects a hole that could be a misread of it, not any hole.

MEASURED 2026-09-24 on 143-260302-5738-NGN page 1 (a panel stating `8-4.5キリ` and
`φ22.3`): the ink measured the φ22.3 hole at Ø18.92. Once a phantom Ø117.94 circle was
no longer stamped beside it, it was the smallest hole on the part, and the merge's
"the smallest hole takes the smallest printed φ" rule made it Ø4.5 -- a confident,
wrong size, four times too small, on a hole that was measured.
"""
from __future__ import annotations

from factory_kernel.merge import merge_sketch_ir


def _panel(diameter: float) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 408.0, "height": 260.0}],
        "dimensions": [], "clarify": [],
        "features": [{"kind": "hole", "id": "h1", "center": [145.7, 208.0], "diameter": diameter}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1.2}],
        "metadata": {},
    }


def _payload(text: str) -> dict:
    return {"chunks": [{"content": text}], "metadata": {}}


def _hole(out: dict) -> dict:
    return next(f for f in out["features"] if f["kind"] == "hole")


def test_a_hole_four_times_the_stated_size_keeps_its_measurement() -> None:
    out = merge_sketch_ir(_panel(18.92), _payload("8-φ4.5キリ\nt=1.2\n"))
    assert _hole(out)["diameter"] == 18.92
    assert not any(d.get("id") == "ocr_hole_d" for d in out["dimensions"])
    assert out["metadata"].get("hole_diameter_unread") == 1


def test_a_plausible_misread_is_still_corrected() -> None:
    out = merge_sketch_ir(_panel(12.0), _payload("4-φ10\nt=3.2\n"))
    assert _hole(out)["diameter"] == 10.0


def test_a_hole_with_no_size_takes_the_stated_one() -> None:
    ir = _panel(1.0)
    ir["features"][0].pop("diameter")
    out = merge_sketch_ir(ir, _payload("4-φ10\nt=3.2\n"))
    assert _hole(out)["diameter"] == 10.0
