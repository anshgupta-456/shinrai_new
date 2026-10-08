"""The text-only design brief is a proposal: it fills what is missing, and says so.

Audit 2026-09-24, finding C4. `apply_designer_fusion` ran after the merge and the
fabrication guard and OVERWROTE: one diameter onto every hole (a φ13 / φ10 row became all
φ13), the vision model's holes truncated to the brief's count, every extrude set to the
brief's thickness, and 7.0 mm -- printed nowhere -- for a hole it had no size for.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from factory_designer import ManufacturingBrief, apply_designer_fusion  # noqa: E402
from factory_kernel.standing_notes import standing_notes  # noqa: E402


def _plate(holes, height=3.2):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 200.0}],
        "dimensions": [],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": height}],
        "metadata": {},
    }


def _hole(hid, x, d):
    return {"kind": "hole", "id": hid, "center": [x, 100.0], "diameter": d, "position_source": "read"}


def test_mixed_hole_sizes_are_not_collapsed_to_one() -> None:
    ir = _plate([_hole("h1", 50, 13.0), _hole("h2", 100, 13.0), _hole("h3", 150, 10.0)])
    out = apply_designer_fusion(ir, ManufacturingBrief(hole_count=3, hole_diameter_mm=13.0),
                                "4-φ13 2-φ10\nt3.2\n")
    sizes = sorted(f["diameter"] for f in out["features"] if f.get("kind") == "hole")
    assert sizes == [10.0, 13.0, 13.0]


def test_the_vision_models_holes_are_not_cut_to_the_brief_count() -> None:
    ir = _plate([_hole(f"h{i}", 40.0 * i, 9.0) for i in range(1, 6)])
    out = apply_designer_fusion(ir, ManufacturingBrief(hole_count=3, hole_diameter_mm=9.0), "t3.2\n")
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 5


def test_a_size_the_brief_supplied_is_reported() -> None:
    ir = _plate([_hole("h1", 50, 0.2)])        # implausible: needs a size
    out = apply_designer_fusion(ir, ManufacturingBrief(hole_diameter_mm=None), "t3.2\n")
    assert out["metadata"].get("hole_size_unread") == 1
    assert "hole_size_unread" in [n["code"] for n in standing_notes(out)]


def test_a_read_gauge_is_not_overwritten_by_the_briefs_thickness() -> None:
    out = apply_designer_fusion(_plate([], height=3.2), ManufacturingBrief(thickness_mm=6.0),
                                "SPHC t3.2\n")
    assert out["ops"][0]["height"] == 3.2


def test_a_brief_thickness_nothing_printed_is_flagged() -> None:
    out = apply_designer_fusion(_plate([], height=3.0), ManufacturingBrief(thickness_mm=6.0),
                                "W 300 H 200\n")
    assert out["ops"][0]["height"] == 6.0
    assert "thickness" in (out["metadata"].get("fabricated_dimensions") or [])
