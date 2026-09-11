"""The verifier's slot gate: a slot held as a round hole is a note, an unmodelled slot a block.

MEASURED 2026-09-11 on 074-NAM. `3-M12` and `3-Φ12長穴` -- six features -- and the
kernel modelled six Ø12 holes at the sheet's own stations. The verifier's slot gate
asked only "does 長穴 appear and is there no rect_cutout" and raised the hard
`complex_drawing` ("none were modeled") on a model that accounted for every callout.
The slots' LENGTH was the one thing not read, and that is what the operator is now told.
"""
from __future__ import annotations

from factory_kernel.hole_pattern import stated_slot_count
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir

TEXT = "SS16 t ＝2枚\n10 143 143 10 3-M12\n306 3-Φ12長穴 (3 x Φ12 Long Hole)\n16 24 10 50"


def _ir(n_holes: int):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 306.0, "height": 50.0}],
        "features": [{"kind": "hole", "id": f"h{i}",
                      "center": [10.0 + 143 * (i % 3), 16.0 if i < 3 else 40.0],
                      "diameter": 12.0} for i in range(n_holes)],
        "dimensions": [], "ops": [{"kind": "extrude", "profile": "plate", "height": 16.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _issues(report) -> dict[str, str]:
    return {i.code: i.severity for i in report.issues}


# ── the reader ─────────────────────────────────────────────────────────────────────

def test_a_slot_called_out_by_its_width_is_counted() -> None:
    assert stated_slot_count("3-Φ12長穴") == 3
    assert stated_slot_count("3-の 12長穴") == 3           # the OCR's φ


def test_the_two_spellings_add_and_a_gloss_does_not_double_count() -> None:
    assert stated_slot_count("2-長穴 10x20 と 3-Φ12長穴 (3 x Φ12 Long Hole)") == 5


def test_a_slot_word_alone_states_no_count() -> None:
    assert stated_slot_count("長穴") == 0
    assert stated_slot_count("4-φ7 no slots") == 0


# ── the gate ───────────────────────────────────────────────────────────────────────

def test_six_holes_for_six_callouts_is_a_note_not_a_block() -> None:
    issues = _issues(verify_sketch_ir(_ir(6), ocr_text=TEXT))
    assert "complex_drawing" not in issues, issues
    assert issues.get("slot_length_note") == "warn", issues


def test_three_holes_for_six_callouts_is_still_the_block() -> None:
    issues = _issues(verify_sketch_ir(_ir(3), ocr_text=TEXT))
    assert issues.get("complex_drawing") == "error", issues
    assert "slot_length_note" not in issues


def test_a_slot_word_with_nothing_counted_is_still_the_block() -> None:
    issues = _issues(verify_sketch_ir(_ir(2), ocr_text="PLATE 306 x 50 2-φ12 抜き穴あり"))
    assert issues.get("complex_drawing") == "error", issues
