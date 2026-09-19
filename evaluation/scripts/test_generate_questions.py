"""test_generate_questions.py — gold span must appear in OCR source."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_questions import _answer_in_source


def test_answer_in_source_accepts_verbatim_span():
    src = "Kailash Joshi C++ Tutorials logical operators && || !"
    assert _answer_in_source("Kailash Joshi", src) is True


def test_answer_in_source_rejects_logo_not_in_ocr():
    src = "Kailash Joshi C++ Tutorials logical operators && || !"
    assert _answer_in_source("Camlin", src) is False
    assert _answer_in_source("BECO", src) is False


def test_answer_in_source_accepts_operator_only():
    src = "Bitwise ones Complement Operator (~)"
    assert _answer_in_source("~", src) is True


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
    raise SystemExit(_run_all())
