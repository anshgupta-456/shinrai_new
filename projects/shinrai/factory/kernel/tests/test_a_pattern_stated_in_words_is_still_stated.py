"""When the sheet states its holes in PROSE, say so -- but do not invent them.

MEASURED 2026-09-14 on 452-260702-100-KS-452. Once every page got a share of the text
budget, the doc lane's own description of page 1 became visible for the first time:

    ### Hole Pattern (6 holes)
    - **Arrangement:** 12 holes arranged in a rectangular perimeter pattern.
    - **Hole Spacing (Top/Bottom):** 80 mm between adjacent holes.
    - **Hole Positioning:** Top row: 3 holes / Bottom row: 3 holes

The VLM emitted ZERO hole features for those crops, a later repair placed one from a
pitch, and the job shipped `errors: none`. The operator was told nothing: a sheet that
says twelve holes in plain words modelled two, quietly.

`_expected_feature_count` is deliberately NOT taught these numbers. It feeds
`constraint_graph._repair_hole_count`, which exists to satisfy the verifier's count and
lays holes out in a ROW to reach it -- measured 2026-09-12 on an 80 x 80 flange, twelve
holes invented at positions nobody read. A count without positions is not geometry, so
this reports and does not build.

The number is the LARGEST stated: a pattern names its total and then breaks it down by
row (`12 ... top row: 3 ... bottom row: 3`), so the rows are parts of the total.
"""
from __future__ import annotations

import pytest

from factory_kernel.hole_pattern import stated_hole_count_in_words

#: Page 1 of the fax, as the doc lane described it.
KS452_PAGE1 = (
    "### Hole Pattern\n"
    "- **Arrangement:** 12 holes arranged in a rectangular perimeter pattern.\n"
    "- **Hole Spacing (Top/Bottom):** 80 mm between adjacent holes.\n"
    "- **Hole Positioning:**\n  - Top row: 3 holes\n  - Bottom row: 3 holes\n"
)


def test_the_total_is_read_from_the_prose() -> None:
    out = stated_hole_count_in_words(KS452_PAGE1)
    assert out is not None, "the sheet says twelve in plain words"
    assert out[0] == 12, out


def test_a_parenthesised_count_is_read() -> None:
    out = stated_hole_count_in_words("### Hole Pattern (6 holes)")
    assert out is not None and out[0] == 6, out


def test_the_rows_do_not_outrank_the_total() -> None:
    """`top row: 3` is part of the twelve, not a competing claim."""
    assert stated_hole_count_in_words(KS452_PAGE1)[0] == 12


def test_a_spacing_is_not_a_count() -> None:
    """`80 mm between adjacent holes` states a pitch. The digits are not next to the
    word, and nothing here may read them as a quantity."""
    assert stated_hole_count_in_words(
        "- **Hole Spacing (Top/Bottom):** 80 mm between adjacent holes.") is None


def test_one_hole_is_not_a_pattern() -> None:
    assert stated_hole_count_in_words("1 hole in the centre") is None


def test_prose_without_a_number_states_nothing() -> None:
    assert stated_hole_count_in_words("Holes to be confirmed by the customer.") is None
    assert stated_hole_count_in_words("") is None


def test_an_absurd_count_is_refused() -> None:
    """The same bound every other hole reader carries: a drilled pattern, not a page
    number that happened to sit beside the word."""
    assert stated_hole_count_in_words("500 holes") is None


def test_the_japanese_form_reads_too() -> None:
    for text, want in (("12個の穴", 12), ("穴 6 個", 6)):
        out = stated_hole_count_in_words(text)
        assert out is not None and out[0] == want, (text, out)


def test_the_evidence_is_the_text_that_said_so() -> None:
    out = stated_hole_count_in_words(KS452_PAGE1)
    assert "12" in out[1], out


def test_the_counter_that_builds_holes_is_untouched() -> None:
    """The guard that matters. `_expected_feature_count` drives `_repair_hole_count`,
    which lays holes out in a row to reach the number it is given. Prose must never
    reach it, or a sheet describing twelve holes grows twelve invented ones."""
    from factory_kernel.verify import _expected_feature_count

    assert _expected_feature_count(KS452_PAGE1) == 0, (
        "a prose count must not become a build target"
    )


def _plate_ir(holes):
    from factory_kernel.ir import parse_sketch_ir

    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 308.0, "height": 308.0}],
        "features": holes, "dimensions": [], "ops": [],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


