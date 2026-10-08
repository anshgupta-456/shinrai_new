"""Circled numerals in a notes block number NOTES, not parts.

MEASURED 2026-09-12 on the 80 x 80 flange. Its title block carries

    | **注意事項 (Notes)** | ① 角部はバリ取りの事 (Remove burrs at corners) |
    | **②**               | (Empty)                                       |

Two circled numerals, so the "two or more ①…⑩ anywhere means several parts" rule fired
and a single-part drawing was blocked as `multi_part_drawing` — a hard blocker on a part
that had just come out right. Worse, it fired only SOMETIMES: whether the doc lane
transcribes both markers varies from run to run, so the same PDF passed one minute and
blocked the next, which is the least useful way for a gate to behave.

A numeral on a line that announces notes is numbering a note. Everything else about the
rule stands, including the circled numerals that really do label parts.
"""
from __future__ import annotations

import pytest

from factory_kernel.verify import _count_labeled_parts

FLANGE_NOTES = (
    "| **品名** | 25A (Pシリーズ) 自動弁用 - 特殊フランジ板 |\n"
    "| **注意事項 (Notes)** | ① 角部はバリ取りの事 (Remove burrs at corners) |\n"
    "| **②** | (Empty) |\n"
)


def test_the_flange_is_one_part() -> None:
    assert _count_labeled_parts(FLANGE_NOTES) < 2, "a notes list is not a parts list"


@pytest.mark.parametrize("heading", ["注意事項", "備考", "注記", "Notes", "NOTE", "Remarks"])
def test_every_way_a_sheet_announces_notes(heading: str) -> None:
    text = f"| **{heading}** | ① first note |\n| **②** | second note |\n"
    assert _count_labeled_parts(text) < 2, heading


def test_circled_numerals_that_really_label_parts_still_count() -> None:
    assert _count_labeled_parts("① 取付板\n② カバー") == 2


def test_a_sheet_with_both_counts_only_the_parts() -> None:
    """The notes line is dropped; the part lines beside it are not."""
    text = "注意事項 ① バリ取りの事\n② 取付板\n③ カバー\n"
    assert _count_labeled_parts(text) == 2


def test_the_word_part_spelling_is_unaffected() -> None:
    assert _count_labeled_parts("## 3.1. Part 1: A\n## 3.2. Part 2: B\n## 3.3. Part 3: C") == 3


def test_a_note_heading_does_not_swallow_a_part_on_its_own_line() -> None:
    """Only the announcing line loses its numbering, not the whole document."""
    text = "Notes: ① deburr all edges\n\n① BRACKET\n② COVER\n"
    assert _count_labeled_parts(text) == 2


def test_a_numbered_list_of_holes_is_not_a_parts_list() -> None:
    """MEASURED 2026-09-24 on 7098-260302-1668-TN: the doc lane listed one plate's three
    holes as numbered lines, and the flat plate was blocked as a three-part sheet."""
    text = (
        "- **Hole Locations**:\n"
        "  1. **Top-left hole**:\n     - X: `65 mm` from left edge\n"
        "  2. **Bottom-left hole**:\n     - X: `65 mm` from left edge\n"
        "  3. **Right hole**:\n     - X: `285 mm` from left edge\n"
    )
    assert _count_labeled_parts(text) < 2


def test_a_numbered_parts_list_still_counts() -> None:
    assert _count_labeled_parts("1. Base plate\n2. Rib\n3. Cover\n") == 3


def test_a_numbered_list_of_positions_is_not_a_parts_list() -> None:
    """MEASURED 2026-09-25 on 7098-260302-1668-TN: the same holes listed by where they
    are, without the word -- `1. Bottom-left: (65, 10)`."""
    text = ("1. Bottom-left: (65, 10)\n2. Top-left: (65, 60)  [since 10 + 50 = 60]\n"
            "3. Top-right: (285, 145)\n")
    assert _count_labeled_parts(text) < 2
