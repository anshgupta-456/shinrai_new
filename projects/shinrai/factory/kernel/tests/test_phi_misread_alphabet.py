"""How OCR spells a diameter it could not read, and why two readers must agree.

MEASURED 2026-09-10, normaldrawing_1. The sheet calls out 4-φ13 and 2-φ10; OCR returns
"$13" and "$3". A dollar sign and a capital O are the two substitutions these faxes make
for φ, and neither reader knew about them: the callout came back as a bare LINEAR, so a
hole became an outline number and the part lost its holes.

There are two readers and they had drifted apart — merge._RE_DIAMETER for a lone callout
and hole_pattern._COUNT_DIA / _GRID_DIA for the "n-φd" and "nxm-φd" forms. A symbol known
to one and not the other means the same callout parses as a diameter in one place and a
number in the other, which is how a hole silently becomes a dimension.
"""
from __future__ import annotations

import pytest

from factory_kernel.hole_pattern import _COUNT_DIA, _GRID_DIA
from factory_kernel.merge import parse_ocr_dimensions


def _dias(text: str) -> list[float]:
    return [d.value for d in parse_ocr_dimensions(text) if d.kind == "diameter"]


@pytest.mark.parametrize("text,want", [
    ("O13", 13.0),      # bare O is guarded and measured clean on this corpus
    ("\u03c613", 13.0),  # the real thing still works
])
def test_a_lone_callout_reads_as_a_diameter(text: str, want: float) -> None:
    assert want in _dias(text)


@pytest.mark.parametrize("text", ["US$50", "x$5", "No. 1393", "NO. 5334", "no10"])
def test_what_must_never_become_a_hole(text: str) -> None:
    """A price and a fax header are not diameters.

    `$` is guarded against a preceding letter or digit and `O` against a preceding
    letter, which is what keeps "No. 1393" from inventing a 1393 mm hole. Both strings
    are in this corpus.
    """
    assert _dias(text) == []


@pytest.mark.parametrize("text,count,dia", [
    ("4-$13", "4", "13"),      # normaldrawing_1
    ("2-$10", "2", "10"),
    ("4-O13", "4", "13"),
    ("4-\u03c613", "4", "13"),
])
def test_the_n_phi_callout_reads_the_same_way(text: str, count: str, dia: str) -> None:
    m = _COUNT_DIA.search(text)
    assert m is not None and m.groups() == (count, dia)


def test_the_grid_callout_reads_the_same_way() -> None:
    m = _GRID_DIA.search("2x3-$6")
    assert m is not None and m.groups() == ("2", "3", "6")


def test_lowercase_o_is_never_a_hole_in_either_reader() -> None:
    """Case matters: `o` is a letter in ordinary words, `O` beside a number is a symbol."""
    assert _COUNT_DIA.search("4-o13") is None
    assert _dias("no10") == []


def test_the_two_contexts_agree_where_they_should_and_differ_where_measured() -> None:
    """The drift was the bug, so pin the alphabets — including where they diverge.

    Unambiguous symbols work everywhere. `O` works bare because its guard is strong and
    it produced no false reading anywhere in the corpus. `$` is anchored-only because it
    produced two: a diameter 1 out of "$1：+!+77-9" on 3d_3_1, and a diameter 3 on a
    sheet whose second callout is 10.
    """
    for sym in ("φ", "O"):
        assert _COUNT_DIA.search(f"4-{sym}13") is not None, sym
        assert 13.0 in _dias(f"{sym}13"), sym
    # `$` reads after a count prefix, and never on its own.
    assert _COUNT_DIA.search("4-$13") is not None
    assert _dias("$13") == []


@pytest.mark.parametrize("text,want", [
    ("DIA 8", 8.0),        # was linear: the \s* sat on one alternative only
    ("DIA8", 8.0),
    ("D = 6", 6.0),
    ("\u76f4\u5f84 20", 20.0),
    ("\u03c6 13", 13.0),
    ("O 10", 10.0),
])
def test_a_space_between_the_symbol_and_the_number(text: str, want: float) -> None:
    """OCR puts a space almost anywhere, and every spelling has to survive it.

    The `\s*` used to be attached to the symbol alternative alone, so `DIA 8` — a
    perfectly ordinary callout — came back as a bare linear 8.
    """
    assert want in _dias(text)


@pytest.mark.parametrize("text", ["No. 1393", "NO 1393", "US$ 50", "no 10"])
def test_the_guards_survive_the_spacing_fix(text: str) -> None:
    """Widening the whitespace must not widen what counts as a symbol."""
    assert _dias(text) == []
