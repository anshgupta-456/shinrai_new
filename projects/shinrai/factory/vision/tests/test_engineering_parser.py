"""Tests for engineering parser + dispatch."""

from pathlib import Path

from dispatch import InputKind, classify_input
from engineering_parser import parse_drawing_page, parse_drawing_pages
from engineering_parser.part_family import PartFamily, classify_part_family
from factory_ocr import markdown_page_count


def test_classify_scanned_pdf():
    r = classify_input(Path("part.pdf"), ocr_text="寸法 120mm φ7 図面", page_count=2)
    assert r.kind in (InputKind.SCANNED_DRAWING, InputKind.VECTOR_PDF)


def test_classify_photo_sparse():
    r = classify_input(Path("snap.jpg"), ocr_text="", page_count=1)
    assert r.kind == InputKind.PHOTO


def test_part_family_disk_flange():
    assert classify_part_family("フランジ φ100 φ62 φ59 6-φ9 P.C.D 80 SUS304 t=10") == PartFamily.DISK
    assert classify_part_family("flange ø100 ø80 6-ø11 60°") == PartFamily.DISK
    # "flange" must not become sheet-metal bend anymore.
    assert classify_part_family("flange plate bend") == PartFamily.DISK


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


def test_multi_page_parser_retains_dimension_provenance():
    ocr = "<PAGE>\nfront view 120 x 80\n<PAGE>\nside view Height 50 SPHC 3.2t"
    regions = [
        {"id": "r1", "page": 1, "text": "120 x 80", "bbox": [0.1, 0.1, 0.3, 0.2]},
        {"id": "r2", "page": 2, "text": "Height 50", "bbox": [0.2, 0.2, 0.4, 0.3]},
    ]
    result = parse_drawing_pages([Path("missing-1.png"), Path("missing-2.png")], ocr, regions=regions)
    assert result.metadata["page_count"] == 2
    assert {d.page for d in result.dimensions} == {1, 2}
    assert any(d.bbox for d in result.dimensions)


def test_hopper_and_tray_families():
    assert classify_part_family("HOPPER top 300 x 200 bottom 100 x 80") == PartFamily.HOPPER
    assert classify_part_family("トレイ bottom 300 x 200 wall height 50") == PartFamily.TRAY


def test_markdown_page_count_handles_both_marker_shapes():
    assert markdown_page_count("<PAGE>\ncover\n<PAGE>\ndrawing") == 2
    assert markdown_page_count("cover\n<PAGE>\ndrawing") == 2
    assert markdown_page_count("single page") == 1
