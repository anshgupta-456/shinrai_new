"""What the reader must get right on RK01-00-002, a real customer drawing.

The sheet is a 38 x 80 x 3 SUS304 plate named 取付金具 (glossed "Mounting Bracket"),
with four holes -- `2-Ø6` and `2-M5用皿モミ` -- and `4-R3` corners. Three separate
readers were wrong about it on 2026-09-11 and each wrongness reached the operator as
an instruction to go and fix something that was already correct.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import bend_evidence
from factory_kernel.ir_from_constraints import pitch_for_axis
from factory_kernel.verify import _callout_token, _expected_feature_count

# The doc lane writes a callout and then glosses it, in the same sentence.
GLOSSED = """
*   **Corner Radius:** 4-R3 (4 x R3)
*   **Top Hole:** 2-Ø6 (2 x Ø6)
*   **Center Hole:** 2-M5用皿ネジ (2 x M5 Flat Head Screw)
"""


def test_a_callout_and_its_own_gloss_are_one_statement() -> None:
    assert _callout_token("2-Ø6") == _callout_token("2 x Ø6")
    assert _callout_token("4-R3") == _callout_token("4 x R3")
    assert _callout_token("2-M5") == _callout_token("2 X M5")


def test_different_sizes_stay_different_callouts() -> None:
    """The de-duplication must not merge a sheet's two hole sizes into one."""
    assert _callout_token("2-Ø6") != _callout_token("2-Ø8")
    assert _callout_token("2-M5") != _callout_token("2-M12")
    assert _expected_feature_count("4-Ø6 and 2-Ø10") == 6


def test_the_glossed_sheet_expects_four_holes_not_eight() -> None:
    """`2-Ø6 (2 x Ø6)` is two holes. Counting the gloss too demanded eight."""
    assert _expected_feature_count(GLOSSED) == 4


def test_a_radius_is_still_not_a_hole() -> None:
    assert _expected_feature_count("4-R3 (4 x R3)") == 0


def test_sheet_metal_names_a_material_lane_not_an_operation() -> None:
    """A flat blank is sheet metal too -- tests/test_flat_sheet_is_not_bent.py."""
    assert bend_evidence("Sheet Metal Part") is None
    assert bend_evidence("板金 t1.6") is None


def test_a_flat_plate_named_a_bracket_is_not_bent() -> None:
    """A noun in a part name is not a forming operation."""
    assert bend_evidence("| **Part Name** | 取付金具 (Mounting Bracket) |") is None
    assert bend_evidence("Flange Thickness: 10 mm") is None
    assert bend_evidence("Rib spacing 40") is None


def test_a_drawing_that_says_it_is_bent_still_says_so() -> None:
    for text in ("曲げ R3", "展開図", "unfold length 240",
                 "L-bracket 40x40", "ブラケット", "BEND 90°", "flat pattern"):
        assert bend_evidence(text) is not None, text


def test_spacing_reads_as_a_pitch_on_its_own_axis() -> None:
    """The doc lane writes `Vertical Spacing`, never the phrase `centre to centre`."""
    assert pitch_for_axis("**Vertical Spacing:** 65 mm", along_x=False) == 65.0
    assert pitch_for_axis("**Horizontal Pitch:** 8 mm", along_x=True) == 8.0
    assert pitch_for_axis("縦ピッチ 65", along_x=False) == 65.0
    assert pitch_for_axis("間隔 40", along_x=True) == 40.0


def test_a_pitch_stated_for_one_axis_is_not_used_on_the_other() -> None:
    assert pitch_for_axis("Horizontal spacing 8 mm", along_x=False) is None
    assert pitch_for_axis("Vertical spacing 65 mm", along_x=True) is None


def test_a_number_that_is_not_next_to_its_label_is_not_a_pitch() -> None:
    """Reaching across a line for a number found the `6` in `Ø6` (MEASURED).

    Saying nothing is the correct answer here: the caller then places the row on the
    midline default and MARKS it as a default, which an operator can see and correct.
    Inventing a 6 mm pitch from a hole diameter is not correctable, because it looks
    exactly like a pitch that was read.
    """
    nested = "*   **Vertical Spacing:**\n    *   Top Ø6 to Center M5: 65 mm\n"
    assert pitch_for_axis(nested, along_x=False) is None
