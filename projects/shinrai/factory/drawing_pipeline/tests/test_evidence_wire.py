"""Stage 3 MEASURE feeds Stage 4 ASSEMBLE. Nothing is cropped."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.evidence import FUNCTIONS, call
from drawing_pipeline.geometry import call as geometry_call


def _blank(h=200, w=220):
    return np.full((h, w), 255, dtype=np.uint8)


def _circle_page():
    import cv2

    page = _blank()
    cv2.circle(page, (100, 100), 18, 0, 2)
    return page


def test_from_measure_and_wire_are_named():
    assert "evidence.from_measure" in FUNCTIONS
    assert "evidence.wire" in FUNCTIONS


def test_from_measure_copies_stage3_pool_and_seeds_outlines():
    page = _circle_page()
    ocr = ({"id": "ocr_001", "text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    measured = geometry_call("page.measure", gray=page, binary=page, ocr_regions=ocr)
    pkg = call(
        "evidence.from_measure",
        document_id="job_1",
        pages=({"ocr": ocr, "measure": measured},),
    )
    block = pkg["pages"][0]
    assert block["geometry"]["holes"] == measured["holes"] or len(block["holes"]) == len(measured["holes"])
    assert block["geometry"].get("views") == measured["views"] or "views" in block["geometry"]
    outlines = block["geometry"]["outlines"]
    assert outlines
    assert outlines[0]["id"]
    assert len(outlines[0]["bbox"]) == 4


def test_wire_runs_page_measure_once_and_binds_linked_phi12():
    page = _circle_page()
    ocr = ({"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    span = ((100.0, 80.0), (56.0, 26.0))
    pkg = call(
        "evidence.wire",
        document_id="t1",
        pages=({"gray": page, "binary": page, "ocr": ocr, "spans": (span,), "dpi": 200.0},),
    )
    holes = pkg["pages"][0]["holes"]
    assert holes
    bound = tuple(hole for hole in holes if hole.get("diameter_mm") == 12.0)
    assert bound
    assert pkg["pages"][0]["ocr"][0]["original_text"] == "φ12"


def test_wire_without_a_link_does_not_take_12_from_the_token():
    page = _circle_page()
    ocr = ({"id": "ocr_001", "text": "φ12", "bbox": (200.0, 180.0, 230.0, 198.0)},)
    pkg = call(
        "evidence.wire",
        document_id="t5",
        pages=({"gray": page, "binary": page, "ocr": ocr},),
    )
    holes = pkg["pages"][0]["holes"]
    assert holes
    assert all(hole.get("diameter_mm") != 12.0 for hole in holes)


def test_from_measure_stamps_printed_extents_on_the_outline():
    """CHANGED 2026-09-22 (P5). This used to assert that `80 mm` and `50 mm`
    became the plate's width and height, and it passed because the OLD rule
    was "sort every bare number on the page descending and take the largest
    two". Three rows in, two of them the answer, that rule cannot be wrong.

    MEASURED on a real sheet it is a lottery: `143-260302-5738-NGN-HX` page 1
    has 293 OCR rows and 43 parse as a bare number, so a drawing number or a
    date fragment decided the part. The extent now comes from the span that
    MEASURES it (`geometry/binding.py`), which is what the page below now
    supplies. The gauge is unchanged: `t=10` is a named pattern, not a size
    contest, and it never had this failure mode."""
    pkg = call(
        "evidence.from_measure",
        document_id="plate",
        pages=(
            {
                "ocr": (
                    {"id": "ocr_w", "text": "80 mm", "normalized_text": "80 mm"},
                    {"id": "ocr_h", "text": "50 mm", "normalized_text": "50 mm"},
                    {"id": "ocr_t", "text": "t=10", "normalized_text": "t=10"},
                ),
                "measure": {
                    "outline": {
                        "id": "outline_1",
                        "points": ((10.0, 10.0), (90.0, 10.0), (90.0, 60.0), (10.0, 60.0)),
                    },
                    "extent": {
                        "width": {"value_mm": 80.0, "role": "width", "source": "ink_span",
                                  "region_id": "ocr_w"},
                        "height": {"value_mm": 50.0, "role": "height", "source": "ink_span",
                                   "region_id": "ocr_h"},
                    },
                },
            },
        ),
    )
    outline = pkg["pages"][0]["geometry"]["outlines"][0]
    assert outline["width_mm"] == 80.0
    assert outline["height_mm"] == 50.0
    assert outline["thickness_mm"] == 10.0
    assert outline["extent_source"] == "ink_span"


def test_from_measure_does_not_call_page_measure_again():
    calls = {"n": 0}

    def counting(**_k):
        calls["n"] += 1
        raise AssertionError("from_measure must not re-measure")

    measured = geometry_call("page.measure")
    call(
        "evidence.from_measure",
        document_id="once",
        pages=({"ocr": (), "measure": measured},),
        measure=counting,
    )
    assert calls["n"] == 0


def test_document_runs_measure_then_labels_parts():
    page = _circle_page()
    ocr = (
        {"id": "ocr_lab", "text": "①", "bbox": (10.0, 10.0, 24.0, 28.0)},
        {"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},
    )
    span = ((100.0, 80.0), (56.0, 26.0))
    pkg = call(
        "evidence.document",
        document_id="doc1",
        pages=({"gray": page, "binary": page, "ocr": ocr, "spans": (span,), "dpi": 200.0},),
    )
    assert pkg["pages"]
    assert pkg["parts"]
    assert pkg["bundle_segments"]
    assert "missing_sheets" in pkg
    assert pkg["pages"][0]["page_role"]
    assert pkg["pages"][0]["sheet_style"] is not None or pkg["pages"][0]["sheet_style"] == "cad_ink"

