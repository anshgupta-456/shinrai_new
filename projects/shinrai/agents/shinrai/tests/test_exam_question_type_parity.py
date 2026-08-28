"""test_exam_question_type_parity — the mint summary and the shared contract
must read one paper the same way.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`_item_type` in exam_publish.py and `questionTypeOf` in
shared/educationContract.ts are two copies of one rule. They drifted: Python
matched only "___", so a Japanese blank —「明治維新は（　）年に始まった。」— was
`short_answer` in the summary on the approval card the teacher seals and
`fill_blank` on the published record. The teacher was shown two different
papers and asked to sign one.

Both sides now assert against shared/exam-question-type-cases.json. The TS half
lives in BE/tests/unit/examPaper.test.mts. Change the rule in one language and
the other language's gate goes red.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Same bootstrap as test_tool_search_diet.py: the mint tools register against
# hermes's own registry, so hermes must be importable before `shinrai.tools` is.
_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shinrai.tools.exam_publish import _item_type, _paper_bits  # noqa: E402

CASES_PATH = _AGENTS.parent / "shared" / "exam-question-type-cases.json"


def _cases():
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    return [(c["q"], c["type"], c["why"]) for c in data["cases"]]


def test_the_shared_fixture_is_reachable_and_non_trivial():
    """A fixture that silently fails to load would make every case vacuous."""
    cases = _cases()
    assert len(cases) >= 20
    assert {t for _, t, _ in cases} >= {
        "mcq",
        "true_false",
        "fill_blank",
        "short_answer",
    }


@pytest.mark.parametrize("q,expected,why", _cases())
def test_item_type_matches_the_shared_contract(q, expected, why):
    assert _item_type(q) == expected, why


def test_the_japanese_blank_forms_are_the_regression_this_pins():
    """Named explicitly: these four were the live drift, not hypotheticals."""
    for stem in (
        "明治維新は（　）年に始まった。",
        "光合成は【　】で行われる。",
        "空欄に適切な語を入れなさい。",
        "The capital of Japan is (   ).",
    ):
        assert _item_type({"stem": stem}) == "fill_blank", stem


def test_summary_bits_report_the_same_types_it_infers():
    """The card summary is the surface the drift was visible on."""
    paper = json.dumps(
        [
            {"stem": "明治維新は（　）年に始まった。", "points": 4},
            {"stem": "光合成とは何か。", "choices": ["呼吸", "糖の生成"], "points": 6},
        ]
    )
    bits = _paper_bits(paper)
    assert "2 questions" in bits
    assert "1 fill blank" in bits
    assert "1 mcq" in bits
    assert "10 pts" in bits


def test_a_paper_with_one_unpriced_item_reports_no_total():
    """A partial total is worse than none — it reads as the paper's real marks."""
    paper = json.dumps([{"stem": "a", "points": 4}, {"stem": "b"}])
    assert not any(b.endswith("pts") for b in _paper_bits(paper))
