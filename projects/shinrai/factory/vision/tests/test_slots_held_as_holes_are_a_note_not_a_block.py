"""A slot the model holds as a round hole is not a slot that was never modelled.

MEASURED 2026-09-11 on 074-NAM. The sheet calls out `3-M12` and `3-Φ12長穴`; the kernel
has no length for the slots and cuts them as three Ø12 holes, six holes in all -- the
sheet's six. The slot rule then said "rectangular slots/cutouts but none were modeled",
a hard block, because it only asked whether the word 長穴 appeared and whether a
rect_cutout existed. What was actually missing was the slot LENGTH, and that is a note
to confirm before quoting, not a refusal to quote.

The refinement keeps the block for what it was written for: a slot word with no
counted callout behind it, or counted slots the model does not account for.
"""
from __future__ import annotations

from factory_ocr import stamp_drawing_complexity

TEXT = (
    "SS16 t ＝2枚\n10 143 143 10 3-M12\n306 3-Φ12長穴 (3 x Φ12 Long Hole)\n"
    "*   **Long Holes:** 3-Φ12長穴\n"
)


def _ir(n_holes: int) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 306.0, "height": 50.0}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [10.0 + 143 * (i % 3), 16.0],
                      "diameter": 12.0} for i in range(n_holes)],
        "dimensions": [], "ops": [], "clarify": [], "metadata": {},
    }


def _codes(ir: dict) -> dict[str, dict]:
    return {c["code"]: c for c in ir.get("clarify") or []}


def test_every_counted_feature_has_a_stand_in_so_the_slot_length_is_a_note() -> None:
    codes = _codes(stamp_drawing_complexity(_ir(6), TEXT))
    assert "complex_drawing" not in codes, codes
    assert "slot_length_note" in codes
    assert "3" in codes["slot_length_note"]["message_en"]


def test_fewer_holes_than_the_sheet_states_is_still_the_block() -> None:
    codes = _codes(stamp_drawing_complexity(_ir(3), TEXT))
    assert "complex_drawing" in codes
    assert "slot_length_note" not in codes


def test_a_slot_word_with_no_callout_behind_it_is_still_the_block() -> None:
    codes = _codes(stamp_drawing_complexity(_ir(2), "PLATE 100 x 50 抜き加工 2-φ6"))
    assert "complex_drawing" in codes


def test_modelled_slot_features_silence_both() -> None:
    """Three M12 holes and three slot FEATURES: the count is met and the slots are slots."""
    ir = _ir(3)
    for i in range(3):
        ir["features"].append({"kind": "feature", "id": f"s{i}", "feature_type": "slot",
                               "position": [10.0 + 143 * i, 40.0],
                               "params": {"width": 12, "length": 17}})
    codes = _codes(stamp_drawing_complexity(ir, TEXT))
    assert "complex_drawing" not in codes and "slot_length_note" not in codes, codes
