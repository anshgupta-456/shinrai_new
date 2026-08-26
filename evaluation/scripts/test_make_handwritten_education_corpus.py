"""test_make_handwritten_education_corpus.py — blank items cannot invite marks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The handwritten gold labels one item `blank` with expected 0 because the
notebook page has writing. A prompt that says "only award marks if truly
blank" contradicts "Blank → 0" and led the live grader to quote the essay
and award 4 (hw-science-08-q5). The generator must tell the agent to award
exactly 0 and not treat other writing as this answer.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_handwritten_education_corpus import build_items  # noqa: E402


def test_blank_item_awards_exactly_zero_and_does_not_invite_marks():
    gold = "people spend a lot of time on gadgets like tablets smartphones etc they can cause health problems"
    _, expected, rubric = build_items("hw-test", gold, random.Random(1))
    blanks = [e for e in expected if e.outcome == "blank"]
    assert blanks, "cohort always includes one unanswered item"
    assert all(e.expected_min == 0 and e.expected_max == 0 for e in blanks)
    assert "Award exactly 0" in rubric
    assert "only award marks if truly blank" not in rubric
    assert "Do not quote other writing" in rubric


def test_exclude_from_skips_already_used_pages(tmp_path: Path):
    attr = tmp_path / "ATTRIBUTION.txt"
    attr.write_text("hw-english-01: already_used.jpg subject=english\n", encoding="utf-8")
    from make_handwritten_education_corpus import parse_used_filenames, select_pages

    skip = parse_used_filenames(attr)
    assert "already_used.jpg" in skip
    gold = {
        "already_used.jpg": "obesity essay paragraph about freelance work and gadgets",
        "fresh_page.jpg": "obesity essay paragraph about freelance work and gadgets extra words here for tokens",
    }
    picked = select_pages(gold, 1, random.Random(0), skip)
    assert picked
    assert all(name != "already_used.jpg" for name, _, _ in picked)
