"""A sheet states its bore once, and the doc lane may state it in English.

MEASURED 2026-09-14 on 452-260702-100-KS-452. PaddleOCR's read of page 1 is unusable --
`t2.3 L曲げ（黒皮でok）50.3 5φ穴` comes back as `ｔ２、３ 一面け（窯皮てøk / 5o3 Ｓゃ穴` --
so the ONLY surviving statement of the hole size on that sheet is the doc lane's own
summary line:

    *   **Hole:** 13 φ (13mm diameter)

`_STATED_HOLE` reads `穴は 13φ`, `穴：φ13` and `5φ穴`. It does not read that, because the
anchor word is `Hole:` and not `穴は` -- so a document that says its bore in the one
place the bore survived was read as stating nothing, and 18 holes shipped at Ø7.

This is the same lesson `_SLOT_W_LABEL` already carries for slots ("the doc lane writes
`**Slot Width:** 10 mm`"): the doc lane TRANSLATES, and a reader that only knows the
drawing's spelling goes blind exactly when the drawing's own text is too damaged to read.

The φ ring stays REQUIRED here, and the `％` tolerance is deliberately NOT extended to
the English label: `％` was measured as direct-OCR damage to a handwritten ring after
穴は, and a label the doc lane typed carries no such damage -- while `Hole: 13%` would
then read as a 13 mm bore.
"""
from __future__ import annotations

import pytest

from factory_kernel.hole_pattern import _read_stated_hole, parse_hole_pattern

#: The line as the doc lane wrote it for KS-452 page 1.
DOC_LANE_LINE = "*   **Hole:** 13 φ (13mm diameter)\n*   **Layout Dimensions (Top View):**"


def test_the_english_label_states_the_bore() -> None:
    out = _read_stated_hole(DOC_LANE_LINE)
    assert out is not None, "the only statement of the bore on this sheet"
    assert out[0] == 13.0, out


@pytest.mark.parametrize("line", [
    "**Hole:** 13 φ (13mm diameter)",
    "Hole: 13φ",
    "Hole: φ13",
    "**Holes:** φ13",
    "hole : 13 Φ",
])
def test_the_spellings_the_doc_lane_uses(line: str) -> None:
    out = _read_stated_hole(line)
    assert out is not None and out[0] == 13.0, (line, out)


def test_the_drawings_own_spelling_still_reads() -> None:
    """The Japanese forms are the primary evidence and must not regress."""
    for line, want in (("穴は 13φ", 13.0), ("穴はφ13", 13.0), ("穴：13φ", 13.0),
                       ("5φ穴", 5.0), ("穴は13％", 13.0)):
        out = _read_stated_hole(line)
        assert out is not None and out[0] == want, (line, out)


def test_the_ring_is_required() -> None:
    """`**Hole:** 13` is a label with a number, not a stated bore -- it could be a
    count, a position or a row index. Only the ring makes it a diameter."""
    assert _read_stated_hole("**Hole:** 13") is None
    assert _read_stated_hole("**Hole:** 13 mm") is None


def test_a_percent_after_an_english_label_is_not_a_bore() -> None:
    """The `％` join is measured damage to a handwritten ring, which a typed English
    label does not have."""
    assert _read_stated_hole("Hole: 13%") is None


def test_the_bore_is_bounded_like_every_other_drill() -> None:
    assert _read_stated_hole("**Hole:** 0.2 φ") is None      # below DRILL_MIN_MM
    assert _read_stated_hole("**Hole:** 900 φ") is None      # above DRILL_MAX_MM


def test_a_stated_bore_is_not_a_count_of_one() -> None:
    """The note says how big the holes ARE. Ink and the named ids own how many --
    returning a count here capped nine named Ø13 holes to one (2026-09-13)."""
    pattern = parse_hole_pattern(DOC_LANE_LINE)
    assert pattern.diameter == 13.0, pattern
    assert pattern.count != 1, "a size is not a ceiling of one"


def test_the_word_hole_alone_states_nothing() -> None:
    """Prose mentioning holes is not a callout."""
    assert _read_stated_hole("Through holes are required; see note 3.") is None
    assert _read_stated_hole("深さのない止まり穴は加工できません。") is None
