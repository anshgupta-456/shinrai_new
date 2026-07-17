"""Eval-harness scorer gate: bigram recall is order-insensitive, NFKC/space
normalized, and non-vacuous (shuffled text scores near zero)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "ja_eval", Path(__file__).resolve().parents[1] / "eval" / "ja_eval.py"
)
ja_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ja_eval)

JA = "信頼は一日にして成らず。シンライは日本企業のためのオンプレミスAIワークスペースである。"


def test_identity_is_one():
    assert ja_eval.bigram_recall(JA, JA) == 1.0


def test_order_insensitive():
    sentences = JA.split("。")
    reordered = "。".join(reversed([s for s in sentences if s])) + "。"
    assert ja_eval.bigram_recall(JA, reordered) > 0.9


def test_whitespace_and_width_normalized():
    spaced = " ".join(JA)  # OCR-style spacing
    assert ja_eval.bigram_recall(JA, spaced) == 1.0
    assert ja_eval.bigram_recall("ＡＢＣ１２３", "ABC123") == 1.0  # NFKC


def test_non_vacuous_against_unrelated_text():
    other = "全く関係のない文章がここに並んでいます。気象庁は明日の降水確率を発表した。"
    assert ja_eval.bigram_recall(JA, other) < 0.2


def test_partial_recall_scales():
    half = JA[: len(JA) // 2]
    r = ja_eval.bigram_recall(JA, half)
    assert 0.3 < r < 0.7


def test_empty_gt_is_one_empty_hyp_is_zero():
    assert ja_eval.bigram_recall("", "anything") == 1.0
    assert ja_eval.bigram_recall(JA, "") == 0.0