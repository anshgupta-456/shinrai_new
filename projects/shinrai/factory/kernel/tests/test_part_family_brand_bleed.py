"""The producer stamp must not decide what the part is.

MEASURED 2026-09-11 on `407-260624-1798-HX-CAD-407`, a flat 1394 x 654 x 4t SUS304 blank
for (株)パウダリング・ジャパン. The doc lane read it perfectly — "1394 x 654 mm Sheet Metal
Part (L-Shape)", total width 1394, total height 654, sections 394/260/740, SUS304 2B 4t,
2枚 — and the pipeline then built:

    polygon [0,0] [1394,0] [1394,4] [4,4] [4,740] [0,740]  +  extrude 259

a 4 mm L-ANGLE cross-section, 259 mm long: a sliver the operator could not see in the
viewer. The cause was not the reading. `_TRAY` carried `pan\\b`, which matches the TAIL
of "Ja-pan", and every doc-lane markdown carries the producer line
"SHRISTYVERSE G.K (JAPAN)". So every document in the product classified as a formed TRAY,
and the 4t SHEET THICKNESS became the limb width of a structural angle.

Brand strings, addresses and company names are DOCUMENT FURNITURE. They appear on every
sheet and they say nothing about geometry. A classifier that reads them is not reading
the drawing.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_VISION = Path(__file__).resolve().parents[2] / "vision"
for p in (_VISION, _VISION / "engineering_parser"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from engineering_parser.part_family import PartFamily, classify_part_family  # noqa: E402


@pytest.mark.parametrize("furniture", [
    "SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社",   # our own stamp, on every doc
    "(株) パウダリング・ジャパン",                              # the customer on this drawing
    "Made in Japan",
    "Nippon Seiko Japan Co., Ltd.",
])
def test_a_company_name_is_not_a_part_family(furniture: str) -> None:
    """None of these describe geometry, so none may pick a family on their own."""
    assert classify_part_family(furniture) is PartFamily.UNKNOWN


def test_the_word_that_caused_it() -> None:
    """`pan\\b` matched "Ja|pan". The boundary has to be on BOTH sides."""
    assert classify_part_family("JAPAN") is PartFamily.UNKNOWN
    assert classify_part_family("(JAPAN)") is PartFamily.UNKNOWN


def test_a_real_pan_is_still_a_tray() -> None:
    """The fix must not cost the reading it was there for."""
    assert classify_part_family("drip pan 受け皿") is PartFamily.TRAY
    assert classify_part_family("トレイ") is PartFamily.TRAY
    assert classify_part_family("parts tray") is PartFamily.TRAY
    assert classify_part_family("stacking trays") is PartFamily.TRAY


def test_a_substring_is_not_a_tray() -> None:
    assert classify_part_family("betrayal") is PartFamily.UNKNOWN


def test_a_real_bracket_still_classifies() -> None:
    assert classify_part_family("angle bracket") in (
        PartFamily.L_PROFILE, PartFamily.SHEET_METAL_BEND,
    )
    assert classify_part_family("mounting brackets") is PartFamily.SHEET_METAL_BEND


def test_this_drawings_own_text_no_longer_reads_as_a_tray() -> None:
    """The verbatim head of the doc-lane markdown for 407-260624-1798-HX-CAD-407."""
    text = (
        "# 1394 x 654 mm Sheet Metal Part (L-Shape)\n"
        "**Manufacturer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社\n"
        "| **Material** | SUS304, 2B, 4t |\n"
        "| **Quantity** | 2枚 (2 pieces) |\n"
        "| **Company** | (株) パウダリング・ジャパン |\n"
        "**Total Width:** 1394 mm\n**Total Height:** 654 mm\n"
    )
    assert classify_part_family(text) is not PartFamily.TRAY
