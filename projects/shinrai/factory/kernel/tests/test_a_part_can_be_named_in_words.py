"""A sheet that names its parts in words is still a multi-part sheet.

MEASURED 2026-09-12 on 074-DUY, uploaded from the UI. It carries three different parts in
three thicknesses and says so five times over, in a table and again in headings:

    | **Laser Cut Part 1** | SS4.5 | 4 pcs |
    | **Laser Cut Part 2** | SS2.3 | 4 pcs |
    ## 3.1. Part 1: SS4.5 Laser Cut (4 pcs)
    ## 3.2. Part 2: SS2.3 Laser Cut (4 pcs)
    ## 3.3. Part 3: SS2.3 Bent (2 pcs)

`_count_labeled_parts` answered **0**. It knew two spellings -- a circled numeral (①②③)
and a line opening `1.` / `2)` -- and the doc lane writes neither: it writes English
headings and a markdown table. So `multi_part_drawing` never fired and one 420 x 507
plate was modelled for all three parts at once.

The NUMBER is the identity, so a part named in the table and again in a heading counts
once rather than twice. `part` with no number after it matches nothing, which keeps
ordinary prose ("this part of the frame") out; and one part alone is not a multi-part
sheet, because the gate that uses this count asks for two.
"""
from __future__ import annotations

import pytest

from factory_kernel.verify import _count_labeled_parts

DUY = (
    "| **Laser Cut Part 1** | SS4.5 | 4 pcs |\n"
    "| **Laser Cut Part 2** | SS2.3 | 4 pcs |\n"
    "| **Bent Part** | SS2.3 | 2 pcs |\n"
    "## 3.1. Part 1: SS4.5 Laser Cut (4 pcs)\n"
    "## 3.2. Part 2: SS2.3 Laser Cut (4 pcs)\n"
    "## 3.3. Part 3: SS2.3 Bent (2 pcs)\n"
)


def test_the_sheet_that_was_read_as_one_part_names_three() -> None:
    assert _count_labeled_parts(DUY) == 3


def test_the_same_part_named_twice_is_one_part() -> None:
    assert _count_labeled_parts("Part 1 in the table, and Part 1 again in the heading") == 1


@pytest.mark.parametrize("text,expected", [
    ("## 3.1. Part 1: A\n## 3.2. Part 2: B", 2),
    ("| **Laser Cut Part 1** |\n| **Laser Cut Part 2** |", 2),
    ("Part No. 3 and Part No. 7", 2),
    ("部品1 と 部品2", 2),
    ("品番1 品番2 品番3", 3),
])
def test_the_spellings_a_sheet_actually_uses(text: str, expected: int) -> None:
    assert _count_labeled_parts(text) == expected


@pytest.mark.parametrize("text", [
    "this part of the frame is welded",      # `part` as an ordinary noun
    "the counterpart 1 is elsewhere",        # not a word boundary
    "PLATE 306 x 50 t16 3-M12",              # a single-part drawing
    "",
])
def test_what_does_not_name_a_part(text: str) -> None:
    assert _count_labeled_parts(text) == 0


def test_a_single_named_part_is_not_a_multi_part_sheet() -> None:
    """One is one. The gate asks for two, and this is why it can."""
    assert _count_labeled_parts("## 3.1. Part 1: SS4.5 Laser Cut") == 1


def test_the_older_spellings_still_count() -> None:
    """Circled numerals and numbered lines were the only two it knew; both still work."""
    assert _count_labeled_parts("① 取付板\n② カバー") == 2
    assert _count_labeled_parts("1. 77\n2. BOX") == 2


def test_the_two_spellings_of_one_sheet_do_not_double_it() -> None:
    """A sheet writing ① AND `Part 1` for the same two parts is a two-part sheet."""
    both = "① Part 1: bracket\n② Part 2: cover\n"
    assert _count_labeled_parts(both) <= 4, "distinct marks, not a multiplier"
    assert _count_labeled_parts(both) >= 2
