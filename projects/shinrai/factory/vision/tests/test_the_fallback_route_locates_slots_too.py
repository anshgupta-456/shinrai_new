"""The OCR-fallback route carries the same slot note, and the same rule applies.

`fallback_ir_from_ocr` places slots from the sheet's callouts exactly as
`ir_from_constraints` does, and appended a `slot_position` note to every one of them --
"the drawing does not state their positions" -- including slots the page or the sheet's
own margin/pitch chain had just located. An unknown clarify code is HARD, so the note
alone blocked a located reading (MEASURED 2026-09-12, 162-260701-940-BIN, on the
Pipeline A route; this is the other door).

The numbers here are not that drawing's.
"""
from __future__ import annotations

from factory_ocr import fallback_ir_from_ocr

LOCATED = (
    "Overall Width: 60\nOverall Height: 200\n"
    "Top Margin: 30\nBottom Margin: 30\nSlot Spacing: 140 (Center-to-center)\n"
    "長穴 (8x16)\nt=3.2\n"
)
UNPLACED = "Overall Width: 60\nOverall Height: 200\n長穴 (8x16)\nt=3.2\n"


def _payload(text: str) -> dict:
    return {"chunks": [{"content": text}], "regions": [], "metadata": {}}


def _codes(ir: dict) -> list[str]:
    return [str(c.get("code")) for c in (ir.get("clarify") or [])]


def test_a_chain_located_slot_carries_no_placement_note() -> None:
    ir = fallback_ir_from_ocr(_payload(LOCATED), page=None)
    assert ir is not None
    slots = [f for f in ir.get("features") or [] if f.get("feature_type") == "slot"]
    assert len(slots) == 2, slots
    assert {f.get("position_source") for f in slots} == {"read"}
    assert "slot_position" not in _codes(ir), _codes(ir)


def test_an_unplaced_slot_still_asks_to_be_moved() -> None:
    ir = fallback_ir_from_ocr(_payload(UNPLACED), page=None)
    assert ir is not None
    slots = [f for f in ir.get("features") or [] if f.get("feature_type") == "slot"]
    assert slots, "the sheet still states a slot"
    assert "slot_position" in _codes(ir), _codes(ir)
