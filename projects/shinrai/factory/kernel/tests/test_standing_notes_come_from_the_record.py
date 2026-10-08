"""The notes an IR cannot lose are read off its record, not carried as text.

MEASURED 2026-09-13 on 590-260625-9253-MH. A job's clarify list is rebuilt at every
commit point, and the rebuild erased the two notes a reading attaches about its own
geometry -- a slot placed on the centreline, a slot with its length unread -- so a
12 x 12 "slot" standing in for a 24 x 12 one shipped `quote_ready` with an empty
worklist. Keeping every non-verify note instead flipped six quote-ready drawings to
review over notes nobody missed. So neither the text nor its code decides: the
feature's `position_source` and the metadata do.
"""
from __future__ import annotations

from factory_kernel.standing_notes import standing_notes, with_standing_notes


def _ir(*, position_source: str = "read", unread: int = 0, feature_type: str = "slot"):
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 60.0, "height": 90.0}],
        "features": [{"kind": "feature", "id": "slot1", "feature_type": feature_type,
                      "center": [30.0, 25.0], "params": {"length": 8.0, "width": 8.0},
                      "position_source": position_source}],
        "metadata": {"slot_length_unread": unread} if unread else {},
    }


def test_a_placed_slot_requires_its_note() -> None:
    codes = [n["code"] for n in standing_notes(_ir(position_source="midline_default"))]
    assert codes == ["slot_position"]


def test_an_unread_length_requires_its_note() -> None:
    codes = [n["code"] for n in standing_notes(_ir(unread=1))]
    assert codes == ["slot_length_note"]


def test_both_when_both() -> None:
    codes = [n["code"] for n in standing_notes(_ir(position_source="pitch_centred", unread=1))]
    assert codes == ["slot_position", "slot_length_note"]


def test_a_located_measured_slot_requires_nothing() -> None:
    assert standing_notes(_ir(position_source="read")) == []
    assert standing_notes(_ir(position_source="margin_pitch_chain")) == []


def test_a_laid_out_hole_is_a_hole_note_not_a_slot_note() -> None:
    """Holes were said to "have their own machinery" -- `stamp_complexity_clarify` -- and
    that machinery's note was erased at the API commit point, so a row of laid-out holes
    shipped `quote_ready` (audit 2026-09-24, A1). A laid-out hole now gets the HOLE note,
    re-derived from its `position_source` like a slot's; it never gets the slot's."""
    ir = _ir(position_source="midline_default")
    ir["features"][0]["kind"] = "hole"
    assert [n["code"] for n in standing_notes(ir)] == ["hole_position"]


def test_a_read_hole_needs_no_note() -> None:
    ir = _ir(position_source="read")
    ir["features"][0]["kind"] = "hole"
    assert standing_notes(ir) == []


def test_nothing_from_nothing() -> None:
    assert standing_notes(None) == []
    assert standing_notes({}) == []


def test_it_does_not_duplicate_a_code_already_present() -> None:
    have = [{"code": "slot_position", "message_en": "x", "message_ja": "y"}]
    out = with_standing_notes(_ir(position_source="midline_default", unread=1), have)
    assert [c["code"] for c in out] == ["slot_position", "slot_length_note"]