TWO_HOLES = [
    {"kind": "hole", "id": "h1", "center": [88.0, 46.0], "diameter": 6.0},
    {"kind": "hole", "id": "h2", "center": [162.0, 120.0], "diameter": 6.0},
]


def test_the_operator_is_told_the_pattern_was_only_described() -> None:
    """KS-452 as it shipped: twelve described, two placed, `errors: none`."""
    from factory_kernel.verify import verify_sketch_ir

    report = verify_sketch_ir(_plate_ir(TWO_HOLES), ocr_text=KS452_PAGE1)
    codes = [i.code for i in report.issues]
    assert "holes_described_not_placed" in codes, codes


def test_it_does_not_block_the_build() -> None:
    """Always-emit: the model still ships, the operator is warned."""
    from factory_kernel.verify import verify_sketch_ir

    report = verify_sketch_ir(_plate_ir(TWO_HOLES), ocr_text=KS452_PAGE1)
    said = [i for i in report.issues if i.code == "holes_described_not_placed"]
    assert said and said[0].severity == "warn", [(i.code, i.severity) for i in report.issues]


def test_a_sheet_whose_holes_were_placed_stays_quiet() -> None:
    """Twelve described and twelve modelled is not a defect."""
    from factory_kernel.verify import verify_sketch_ir

    twelve = [{"kind": "hole", "id": f"h{i}", "center": [20.0 * (i + 1), 30.0],
               "diameter": 13.0} for i in range(12)]
    report = verify_sketch_ir(_plate_ir(twelve), ocr_text=KS452_PAGE1)
    assert "holes_described_not_placed" not in [i.code for i in report.issues]


def test_it_does_not_double_up_on_the_hard_underfit() -> None:
    """When a real callout already said so, the hard gate owns the message."""
    from factory_kernel.verify import verify_sketch_ir

    report = verify_sketch_ir(_plate_ir(TWO_HOLES), ocr_text=KS452_PAGE1 + "\n12-Ø13\n")
    codes = [i.code for i in report.issues]
    assert "feature_count_underfit" in codes, codes
    assert "holes_described_not_placed" not in codes, codes


#: BIN-596 as the doc lane writes it: a total, then two DIAMETER callouts in the
#: Japanese form `φ5穴` -- "a φ5 hole", which `_STATED_HOLE` has always read as a size.
BIN596 = (
    "*   **Total Holes:** 3\n"
    "*   **Center Hole:** Diameter 5 mm (φ5穴)\n"
    "*   **Top & Bottom Holes:** Diameter 4 mm (φ4穴)\n"
)


def test_a_diameter_in_the_japanese_form_is_not_a_count() -> None:
    """MEASURED 2026-09-14: this read `φ5穴` as "5 holes" and put a warning on
    596-260702-3147-BIN, a drawing that was correct -- taking it from 1.0 to 0.9.

    `φ5穴` is one hole of 5 mm. The digits belong to the ring in front of them, and
    every other reader in this file already knows that."""
    assert stated_hole_count_in_words("φ5穴") is None
    assert stated_hole_count_in_words("(φ4穴)") is None
    assert stated_hole_count_in_words(BIN596) is None


def test_a_correct_drawing_is_not_warned_about() -> None:
    from factory_kernel.verify import verify_sketch_ir

    one = [{"kind": "hole", "id": "h1", "center": [15.0, 5.2], "diameter": 4.0}]
    report = verify_sketch_ir(_plate_ir(one), ocr_text=BIN596)
    assert "holes_described_not_placed" not in [i.code for i in report.issues]


def test_the_other_phi_spellings_are_refused_too() -> None:
    for text in ("Ø6穴", "ø12穴", "Φ8 穴"):
        assert stated_hole_count_in_words(text) is None, text


def test_the_ring_is_found_even_with_a_space_after_it() -> None:
    """A fax spaces a callout as readily as not. `φ 5穴` is still one 5 mm hole, and
    a one-character look back sees only the space."""
    for text in ("φ 5穴", "Ø 12穴", "φ  8穴"):
        assert stated_hole_count_in_words(text) is None, text


def test_a_real_prose_count_still_reads() -> None:
    """The guard must not silence the case this was written for."""
    assert stated_hole_count_in_words(KS452_PAGE1)[0] == 12
