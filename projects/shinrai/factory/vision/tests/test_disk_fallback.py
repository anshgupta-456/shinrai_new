"""A flange drawing must not come back as a rectangle.

With the VLM down, every sketch falls to `fallback_ir_from_ocr`, which used to
reconstruct a rect plate whatever the part was, sizing it from the two largest
bare numbers on the sheet. On the 落下防止フランジ drawing those numbers were
`304` — read out of the material grade `SUS304` — and `261` from OCR noise, so a
Ø100 flange shipped as a 304 × 261 plate.
"""
from __future__ import annotations

import factory_ocr
from factory_ocr import fallback_ir_from_ocr, harvest_plate_dims

# Verbatim ingest OCR of 5113-260702-372-NAM-CAD (落下防止フランジ, SUS304).
FLANGE_OCR = (
    "60    2×3-の6\n\n+++++\nø90  の59    2×2－Ｒ2\n962\n"
    "    2×2一R2\n\nA一Ａ 1：1\n\n261も,21\n\n"
    "00/00/00            製作台数       1台1名    落下防止フランジ  SUS304"
    "    1組        電解研磨\n"
    "年ノ月ノ旨     丁正内容    氏名     26/06/18      誠南工業株式会社"
    "  1：1      Ａ0770    08 --068"
)


def _payload(text: str) -> dict:
    return {"chunks": [{"content": text}], "regions": []}


def _kinds(ir: dict) -> list[str]:
    return [e["kind"] for e in ir["entities"]]


def test_flange_drawing_is_a_disk_not_a_plate():
    ir = fallback_ir_from_ocr(_payload(FLANGE_OCR))

    assert ir is not None
    assert _kinds(ir) == ["circle"], "a flange must never be reconstructed as a rectangle"
    assert ir["entities"][0]["diameter"] == 90.0, "outline comes from the largest printed Ø"
    assert not any(d["target"].startswith("plate") for d in ir["dimensions"])


def test_flange_fallback_stays_degraded_for_review():
    ir = fallback_ir_from_ocr(_payload(FLANGE_OCR))

    assert ir["metadata"]["vision_degraded"] is True
    assert any(c["code"] == "vision_degraded" for c in ir["clarify"])


def test_material_grade_is_not_a_plate_edge():
    assert 304.0 not in harvest_plate_dims("SUS304 t=5")
    assert 400.0 not in harvest_plate_dims("材質 SS400")
    assert 5052.0 not in harvest_plate_dims("A5052P")


def test_drawing_number_is_not_a_plate_edge():
    assert 770.0 not in harvest_plate_dims("Ａ0770    08 --068")


def test_diameter_callout_is_not_a_plate_edge():
    harvested = harvest_plate_dims("ø90  の59  R20")
    assert 90.0 not in harvested
    assert 59.0 not in harvested
    assert 20.0 not in harvested


def test_real_plate_edges_still_harvest():
    # The 633 drawing: bare outline numbers, no material grade in the way.
    assert harvest_plate_dims("272\n200\n102 60") == [272.0, 200.0, 102.0, 60.0]


def test_plate_drawing_is_still_a_plate():
    text = "2-ø7 キリ通し ø11 272 200 102 60 t9"
    ir = fallback_ir_from_ocr(_payload(text))

    assert ir is not None
    assert "rect" in _kinds(ir)


def test_disk_without_an_outline_diameter_invents_nothing():
    # Flange keyword, but every Ø on the sheet is hole-sized — no outline to claim.
    ir = fallback_ir_from_ocr(_payload("フランジ 2×3-ø6 t=5"))

    assert ir is None


def test_outline_threshold_separates_holes_from_the_outline():
    assert factory_ocr._OUTLINE_DIAMETER_MIN == 50.0
    ir = fallback_ir_from_ocr(_payload("フランジ ø120 ø90 4-ø6 t=6"))

    assert ir["entities"][0]["diameter"] == 120.0, "largest Ø wins as the outline"
    assert ir["ops"] == [{"kind": "extrude", "profile": "disk", "height": 6.0}]
