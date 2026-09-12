"""A label says which number is which; the drawing says which way the part lies.

MEASURED 2026-09-12 on 590-260625-9253-MH, a fax: the doc lane wrote `Overall Width:
50.0 / Overall Height: 40.0` for a plate drawn 40 wide and 50 tall. Nothing positional
survived that page -- the ingest OCR yielded no dimension tokens and the ink lane found
no spans -- so the swapped label was the only reading, and the profile, the slot
position and the parity check were all built on it. The drawn outline's proportions
(0.801) were the one thing on the page that could not be a transcription slip.

The same sheet states its slot by width alone (`Slot Width: 12.0`, `Slot Height: 12.0`
-- the width read twice) and its position as `Slot Vertical Position: 30.0 (from bottom
edge)`, and the reader made nothing of either.

The numbers in these tests are deliberately not that drawing's.
"""
from __future__ import annotations

import pytest

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.hole_pattern import parse_slot_callouts
from factory_kernel.ir_from_constraints import (
    _plate_dims,
    _slot_edge_offset,
    _slots_from_callouts,
    ir_from_constraints,
)

#: Labelled the wrong way round: the part is drawn 60 wide and 90 tall.
SWAPPED = "Overall Width: 90\nOverall Height: 60\nt=3.2\n"
DRAWN = 60.0 / 90.0


def _dims(text: str, drawn: float | None):
    graph = build_constraint_graph(text, part_family="plate")
    return _plate_dims(graph, text, None, drawn_aspect=drawn)


# ── orientation ────────────────────────────────────────────────────────────────────

def test_a_swapped_label_is_oriented_by_the_drawing() -> None:
    d = _dims(SWAPPED, DRAWN)
    assert (d.w, d.h) == (60.0, 90.0), (d.w, d.h)
    assert d.oriented_by_drawing == (90.0, 60.0), "records what the text said"


def test_a_label_that_agrees_is_left_alone() -> None:
    d = _dims(SWAPPED, 90.0 / 60.0)
    assert (d.w, d.h) == (90.0, 60.0)
    assert d.oriented_by_drawing is None


def test_without_a_drawing_the_label_stands() -> None:
    d = _dims(SWAPPED, None)
    assert (d.w, d.h) == (90.0, 60.0)


def test_a_label_that_matches_neither_way_is_not_flipped() -> None:
    """Then the OUTLINE was wrong, not the label. A frame at 0.92 must not turn a
    landscape label into a portrait plate."""
    d = _dims(SWAPPED, 0.92)
    assert (d.w, d.h) == (90.0, 60.0)
    assert d.oriented_by_drawing is None


def test_the_transposition_is_on_the_record() -> None:
    graph = build_constraint_graph(SWAPPED, part_family="plate")
    ir, _ = ir_from_constraints(graph, SWAPPED, drawn_aspect=DRAWN)
    assert ir is not None
    meta = ir.get("metadata") or {}
    assert meta.get("extent_oriented_by_drawing") == {"stated": [90.0, 60.0], "used": [60.0, 90.0]}
    plate = next(e for e in ir["entities"] if e.get("id") == "plate")
    assert (plate["width"], plate["height"]) == (60.0, 90.0)


# ── a slot by its width alone ──────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "Slot Width: 8.0\nSlot Height: 8.0\n",
    "Slot Width: 8.0\n",
    "Slot Height: 8.0\n",
])
def test_a_width_only_label_is_still_a_slot(text: str) -> None:
    got = parse_slot_callouts(text)
    assert len(got) == 1, got
    assert (got[0].count, got[0].width, got[0].length) == (1, 8.0, 8.0)


def test_two_different_labels_are_a_sized_slot() -> None:
    got = parse_slot_callouts("Slot Width: 8.0\nSlot Height: 20.0\n")
    assert (got[0].width, got[0].length) == (8.0, 20.0)


# ── one slot, placed by a labelled edge offset ─────────────────────────────────────

POSITIONED = (
    "Overall Width: 60\nOverall Height: 90\n"
    "Slot Width: 8.0\nSlot Height: 8.0\n"
    "Slot Vertical Position: 25.0 (from bottom edge)\nt=3.2\n"
)


def test_the_edge_offset_reads() -> None:
    assert _slot_edge_offset(POSITIONED) == ("y", 25.0, "bottom")
    assert _slot_edge_offset("Slot Horizontal Position: 12 mm (from the left edge)") == ("x", 12.0, "left")
    assert _slot_edge_offset("Slot Width: 8") is None


def test_the_slot_sits_at_the_stated_offset_and_is_centred_across() -> None:
    feats, meta = _slots_from_callouts(POSITIONED, 60.0, 90.0)
    assert len(feats) == 1
    assert feats[0]["center"] == [30.0, 25.0], feats[0]["center"]
    assert feats[0]["position_source"] == "midline_default", "one axis is a layout"
    assert meta["slot_edge_offset"] == {"axis": "y", "value": 25.0, "from": "bottom"}
    assert meta["slot_length_unread"] == 1


def test_from_the_top_edge_is_measured_from_the_top() -> None:
    text = POSITIONED.replace("from bottom edge", "from top edge")
    feats, _ = _slots_from_callouts(text, 60.0, 90.0)
    assert feats[0]["center"] == [30.0, 65.0]


def test_the_operator_is_told_the_length_was_not_read() -> None:
    graph = build_constraint_graph(POSITIONED, part_family="plate")
    ir, _ = ir_from_constraints(graph, POSITIONED, drawn_aspect=60.0 / 90.0)
    codes = [c.get("code") for c in ir.get("clarify") or []]
    assert "slot_length_note" in codes, codes
    assert "slot_position" in codes, "one axis was centred, not read"
    slots = [f for f in ir["features"] if f.get("feature_type") == "slot"]
    assert slots and slots[0]["center"] == [30.0, 25.0]
