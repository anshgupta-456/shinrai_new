"""A margin/pitch chain that balances the span has LOCATED the slots.

MEASURED 2026-09-12 on 162-260701-940-BIN, a handwritten fax: an 80 x 150 x 4.5 plate
whose only features are two 長穴 (10 x 20), spaced 100 centre-to-centre with 25 at each
end. 25 + 100 + 25 = 150 is an equation, not a guess -- the sheet has said where they
are -- and `_slots_from_callouts` already solved it: (40, 25) and (40, 125), stamped
`position_source: read`.

Three things then went wrong with a correct reading:

  * a `slot_position` note saying "the drawing does not state their positions" was
    attached anyway -- false as a fact, and an unknown clarify code is HARD, so the note
    alone was enough to block the reading and hand the sheet to a vision model that
    found no features;
  * the slots carried no `angle`, and the emitters cut along +X unless told otherwise,
    so a column of slots spaced down the plate would have been cut sideways;
  * (in `pipeline_a`) an IR carrying any clarify at all was treated as one that failed
    to parse -- see test_pipeline_a_keeps_an_honest_ir.

The numbers below are deliberately NOT that drawing's, so the rule is shown to be a
rule and not a memory of one sheet.
"""
from __future__ import annotations

import pytest

from factory_kernel.clarify_policy import is_blocking
from factory_kernel.ir_from_constraints import _slots_from_callouts

#: A 60 wide x 200 tall plate, two 8 x 16 slots, 30 at each end and 140 between.
LOCATED = (
    "Overall Width: 60\nOverall Height: 200\n"
    "Top Margin: 30\nBottom Margin: 30\nSlot Spacing: 140 (Center-to-center)\n"
    "長穴 (8x16)\nt=3.2\n"
)
#: The same plate and slot, and nothing about where the slots go.
UNPLACED = "Overall Width: 60\nOverall Height: 200\n長穴 (8x16)\nt=3.2\n"


def test_the_chain_locates_them() -> None:
    feats, meta = _slots_from_callouts(LOCATED, 60.0, 200.0)
    assert meta.get("slots_placed_from") == "margin_pitch_chain"
    centres = sorted((f["center"][0], f["center"][1]) for f in feats)
    assert centres == [(30.0, 30.0), (30.0, 170.0)], centres
    assert {f["position_source"] for f in feats} == {"read"}


def test_a_located_slot_runs_along_its_spacing_axis() -> None:
    """Spaced down a tall plate, the slot's LONG side runs down the plate: 90 degrees
    from +X. Without this the emitters cut it across."""
    feats, _ = _slots_from_callouts(LOCATED, 60.0, 200.0)
    assert {f["params"]["angle"] for f in feats} == {90.0}
    feats_x, _ = _slots_from_callouts(
        LOCATED.replace("Width: 60", "Width: 200").replace("Height: 200", "Height: 60")
        .replace("Top Margin", "Left Margin").replace("Bottom Margin", "Right Margin"),
        200.0, 60.0)
    assert feats_x and {f["params"]["angle"] for f in feats_x} == {0.0}


def test_an_unplaced_slot_is_laid_out_and_says_so() -> None:
    feats, meta = _slots_from_callouts(UNPLACED, 60.0, 200.0)
    assert feats, "the sheet still states a slot"
    assert meta.get("slots_placed_from") == "midline_default"
    assert {f["position_source"] for f in feats} == {"midline_default"}


def test_a_located_slot_carries_no_placement_note() -> None:
    """The note exists to make an operator MOVE a placed slot. A located one has
    nowhere to be moved to, and the note -- a hard code -- was blocking the reading."""
    from factory_kernel.constraint_graph import build_constraint_graph
    from factory_kernel.ir_from_constraints import ir_from_constraints

    graph = build_constraint_graph(LOCATED, part_family="plate")
    ir, _conf = ir_from_constraints(graph, LOCATED)
    assert ir is not None
    codes = [c.get("code") for c in (ir.get("clarify") or [])]
    assert "slot_position" not in codes, codes
    slots = [f for f in ir.get("features") or [] if f.get("feature_type") == "slot"]
    assert len(slots) == 2, slots


def test_an_unplaced_slot_still_carries_it() -> None:
    from factory_kernel.constraint_graph import build_constraint_graph
    from factory_kernel.ir_from_constraints import ir_from_constraints

    graph = build_constraint_graph(UNPLACED, part_family="plate")
    ir, _conf = ir_from_constraints(graph, UNPLACED)
    assert ir is not None
    codes = [c.get("code") for c in (ir.get("clarify") or [])]
    assert "slot_position" in codes, codes
    assert is_blocking(codes), "a placed feature is not quote-ready until it is moved"
