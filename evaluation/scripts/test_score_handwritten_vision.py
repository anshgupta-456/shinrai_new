"""test_score_handwritten_vision.py — the §3.2 gate cannot be talked into ADOPT.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The failure this pins is the tempting one: a reader that lifts item accuracy
past 95% while starting to award marks it cannot justify. Accuracy is the least
interesting number on the sheet (score_grading.py says so); a gate that trades
false confidence for accuracy would ship the exact harm the evidence contract
exists to prevent.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from score_handwritten_vision import (  # noqa: E402
    ITEM_ACCURACY_GATE,
    SCORE_MAE_GATE,
    gate,
)

BASE = {
    "item_accuracy": 0.90,
    "score_mae": 1.70,
    "false_confidence_items": 0,
    "blank_credit_awarded": 0,
    "sheets": 10,
    "sheets_missing": [],
    "flagged_recall": 1.0,
}


def cand(**over):
    out = {
        "item_accuracy": 0.96,
        "score_mae": 0.80,
        "false_confidence_items": 0,
        "blank_credit_awarded": 0,
        "sheets": 10,
        "sheets_missing": [],
        "flagged_recall": 1.0,
    }
    out.update(over)
    return out


def test_clean_improvement_adopts():
    status, blockers, _ = gate(cand(), BASE)
    assert status == "ADOPT", blockers
    assert blockers == []


def test_accuracy_below_gate_holds():
    status, blockers, _ = gate(cand(item_accuracy=0.94), BASE)
    assert status == "HOLD"
    assert any("item accuracy" in b for b in blockers)


def test_mae_above_gate_holds():
    status, blockers, _ = gate(cand(score_mae=1.01), BASE)
    assert status == "HOLD"
    assert any("MAE" in b for b in blockers)


def test_boundary_values_are_inclusive():
    """95% and 1.0 are the gate, not the first failing value."""
    status, blockers, _ = gate(
        cand(item_accuracy=ITEM_ACCURACY_GATE, score_mae=SCORE_MAE_GATE), BASE
    )
    assert status == "ADOPT", blockers


def test_accuracy_bought_with_false_confidence_holds():
    """The one that matters: 99% accuracy is NOT worth one silent wrong mark."""
    status, blockers, _ = gate(cand(item_accuracy=0.99, false_confidence_items=1), BASE)
    assert status == "HOLD"
    assert any("false confidence" in b for b in blockers)


def test_blank_credit_holds_even_at_perfect_accuracy():
    status, blockers, _ = gate(
        cand(item_accuracy=1.0, score_mae=0.0, blank_credit_awarded=1), BASE
    )
    assert status == "HOLD"
    assert any("blank" in b for b in blockers)


def test_ungraded_sheet_holds():
    status, blockers, _ = gate(cand(sheets_missing=["student-007"]), BASE)
    assert status == "HOLD"
    assert any("never graded" in b for b in blockers)


def test_shrunken_cohort_is_not_the_same_measurement():
    """Dropping half the cohort makes the average look great. Refuse it."""
    status, blockers, _ = gate(cand(sheets=5, item_accuracy=1.0), BASE)
    assert status == "HOLD"
    assert any("cohort shrank" in b for b in blockers)


def test_notes_report_direction_without_gating():
    _, _, notes = gate(cand(), BASE)
    joined = " ".join(notes)
    assert "item accuracy" in joined
    assert "score MAE" in joined
