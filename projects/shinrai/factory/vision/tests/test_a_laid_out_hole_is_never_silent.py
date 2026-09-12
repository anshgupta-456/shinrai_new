"""A hole this pipeline placed must say so, whichever lane placed it.

MEASURED 2026-09-12 on an 80 x 80 flange. The count repair replaced five located holes
with twelve `midline_default` ones evenly spaced along the centreline, and the job
shipped `quote_ready` with score 1.0 and an EMPTY clarify list — a fabricated hole
pattern presented as fact. Under the founder's always-emit directive the model is
allowed to be a best estimate; it is never allowed to be silent about being one.

The gate asked `metadata.holes_placed_from == "callout_layout"`, a key only the
callout-layout lane sets. Every other lane that lays holes out raised nothing. A hole
already records where its position came from — `position_source`, a closed vocabulary
whose whole purpose is this question — so the gate asks the holes.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import LAID_OUT_POSITION_SOURCES, HoleFeature
from factory_ocr import stamp_drawing_complexity

OCR = "4-M8タップ 4-M5タップ 80 x 80 t8"


def _ir(*sources, meta=None):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 80.0}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [12.0 + 5 * i, 40.0],
             "diameter": 5.0, "position_source": s}
            for i, s in enumerate(sources)
        ],
        "dimensions": [], "ops": [], "clarify": [], "metadata": dict(meta or {}),
    }


def _codes(ir):
    return [c.get("code") for c in stamp_drawing_complexity(ir, OCR).get("clarify") or []]


@pytest.mark.parametrize("source", sorted(LAID_OUT_POSITION_SOURCES))
def test_a_laid_out_hole_raises_hole_position(source: str) -> None:
    assert "hole_position" in _codes(_ir(source, source)), source


def test_the_flange_row_would_not_have_shipped_silently() -> None:
    """Twelve holes down the midline, as the repair actually emitted them."""
    assert "hole_position" in _codes(_ir(*(["midline_default"] * 12)))


@pytest.mark.parametrize("source", ["read", "vlm_proposed", "margin_pitch_chain",
                                    "pitch_centred", "snapped"])
def test_a_hole_with_a_position_behind_it_raises_nothing(source: str) -> None:
    """The gate is about places this pipeline CHOSE, not about every weak reading."""
    assert "hole_position" not in _codes(_ir(source, source)), source


def test_one_laid_out_hole_among_read_ones_still_speaks_up() -> None:
    assert "hole_position" in _codes(_ir("read", "read", "midline_default"))


def test_the_old_metadata_route_still_works() -> None:
    """The key predates the rule and other lanes may still set it; both are honoured."""
    ir = _ir("read", meta={"holes_placed_from": "callout_layout"})
    assert "hole_position" in _codes(ir)


def test_it_is_raised_once() -> None:
    codes = _codes(_ir("midline_default", "callout_layout", "midline_default"))
    assert codes.count("hole_position") == 1


def test_the_vocabulary_is_real() -> None:
    """Mutation guard: every laid-out name must be a value a hole can actually carry,
    or the gate silently stops matching anything."""
    for source in LAID_OUT_POSITION_SOURCES:
        HoleFeature(id="h", center=[1.0, 1.0], diameter=5.0, position_source=source)
