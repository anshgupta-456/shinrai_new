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


# ─────────── extractive gold wrapped in a cited sentence (handwritten eval) ──
def test_short_gold_span_inside_cited_sentence_is_accurate():
    # F1 0.125 under SQuAD punct-strip: extra sentence words crush precision.
    gold = "salaries"
    pred = "Producers and merchants should receive salaries for the time they spend making films and music [1]."
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is True


def test_sizeof_span_inside_sentence_is_accurate():
    gold = "sizeof()"
    pred = "The C++ Tutorials document recommends using the `sizeof()` function to find the size of all primitive data types [1]."
    sc = score_answer(pred, gold, THR)
    assert sc["accurate"] is True


def test_operator_only_gold_is_accurate_when_symbols_appear():
    cases = [
        ("~", "The `~` operator is used to perform a bitwise ones Complement [1]."),
        ("?", "The conditional operator is represented by the symbol `? :` [1]."),
        ("+, -, *, /, ^", "The symbols listed for Arithmetic Operators are +, -, *, /, and ^ [1]."),
    ]
    for gold, pred in cases:
        sc = score_answer(pred, gold, THR)
        assert sc["accurate"] is True, gold
        assert sc["f1"] == 0.0, gold  # punct-strip still empties these golds


def test_ocr_question_mark_vs_two_stays_wrong():
    # Token-subset after punct-strip would hide this. Span match must not.
    gold = "int a = (b > c) ? b : c;"
    pred = (
        "The syntax provided for the conditional operator example involving "
        "variables a, b, and c is `int a = (b > c) 2. b : c;` [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is False


def test_wrong_chart_number_stays_wrong():
    gold = "3.67"
    pred = "The unemployment rate for North Africa was 12.5 percent in both 2014 and 2015 [1, 3]."
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_dropped_modifier_stays_wrong():
    gold = "street movies about science"
    pred = "The friend from a poor family downloads movies about science [1]."
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_ocr_europe_union_matches_european_union():
    gold = "Europe Union"
    pred = "The European Union (EU) experienced a tiny increase in unemployment from 2014 to 2015 [1]."
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is True


def test_long_gold_paraphrase_is_accurate():
    gold = (
        "to help artists get money they deserve and to have enough funds "
        "to make a quality product"
    )
    pred = (
        "The primary reason for the existence of intellectual property laws "
        "regarding music books and films is to ensure that artists receive "
        "the money they deserve and have enough funds to continue making "
        "quality products by ensuring they get paid when their products sell [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is True


def test_wrong_sentence_paraphrase_stays_wrong():
    gold = (
        "spreading private copies is illegal and deeply impacts on music "
        "and film industry"
    )
    pred = (
        "The author agrees with the stance of supporting musicians and film "
        "producers (by buying original works or books) because they play a "
        "very important part in the modern world [1]."
    )
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_plural_and_buy_stem_match_live_wraps():
    cases = [
        (
            "integers, characters, floating point number and string",
            "C++ supports several kinds of literal constants, including integers, characters, floating point numbers, and strings [1].",
        ),
        (
            "buying original or books in the cinema",
            "The suggested way to support musicians and film producers is for people to buy original works or books in the cinema [1].",
        ),
        (
            "movies and songs will start becoming worse",
            "The predicted consequence is that movies and songs will become worse [1].",
        ),
        (
            "it is illegal",
            "The author believes that sharing music or films on the internet is illegal [1].",
        ),
        (
            "&& (AND operator), || (OR operator), and ! (NOT operator)",
            "The three logical operators listed are 1) && (AND operator), 2) || (OR operator), and 3) ! (NOT operator) [1].",
        ),
    ]
    for gold, pred in cases:
        sc = score_answer(pred, gold, THR)
        assert sc["accurate"] is True, gold


def test_live_ip_without_help_or_make_stays_wrong():
    gold = (
        "to help artists get money they deserve and to have enough funds "
        "to make a quality product"
    )
    pred = (
        "The primary reason for the existence of intellectual property laws "
        "is to ensure that artists receive the money they deserve for their "
        "work and to provide them with enough funds for their living and for "
        "creating quality products [1]."
    )
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_holdout_they_should_be_punished_is_accurate():
    gold = "they should be punished"
    pred = (
        "People who take work without payment should be punished, as the "
        "action is described as a form of theft [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is True


def test_holdout_access_specifiers_or_vs_and_is_accurate():
    gold = "private, public or Protected"
    pred = (
        "The three possible access specifiers for a class in C++ are "
        "private, public, and protected [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["accurate"] is True


def test_holdout_when_it_is_instantiated_is_accurate():
    gold = "when it is instantiated"
    pred = (
        "Memory is allocated when an object is instantiated (i.e., when an "
        "object is created), whereas no memory is allocated when a class "
        "is defined [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["f1"] < THR
    assert sc["accurate"] is True


def test_holdout_midlevel_cpp_tail_is_accurate():
    gold = "We can do both Systems Programming and build large-scale user application"
    pred = (
        "C++ is considered a mid-level programming language because it "
        "allows you to perform both Systems Programming and build "
        "large-scale user applications [1]."
    )
    sc = score_answer(pred, gold, THR)
    assert sc["accurate"] is True


def test_holdout_concerts_vs_shows_stays_wrong():
    gold = "concerts"
    pred = (
        "Musicians and producers receive a large amount of money from "
        "participating in shows, programs, and advertisements [1]."
    )
    assert score_answer(pred, gold, THR)["accurate"] is False


def test_holdout_chart_percent_mismatch_stays_wrong():
    assert score_answer("2% [1].", "12 per cent", THR)["accurate"] is False
    assert score_answer("47% [2]", "35%", THR)["accurate"] is False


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
