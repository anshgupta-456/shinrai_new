"""A radius is not a bend, and two numbers are not a bend.

MEASURED 2026-09-07 through the product API. `_infer_bend_meta_from_ocr` never asked
whether the part was bent. Its fallback takes "the top two distinct linears >= 20" — which
every drawing has — and then reads any R-number as the bend radius. On easy_drawing_1, a
flat 80 x 80 x 8 flange whose four corners are R5, that returned
``{leg_a 80, leg_b 40, thickness 8, radius 5, angle 90}`` and the L-profile repair replaced
the plate with a bracket extruded 160 mm. The job shipped `part_family: sheet_metal_bend`
and `cad_j_bend_repair: True` for a part with no bend on it.

normaldrawing_1, whose sheet prints R551 and R576, is exposed to the same rule.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _infer_bend_meta_from_ocr, bend_evidence


def test_a_flat_flange_with_corner_radii_is_not_bent() -> None:
    """easy_drawing_1: 80 x 80 x 8, four R5 corners, a bolt circle, no bend anywhere."""
    text = "部品見積依頼書 特殊フランジ板 材質 SUS304 t8 80 62 60.1 40 R5 4-M8タップ P.C.D85"
    assert bend_evidence(text) is None
    assert _infer_bend_meta_from_ocr(text) is None


def test_a_large_radius_on_a_plate_is_not_a_bend() -> None:
    """normaldrawing_1 prints R551 and R576 — an arc cut out of its top edge."""
    text = "材料:3.2t 数量:3枚 1150 550 475 100 R 551 R 576 4-ピアス φ13"
    assert _infer_bend_meta_from_ocr(text) is None


def test_two_numbers_alone_are_not_a_bend() -> None:
    assert _infer_bend_meta_from_ocr("495 660 t6") is None


def test_a_stated_bend_is_still_read() -> None:
    """The repair must keep working where the drawing actually says the part is bent."""
    for text in (
        "曲げ 80 40 R5 t2.3",
        "折り曲げ加工 100 50 R3 t3.2",
        "bend 80 40 R5 t=2.3 mm",
        "L-bracket 120 60 R4 t=3 mm",
        "アングル 90 45 R5 t2.3",
    ):
        meta = _infer_bend_meta_from_ocr(text)
        assert meta is not None, text
        assert meta["leg_a"] > meta["leg_b"] > 0
        assert meta["angle_deg"] == 90.0


def test_the_pixelrag_l_bracket_markdown_still_reads() -> None:
    """The structured labels this function was written for are themselves the evidence:
    a Side View with a Total Height is a side view of something bent."""
    meta = _infer_bend_meta_from_ocr(
        "Overall Length: 227 mm  Side View  Total Height: 80 mm  Flange Thickness: 6 mm"
    )
    assert meta is not None
    assert meta["leg_a"] == 227.0 and meta["leg_b"] == 80.0
    assert meta["thickness"] == 6.0


def test_evidence_names_what_it_found() -> None:
    assert bend_evidence("板を曲げる 100 50") == "曲げ"
    assert bend_evidence("no such thing here 100 50") is None


#: Verbatim shape of PixelRAG's reading of Metalman FAX 452-260702 (2026-09-13).
#: Item 1 is a t2.3 L-bend 50.3 mm; item 2 is a t3.2 Z-bend 125 mm tall. The repair
#: took Overall Length from the L and Overall Height from the Z and built one 50.3 x
#: 125 x 2 angle — a part that is on neither sketch.
_METALMAN_TWO_ITEMS = """
### Item 1: L-Bend Part
*   **Description:** L-bend (L曲げ)
*   **Bend Radius:** ±2.3 mm
*   **Quantity:** 4 pcs (×4)
**Dimensions:**
*   Overall Length: 50.3 mm
*   Overall Width: 25 mm
*   Flange Width: 13 mm
*   Height: 50 mm

### Item 2: Z-Bend Part
*   **Description:** Z-bend (Z曲げ)
*   **Bend Radius:** ±3.2 mm
*   **Quantity:** 1 pc (×1)
**Dimensions:**
*   Overall Width: 69.7 mm
*   Overall Height: 125 mm
*   Vertical Leg Height: 70 mm
"""


def test_a_second_items_height_is_not_the_first_items_other_leg() -> None:
    """Two labelled items on one fax are two parts. Their overalls must not become
    the two legs of one L."""
    meta = _infer_bend_meta_from_ocr(_METALMAN_TWO_ITEMS)
    assert meta is not None
    assert meta["leg_a"] == 50.3
    assert meta["leg_b"] == 50.0
    assert meta["leg_b"] != 125.0
