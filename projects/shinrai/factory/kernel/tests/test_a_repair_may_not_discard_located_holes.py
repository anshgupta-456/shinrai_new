"""A row of guesses is not worth a located hole.

MEASURED 2026-09-12 on an 80 x 80 flange. The CV lane had found five holes and
corroborated each against an ink station -- the dimension lines the drawing itself
draws. `_repair_hole_count` then fired because five is fewer than the eight the sheet
calls out, threw all five away (`# Remove old holes`), and laid out a row of evenly
spaced `midline_default` holes down the centre of the plate.

`midline_default` is the weakest source in the vocabulary -- "placed by this pipeline
because nothing on the drawing located it" -- and an ink-corroborated ring is among the
strongest. Replacing the second with the first inverts the evidence order the whole
pipeline is built on, and it trades a part that is right about five holes for one that
is right about none.

WHERE THE LINE IS. One hole is a position; two or more are a PATTERN. The repair's own
contract is to "redistribute existing holes", and a single hole at the plate's centre is
what the vision model returns when it has to put one somewhere -- the test
`test_a_model_supplied_centre_is_proposed_not_read` records that such a hole reaches the
IR labelled `read`, indistinguishable from a real reading. Spreading that one out loses
nothing. Two or more located holes already carry a spacing the sheet produced, and a
uniform midline row carries none, so there the repair declines: `feature_count_underfit`
stands and the operator is told five of eight rather than shown eight in the wrong places.
"""
from __future__ import annotations

import pytest

from factory_kernel.cad_j_repair import _repair_hole_count

OCR = "4-M8タップ 4-M5タップ 80 x 80"


def _ir(holes):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 80.0}],
        "features": list(holes),
        "dimensions": [], "ops": [], "metadata": {},
    }


def _hole(i, source):
    h = {"kind": "hole", "id": f"h{i}", "center": [9.0 + 10 * i, 9.0], "diameter": 8.0}
    if source is not None:
        h["position_source"] = source
    return h


@pytest.mark.parametrize("source", ["read", "vlm_proposed", "margin_pitch_chain",
                                    "pitch_centred", "snapped", None])
def test_a_located_pattern_is_never_traded_for_a_row(source) -> None:
    """The flange: five holes at five places. `None` is the default `read`."""
    assert _repair_hole_count(_ir([_hole(i, source) for i in range(5)]), OCR) is None


@pytest.mark.parametrize("source", ["read", "vlm_proposed", None])
def test_two_located_holes_are_already_a_pattern(source) -> None:
    """Two is the smallest number that carries a spacing, so two is where it stops."""
    assert _repair_hole_count(_ir([_hole(i, source) for i in range(2)]), OCR) is None


def test_a_single_hole_is_a_position_and_may_be_redistributed() -> None:
    """What the repair was written for -- and what its own docstring calls
    redistribution. A lone hole at the centre is the vision model putting one
    somewhere; spreading it into the stated count loses nothing."""
    out = _repair_hole_count(_ir([{"kind": "hole", "id": "h1", "center": [40.0, 40.0],
                                   "diameter": 8.0}]), OCR)
    assert out is not None
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 8


def test_the_same_hole_twice_is_not_two_positions() -> None:
    """Distinct PLACES, not distinct records: duplicates carry no extra spacing."""
    dup = [{"kind": "hole", "id": f"h{i}", "center": [40.0, 40.0], "diameter": 8.0}
           for i in range(3)]
    assert _repair_hole_count(_ir(dup), OCR) is not None


@pytest.mark.parametrize("source", ["midline_default", "callout_layout"])
def test_a_lay_out_may_be_replaced(source) -> None:
    """Nothing is lost by re-laying out holes that were already laid out."""
    out = _repair_hole_count(_ir([_hole(i, source) for i in range(2)]), OCR)
    assert out is not None
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 8
    assert all(h["position_source"] == "midline_default" for h in holes)


def test_an_empty_part_is_what_the_repair_is_for() -> None:
    """The case it was written for: a sheet that calls out holes and a solid with none."""
    out = _repair_hole_count(_ir([]), "4-φ7 80 x 80")
    assert out is not None
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 4


def test_a_lay_out_never_counts_towards_the_pattern() -> None:
    """One located hole plus three laid-out ones is one position, not four."""
    mixed = [_hole(0, "read")] + [_hole(i, "midline_default") for i in range(1, 4)]
    assert _repair_hole_count(_ir(mixed), OCR) is not None
    two_located = [_hole(0, "read"), _hole(1, "read")] + [_hole(2, "midline_default")]
    assert _repair_hole_count(_ir(two_located), OCR) is None


def test_the_flange_count_is_eight_not_twelve() -> None:
    """The row it lays out is sized by the one counter (see test_one_hole_counter)."""
    out = _repair_hole_count(_ir([_hole(0, "midline_default")]), OCR)
    assert out is not None
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 8
