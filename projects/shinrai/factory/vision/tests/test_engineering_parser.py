"""Tests for engineering parser + dispatch."""

from pathlib import Path

from dispatch import InputKind, classify_input
from engineering_parser import parse_drawing_page
from engineering_parser.part_family import PartFamily, classify_part_family


def test_classify_scanned_pdf():
    r = classify_input(Path("part.pdf"), ocr_text="寸法 120mm φ7 図面", page_count=2)
    assert r.kind in (InputKind.SCANNED_DRAWING, InputKind.VECTOR_PDF)


def test_classify_photo_sparse():
    r = classify_input(Path("snap.jpg"), ocr_text="", page_count=1)
    assert r.kind == InputKind.PHOTO


def test_part_family_plate():
    assert classify_part_family("120mm x 80mm 4-φ7 plate") == PartFamily.PLATE


def test_part_family_bend():
    assert classify_part_family("曲げ L型 板金 90°") in (
        PartFamily.SHEET_METAL_BEND,
        PartFamily.L_PROFILE,
    )


def test_parse_drawing_page_ocr_only():
    ocr = "120mm x 80mm t=10 4-φ7"
    result = parse_drawing_page(None, ocr)
    assert result.part_family == PartFamily.PLATE
    assert len(result.dimensions) >= 2
