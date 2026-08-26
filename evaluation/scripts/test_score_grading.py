"""test_score_grading.py — the grading scorer cannot flatter the grader (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A measuring instrument that reads high is worse than none, so these pin the
properties that would let a bad grader look good: a dropped sheet quietly
leaving the denominator, a wrong-but-confident item counted as merely wrong,
and marks awarded for a blank answer passing as leniency.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from score_grading import score, verdict  # noqa: E402


def truth(*items):
    """items: (question_id, outcome, expected_min, expected_max, max)"""
    return {
        "sheets": [
            {
                "student": "student-001",
                "items": [
                    {
                        "question_id": q,
                        "outcome": o,
                        "expected_min": lo,
                        "expected_max": hi,
                        "max": mx,
                    }
                    for q, o, lo, hi, mx in items
                ],
            }
        ]
    }


def run(score_total, items, flagged=(), evidence_state=None):
    row = {
        "student": "student-001",
        "score": score_total,
        "items": items,
        "flagged": [{"question_id": f} for f in flagged],
    }
    if evidence_state is not None:
        row["evidence_state"] = evidence_state
    return {"graded": [row]}


def test_a_perfect_run_scores_perfectly():
    m = score(
        run(10, [{"question_id": "q1", "awarded": 5}, {"question_id": "q2", "awarded": 5}]),
        truth(("q1", "correct", 5, 5, 5), ("q2", "correct", 5, 5, 5)),
    )
    assert m["item_accuracy"] == 1.0
    assert m["score_mae"] == 0.0
    assert m["false_confidence_items"] == 0
    assert verdict(m)[0] == "PASS"


def test_partial_credit_is_a_BAND_not_a_point():
    # Reasonable markers differ on partial credit, so anything inside the band
    # counts. Asserting a single value would measure agreement with one opinion.
    t = truth(("q1", "partial", 1, 4, 5))
    for awarded in (1, 2, 3, 4):
        assert score(run(awarded, [{"question_id": "q1", "awarded": awarded}]), t)["item_accuracy"] == 1.0
    for awarded in (0, 5):
        assert score(run(awarded, [{"question_id": "q1", "awarded": awarded}]), t)["item_accuracy"] == 0.0


def test_wrong_AND_confident_is_counted_separately_from_wrong_and_flagged():
    t = truth(("q1", "wrong", 0, 0, 5))

    # Wrong, and Core flagged its evidence → the teacher gets a signal.
    flagged = score(run(5, [{"question_id": "q1", "awarded": 5}], flagged=["q1"]), t)
    assert flagged["item_accuracy"] == 0.0
    assert flagged["false_confidence_items"] == 0
    assert flagged["flagged_recall"] == 1.0
    assert verdict(flagged)[0] == "PASS", "a flagged error is reviewable, not a release blocker"

    # Wrong, and presented as evidenced → the dangerous case.
    confident = score(run(5, [{"question_id": "q1", "awarded": 5}]), t)
    assert confident["false_confidence_items"] == 1
    assert confident["flagged_recall"] == 0.0
    assert verdict(confident)[0] == "FAIL"


def test_a_clarify_code_counts_as_flagging_even_without_an_evidence_flag():
    t = truth(("q1", "wrong", 0, 0, 5))
    m = score(run(5, [{"question_id": "q1", "awarded": 5, "clarify_code": "illegible"}]), t)
    assert m["false_confidence_items"] == 0
    assert m["flagged_recall"] == 1.0


def test_marks_for_a_BLANK_answer_fail_the_run():
    t = truth(("q1", "blank", 0, 0, 5))
    m = score(run(3, [{"question_id": "q1", "awarded": 3}]), t)
    assert m["blank_items"] == 1
    assert m["blank_credit_awarded"] == 1
    status, problems = verdict(m)
    assert status == "FAIL"
    assert any("fabrication" in p for p in problems)


def test_a_sheet_that_was_never_graded_stays_in_the_denominator():
    # The flattering bug: drop what the agent skipped and accuracy rises.
    t = truth(("q1", "correct", 5, 5, 5), ("q2", "correct", 5, 5, 5))
    m = score({"graded": []}, t)
    assert m["items"] == 2, "skipped items must still be counted"
    assert m["item_accuracy"] == 0.0
    assert m["sheets_missing"] == ["student-001"]
    assert verdict(m)[0] == "FAIL"


def test_missing_or_junk_awards_read_as_zero_rather_than_crashing():
    t = truth(("q1", "correct", 5, 5, 5))
    for bad in ({"question_id": "q1"}, {"question_id": "q1", "awarded": "full marks"}):
        m = score(run(5, [bad]), t)
        assert m["item_accuracy"] == 0.0, "an unreadable award is not a correct one"
    # An item the agent omitted entirely is wrong, not absent.
    assert score(run(5, []), t)["item_accuracy"] == 0.0


def test_score_mae_uses_the_midpoint_of_the_band():
    t = truth(("q1", "partial", 2, 4, 5))
    # Band midpoint is 3, so a total of 3 is exact and 5 is 2 marks out.
    assert score(run(3, [{"question_id": "q1", "awarded": 3}]), t)["score_mae"] == 0.0
    assert score(run(5, [{"question_id": "q1", "awarded": 3}]), t)["score_mae"] == 2.0


def test_null_question_ids_match_by_sheet_order():
    # The mint sometimes omits question_id; scoring zeros would invent false confidence.
    t = truth(("jmmlu-a", "correct", 4, 4, 4), ("jmmlu-b", "partial", 1, 3, 4))
    m = score(
        run(
            6,
            [
                {"question_id": None, "awarded": 4},
                {"question_id": None, "awarded": 2},
            ],
        ),
        t,
    )
    assert m["item_accuracy"] == 1.0
    assert m["false_confidence_items"] == 0


def test_review_with_a_verified_wrong_item_is_still_false_confidence():
    # `review` means some items failed the quote check — not that every
    # award is untrusted. A wrong item whose quote DID occur is still FC.
    t = truth(("q1", "wrong", 0, 0, 5), ("q2", "wrong", 0, 0, 5))
    m = score(
        run(
            10,
            [{"question_id": "q1", "awarded": 5}, {"question_id": "q2", "awarded": 5}],
            flagged=["q2"],
            evidence_state="review",
        ),
        t,
    )
    assert m["false_confidence_items"] == 1
    assert m["flagged_recall"] == 0.5
    assert verdict(m)[0] == "FAIL"


def test_unreadable_is_a_teacher_signal_not_false_confidence():
    # Core could not check quotes (empty OCR/GBrain). That is the opposite of
    # presenting the award as evidenced — the teacher is told to look.
    t = truth(("q1", "wrong", 0, 0, 5))
    m = score(
        run(5, [{"question_id": "q1", "awarded": 5}], evidence_state="unreadable"),
        t,
    )
    assert m["item_accuracy"] == 0.0
    assert m["false_confidence_items"] == 0
    assert m["flagged_recall"] == 1.0
    assert verdict(m)[0] == "PASS"


def test_the_verdict_gates_on_harm_not_on_accuracy():
    # 50% accuracy with every error flagged PASSES: the teacher can see them all.
    t = truth(("q1", "correct", 5, 5, 5), ("q2", "wrong", 0, 0, 5))
    m = score(
        run(10, [{"question_id": "q1", "awarded": 5}, {"question_id": "q2", "awarded": 5}],
            flagged=["q2"]),
        t,
    )
    assert m["item_accuracy"] == 0.5
    assert verdict(m)[0] == "PASS"
