"""The two places that count numbered lines as parts must count the same lines.

`part_family._MULTI` (classifies a sheet before Pipeline A) and
`verify._LABELED_PART_LINE` (checks the model after it) are the same question asked
twice, and on 2026-09-13 they gave the same wrong answer on 590-260625-9253-MH -- a
dimension at the start of a line and two ASCII rulers, counted as three parts -- and
were fixed one at a time. The lesson is written above `_expected_holes` in the
constraint graph: one counter, not three. Until they share code, this holds them to one
answer.
"""
from __future__ import annotations

import pytest

from engineering_parser.part_family import _MULTI
from factory_kernel.verify import _LABELED_PART_LINE

LINES = [
    ("50.0\n", 0),                       # a dimension, not item fifty
    ("      40.0\n", 0),
    ("40.  ----------\n", 0),            # a ruler in an ASCII table
    ("1. ブラケット 2個\n", 1),           # a part
    ("2) Base plate 60x90 t3\n", 1),
    ("3、部品C\n", 1),
    ("12.5 mm\n", 0),
    ("7. Cover\n", 1),
    ("## 1. Title Block\n", 0),          # a markdown heading
]


@pytest.mark.parametrize("line,expected", LINES)
def test_they_agree(line: str, expected: int) -> None:
    a = len(_MULTI.findall(line))
    b = len(_LABELED_PART_LINE.findall(line))
    assert a == b == expected, (line, a, b)
