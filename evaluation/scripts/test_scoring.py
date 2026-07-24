"""test_scoring.py — pure-function tests for the eval scoring fixes.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

No network, no SHINRAI stack, no dataset — verifies the numeric-tolerant
scorer + the UI-LOCALE leak strip against the ACTUAL failing cases from the
n=515 report, so the "answer accuracy 0.0000" scoring artifact is demonstrably
fixed. Runs standalone (python evaluation/scripts/test_scoring.py) or under
pytest (test_* functions).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import clean_prediction, extract_scaled_numbers, numeric_match
from compute_metrics import score_answer

THR = 0.5


# ─────────────────────── UI-LOCALE leak stripping ───────────────────────────
def test_locale_leak_stripped():
    variants = [
        "Scotch and Irish airs [1].\n\n----- UI LOCALE: EN (English) -----",
        "----- UI LOCALE: EN (English) -----\nElizabeth noticed Mr. Darcy.",
        "UI LOCALE: EN\n\nAccording to the document, revenue was 2,998.3 million.",
        "The airs were Scotch airs [1]. ----- UI LOCALE: JA (日本語) -----",
    ]
    for v in variants:
        cleaned = clean_prediction(v)
        assert "UI LOCALE" not in cleaned, f"banner survived: {cleaned!r}"
        assert "-----" not in cleaned, f"dashes survived: {cleaned!r}"
    # the real answer text is preserved
    assert "Scotch and Irish airs" in clean_prediction(variants[0])
    assert clean_prediction("") == ""
    assert clean_prediction("no banner here") == "no banner here"


# ─────────────────────────── number extraction ──────────────────────────────
def test_extract_scaled_numbers():
    assert extract_scaled_numbers("2,998.3 million USD") == [2_998_300_000.0]
    assert extract_scaled_numbers("610 employees") == [610.0]
    assert extract_scaled_numbers("27.0%") == [27.0]
    assert extract_scaled_numbers("1,096.4 million USD") == [1_096_400_000.0]
    assert 4.0 in extract_scaled_numbers("across four regional hubs")
    # parenthesised negative (financials)
    assert extract_scaled_numbers("(155)") == [-155.0]
    assert extract_scaled_numbers("no numbers at all") == []


# ─────────────────── numeric_match on the report's real cases ────────────────
def test_numeric_match_correct_number_in_prose():
    # The exact "Top Improvement" that scored F1=0.24 despite being RIGHT.
    gold = "2,998.3 million USD"
    pred = ("According to the document text_report_087.txt [1], the consolidated "
            "revenue for Q3 FY2024 was 2,998.3 million USD [1].")
    assert numeric_match(pred, gold) is True
    assert score_answer(pred, gold, THR)["accurate"] is True


def test_numeric_match_wrong_report_number():
    # Wrong retrieval → wrong number: must stay a FAILURE (numeric drives it).
    gold = "610 employees"
    pred = "The company had 2,805 employees, based on the data in corp_report_001.pdf [3]."
    assert numeric_match(pred, gold) is False
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_numeric_match_within_tolerance():
    assert numeric_match("revenue was 2,998 million", "2,998.3 million USD") is True   # rounding
    assert numeric_match("42 reps", "42") is True
    assert numeric_match("about 100 reps", "42") is False


def test_non_numeric_falls_back_to_f1():
    # Gold has no number → numeric returns None, token-F1 decides.
    gold = "entirely a matter of chance"
    good = "According to Charlotte, happiness in marriage is entirely a matter of chance [1]."
    bad = "It depends on many unrelated factors and personalities."
    assert numeric_match(good, gold) is None
    assert score_answer(good, gold, THR)["accurate"] is True
    assert score_answer(bad, gold, THR)["accurate"] is False


def test_leaked_banner_does_not_break_numeric_scoring():
    gold = "332.4 million"
    pred = "The net income for Q4 was 332.4 million USD [2].\n\n----- UI LOCALE: EN (English) -----"
    sc = score_answer(pred, gold, THR)
    assert sc["accurate"] is True
    assert "UI LOCALE" not in sc["pred_clean"]


def _run_all() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL  {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_run_all())
