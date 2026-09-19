"""§4.4a / #8b — a part is a labelling. Tests 8–11. Relabel costs zero re-reads."""
from __future__ import annotations

import inspect

from drawing_pipeline.evidence import call
from drawing_pipeline.ir import parts as parts_mod


def _page(page_id, ocr=(), outlines=(), extra=None):
    body = {
        "page_id": page_id,
        "ocr": ocr,
        "geometry": {
            "outline": (outlines[:1] or (None,))[0],
            "outlines": outlines,
            "holes": (),
            "links": (),
            "scale": {},
            "spatial": (),
        },
    }
    return {**body, **(extra or {})}


def _outline(oid, bbox):
    return {"id": oid, "bbox": bbox, "points": ((bbox[0], bbox[1]), (bbox[2], bbox[3]))}


def test_two_labelled_plates_are_two_parts_and_both_carry_the_sheet_note():
    """Test 8 — ① / ②, 穴は13φ above both, x 4 beside one. Nothing cropped."""
    package = call(
        "evidence.assemble",
        document_id="two_plates",
        pages=(
            _page(
                "page_001",
                ocr=(
                    {"id": "ocr_002", "text": "穴は13φ", "bbox": (20, 4, 90, 18)},
                    {"id": "ocr_lab_a", "text": "①", "bbox": (30, 30, 44, 50)},
                    {"id": "ocr_lab_b", "text": "②", "bbox": (200, 30, 214, 50)},
                    {"id": "ocr_qty", "text": "x 4", "bbox": (30, 160, 55, 175)},
                ),
                outlines=(
                    _outline("outline_a", (20, 40, 120, 150)),
                    _outline("outline_b", (180, 40, 280, 150)),
                ),
            ),
        ),
    )
    out = call("parts.assign", package)
    assert len(out["parts"]) == 2
    labels = {part["label"]: part for part in out["parts"]}
    assert set(labels) == {"①", "②"}
    assert labels["①"]["quantity"] == 4
    assert labels["②"]["quantity"] == 1
    for part in out["parts"]:
        assert "ocr_002" in part["evidence_refs"]["page_notes"]
        assert part["pages"] == ("page_001",)
        assert part["union_evidence"]
    src = inspect.getsource(parts_mod)
    assert "crop" not in src


def test_sheet_continuation_is_one_part_across_three_pages():
    """Test 9 — SHEET 1 OF 3. The bend table on page 3 reaches the part."""
    pages = (
        _page(
            "page_001",
            ocr=({"id": "ocr_s1", "text": "SHEET 1 OF 3", "bbox": (1, 1, 80, 14)},),
            outlines=(_outline("outline_front", (10, 10, 100, 100)),),
            extra={"drawing_no": "ABC-1"},
        ),
        _page(
            "page_002",
            ocr=({"id": "ocr_s2", "text": "SHEET 2 OF 3", "bbox": (1, 1, 80, 14)},),
            outlines=(_outline("outline_section", (10, 10, 100, 80)),),
            extra={"drawing_no": "ABC-1"},
        ),
        _page(
            "page_003",
            ocr=(
                {"id": "ocr_s3", "text": "SHEET 3 OF 3", "bbox": (1, 1, 80, 14)},
                {"id": "ocr_bend", "text": "R3 曲げ", "bbox": (20, 40, 90, 55)},
            ),
            outlines=(),
            extra={"drawing_no": "ABC-1", "page_role": "spec_table"},
        ),
    )
    package = call("evidence.assemble", document_id="three_sheet", pages=pages)
    out = call("parts.assign", package)
    assert len(out["parts"]) == 1
    part = out["parts"][0]
    assert tuple(part["pages"]) == ("page_001", "page_002", "page_003")
    assert "ocr_bend" in part["evidence_refs"]["ocr"]
    assert any("sheet_continuation" in item or "SHEET" in item for item in part["union_evidence"])


def test_gauge_blocks_the_union_that_extents_alone_would_make():
    """Test 10 — two 110×110 plates at t1.6 and t3.2 stay two parts."""
    pages = (
        _page(
            "page_001",
            ocr=({"id": "ocr_g1", "text": "t1.6", "bbox": (12, 12, 40, 24)},),
            outlines=(_outline("outline_thin", (10, 10, 120, 120)),),
            extra={"drawing_no": "ND2"},
        ),
        _page(
            "page_002",
            ocr=({"id": "ocr_g2", "text": "t3.2", "bbox": (12, 12, 40, 24)},),
            outlines=(_outline("outline_thick", (10, 10, 120, 120)),),
            extra={"drawing_no": "ND2"},
        ),
    )
    package = call("evidence.assemble", document_id="gauges", pages=pages)
    out = call("parts.assign", package)
    assert len(out["parts"]) == 2


def test_relabel_rebuilds_from_the_same_package_and_does_not_reread():
    """Test 11 — operator merge costs 0 OCR / measure / assemble calls."""
    package = call(
        "evidence.assemble",
        document_id="split",
        pages=(
            _page(
                "page_001",
                ocr=({"id": "ocr_lab", "text": "①", "bbox": (12, 12, 24, 28)},),
                outlines=(
                    _outline("outline_a", (10, 10, 80, 80)),
                    _outline("outline_b", (90, 10, 160, 80)),
                ),
            ),
        ),
    )
    first = call("parts.assign", package)
    assert len(first["parts"]) == 2
    reads = {"assemble": 0, "measure": 0, "ocr": 0}

    def counting_assemble(*_a, **_k):
        reads["assemble"] += 1
        raise AssertionError("relabel must not assemble")

    rebuilt = call(
        "parts.relabel",
        package,
        {"part_A": {"geometry": ("outline_a", "outline_b"), "label": "①", "quantity": 1}},
        readers={"assemble": counting_assemble, "measure": lambda **_k: reads.__setitem__("measure", 1), "ocr": lambda **_k: reads.__setitem__("ocr", 1)},
    )
    assert reads == {"assemble": 0, "measure": 0, "ocr": 0}
    assert len(rebuilt["parts"]) == 1
    assert set(rebuilt["parts"][0]["evidence_refs"]["geometry"]) >= {"outline_a", "outline_b"}
    src = inspect.getsource(parts_mod.relabel)
    assert "assemble" not in src
    assert "page.measure" not in src
    assert "paddle" not in src


def test_footer_nm_that_contradicts_page_count_splits_the_bundle():
    pages = (
        _page("page_001", ocr=({"id": "f1", "text": "1/2", "bbox": (400, 580, 430, 595)},), extra={"footer": "1/2"}),
        _page("page_002", ocr=({"id": "f2", "text": "2/2", "bbox": (400, 580, 430, 595)},), extra={"footer": "2/2"}),
        _page("page_003", ocr=({"id": "f3", "text": "addendum", "bbox": (10, 10, 80, 24)},), extra={"footer": None}),
    )
    package = call("evidence.assemble", document_id="ks452", pages=pages)
    out = call("parts.assign", package)
    assert len(out["bundle_segments"]) == 2
    assert any("footer_np" in (item.get("via") or ()) for item in out["segment_evidence"])


def test_katte_chigai_is_a_part_property_not_an_annotation():
    package = call(
        "evidence.assemble",
        document_id="handed",
        pages=(
            _page(
                "page_001",
                ocr=(
                    {"id": "ocr_h", "text": "勝手違い", "bbox": (10, 10, 80, 24)},
                    {"id": "ocr_q", "text": "x 2", "bbox": (10, 30, 40, 44)},
                ),
                outlines=(_outline("outline_a", (20, 50, 120, 150)),),
            ),
        ),
    )
    part = call("parts.assign", package)["parts"][0]
    assert part["handed"] is True
    assert tuple(part["hands"]) == ("R", "L")
    assert part["mirror_axis"] == "y"
    assert "ocr_h" in part["evidence"]


def test_footer_m_larger_than_present_pages_records_missing_sheets():
    pages = (
        _page("page_001", ocr=({"id": "f1", "text": "1/6", "bbox": (400, 580, 430, 595)},), extra={"footer": "1/6"}),
        _page("page_002", ocr=({"id": "f2", "text": "6/6", "bbox": (400, 580, 430, 595)},), extra={"footer": "6/6"}),
    )
    package = call("evidence.assemble", document_id="f008", pages=pages)
    out = call("parts.assign", package)
    assert out["missing_sheets"]
    assert sum(out["missing_sheets"]) >= 4


def test_parametric_template_ink_is_not_bound_to_a_dimension():
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    ocr = {"id": "ocr_001", "text": "φA", "bbox": (40, 8, 72, 26)}
    table = {"id": "ocr_tab", "text": "A=12", "bbox": (10, 200, 60, 214)}
    link = {
        "type": "annotates",
        "ocr_ref": "ocr_001",
        "geometry_refs": ("ink_hole_001",),
        "via": "leader_line",
    }
    package = call(
        "evidence.assemble",
        document_id="template",
        pages=(
            {
                "ocr": (ocr, table),
                "page_role": "parametric_template",
                "geometry": {
                    "holes": (hole,),
                    "links": (link,),
                    "outlines": (_outline("outline_a", (20, 40, 120, 150)),),
                    "scale": {},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    geom = package["pages"][0]["geometry"]
    assert geom.get("template_geometry")
    assert "diameter_mm" not in package["pages"][0]["holes"][0]


def test_a_fax_date_is_not_a_page_footer():
    pages = (
        _page(
            "page_001",
            ocr=({"id": "fax", "text": "2026/07/02 THU 9:31 FAX 048-4299397 株式会社メタルマン 001/002", "bbox": (10, 2, 400, 16)},),
            outlines=(_outline("outline_a", (20, 40, 120, 150)),),
        ),
        _page(
            "page_002",
            ocr=({"id": "fax2", "text": "2026/07/02 THU 9:31 FAX 048-4299397 株式会社メタルマン 002/002", "bbox": (10, 2, 400, 16)},),
            outlines=(_outline("outline_b", (20, 40, 120, 150)),),
        ),
    )
    package = call("evidence.assemble", document_id="metalman", pages=pages)
    out = call("parts.assign", package)
    assert len(out["bundle_segments"]) == 1
    assert out["missing_sheets"] == ()


def test_page_size_discontinuity_splits_the_bundle():
    pages = (
        _page("page_001", outlines=(_outline("o1", (10, 10, 80, 80)),), extra={"page_size": (210, 297)}),
        _page("page_002", outlines=(_outline("o2", (10, 10, 80, 80)),), extra={"page_size": (297, 210)}),
    )
    package = call("evidence.assemble", document_id="tn-yo", pages=pages)
    out = call("parts.assign", package)
    assert len(out["bundle_segments"]) == 2
    assert any("geometry_seam" in (item.get("via") or ()) for item in out["segment_evidence"])


def test_title_block_template_change_splits_the_bundle():
    pages = (
        _page("page_001", outlines=(_outline("o1", (10, 10, 80, 80)),), extra={"title_block": "office_a"}),
        _page("page_002", outlines=(_outline("o2", (10, 10, 80, 80)),), extra={"title_block": "office_b"}),
    )
    package = call("evidence.assemble", document_id="offices", pages=pages)
    out = call("parts.assign", package)
    assert len(out["bundle_segments"]) == 2
    assert any("template" in (item.get("via") or ()) for item in out["segment_evidence"])


def test_boxed_quantity_from_freehand_sets_part_quantity():
    package = call(
        "evidence.assemble",
        document_id="qtybox",
        pages=(
            _page(
                "page_001",
                outlines=(_outline("outline_a", (20, 50, 120, 150)),),
                extra={
                    "geometry": {
                        "outlines": (_outline("outline_a", (20, 50, 120, 150)),),
                        "holes": (),
                        "links": (),
                        "scale": {},
                        "spatial": (),
                        "freehand": {
                            "quantity_boxes": ({"bbox": (20, 160, 50, 175), "quantity": 4, "producer": "boxed_quantity"},),
                            "sheet_style": "hand_drawn",
                        },
                    }
                },
            ),
        ),
    )
    part = call("parts.assign", package)["parts"][0]
    assert part["quantity"] == 4


def test_part_no_label_unions_two_outlines():
    package = call(
        "evidence.assemble",
        document_id="hinban",
        pages=(
            _page(
                "page_001",
                ocr=(
                    {"id": "ocr_a", "text": "品番 AB-1", "bbox": (24, 30, 80, 46)},
                    {"id": "ocr_b", "text": "PART NO AB-1", "bbox": (184, 30, 250, 46)},
                ),
                outlines=(
                    _outline("outline_a", (20, 40, 120, 150)),
                    _outline("outline_b", (180, 40, 280, 150)),
                ),
            ),
        ),
    )
    out = call("parts.assign", package)
    assert len(out["parts"]) == 1
    assert out["parts"][0]["label"] == "AB-1"


def test_fax_sender_change_splits_the_bundle():
    pages = (
        _page(
            "page_001",
            ocr=({"id": "fax", "text": "2026/07/02 THU 9:31 FAX 048-4299397 株式会社メタルマン 001/001", "bbox": (10, 2, 400, 16)},),
            outlines=(_outline("outline_a", (20, 40, 120, 150)),),
        ),
        _page(
            "page_002",
            ocr=({"id": "fax2", "text": "2026/07/03 FRI 10:02 FAX 03-1234-5678 別会社 001/001", "bbox": (10, 2, 400, 16)},),
            outlines=(_outline("outline_b", (20, 40, 120, 150)),),
        ),
    )
    out = call("parts.assign", call("evidence.assemble", document_id="two-fax", pages=pages))
    assert len(out["bundle_segments"]) == 2
    assert any("fax_header" in (item.get("via") or ()) for item in out["segment_evidence"])


def test_rotation_or_dpi_discontinuity_is_a_geometry_seam():
    pages = (
        _page("page_001", outlines=(_outline("o1", (10, 10, 80, 80)),), extra={"rotation": 0, "dpi": 200}),
        _page("page_002", outlines=(_outline("o2", (10, 10, 80, 80)),), extra={"rotation": 90, "dpi": 200}),
        _page("page_003", outlines=(_outline("o3", (10, 10, 80, 80)),), extra={"rotation": 90, "dpi": 300}),
    )
    out = call("parts.assign", call("evidence.assemble", document_id="rot", pages=pages))
    assert len(out["bundle_segments"]) == 3
    assert any("geometry_seam" in (item.get("via") or ()) for item in out["segment_evidence"])


def test_addendum_note_is_recorded_and_not_resolved():
    pages = (
        _page(
            "page_003",
            ocr=({"id": "ocr_058", "text": "先程FAXした内容の穴の追加加工です。よろしくお願いします。", "bbox": (10, 10, 280, 40)},),
            outlines=(_outline("outline_a", (20, 50, 120, 150)),),
        ),
    )
    out = call("parts.assign", call("evidence.assemble", document_id="ks452-p3", pages=pages))
    refs = out["cross_document_refs"]
    assert refs
    assert refs[0]["type"] == "references_prior_document"
    assert refs[0]["kind"] == "addendum"
    assert refs[0]["resolved_to"] is None
    assert refs[0]["status"] == "operator_review"
    assert "ocr_058" in refs[0]["evidence"]


def test_over_split_and_under_merge_are_reported_separately():
    split_pkg = call(
        "evidence.assemble",
        document_id="split",
        pages=(
            _page(
                "page_001",
                outlines=(
                    _outline("outline_a", (10, 10, 80, 80)),
                    _outline("outline_b", (90, 10, 160, 80)),
                ),
            ),
        ),
    )
    over = call("parts.assign", split_pkg, gold={"part_A": {"geometry": ("outline_a", "outline_b")}})
    assert over["over_split"]
    assert over["under_merge"] == ()

    merged_pkg = call(
        "evidence.assemble",
        document_id="merge",
        pages=(
            _page("page_001", outlines=(_outline("outline_a", (10, 10, 120, 120)),)),
            _page("page_002", outlines=(_outline("outline_b", (10, 10, 120, 120)),)),
        ),
    )
    under = call(
        "parts.assign",
        merged_pkg,
        gold={"part_A": {"geometry": ("outline_a",)}, "part_B": {"geometry": ("outline_b",)}},
    )
    assert under["under_merge"]
    assert under["over_split"] == ()


def test_ledger_counters_surface_stage3_findings():
    package = call(
        "evidence.assemble",
        document_id="ledger",
        pages=(
            {
                "ocr": (
                    {"id": "ocr_1", "text": "143", "bbox": (10, 10, 40, 24)},
                    {"id": "ocr_s", "text": "70", "bbox": (50, 10, 70, 24), "struck": True},
                ),
                "geometry": {
                    "holes": (),
                    "links": (),
                    "outlines": (_outline("outline_a", (20, 50, 120, 150)),),
                    "scale": {},
                    "spatial": (),
                    "annotations": {
                        "annotations": ({"type": "customer_emphasis", "bbox": (8, 8, 42, 26), "covers": ("ocr_1",)},),
                    },
                    "freehand": {
                        "quantity_boxes": ({"bbox": (20, 160, 50, 175), "quantity": 4, "producer": "boxed_quantity"},),
                    },
                    "learned": {
                        "handwriting": ({"kind": "handwritten", "bbox": (50, 10, 70, 24), "producer": "handwriting"},),
                    },
                },
            },
        ),
    )
    out = call("parts.assign", package)
    assert out["customer_emphasis_count"] == 1
    assert out["annotation_colour_px"] > 0
    assert out["boxed_quantities"]
    assert out["struck_through_values"]
    assert out["handwritten_regions"]


def test_title_block_quantity_sets_part_quantity():
    """§9.0.1 — 数量 in the title block is a part property."""
    package = call(
        "evidence.assemble",
        document_id="suryo",
        pages=(
            _page(
                "page_001",
                ocr=({"id": "ocr_q", "text": "数量 8", "bbox": (20, 10, 70, 24)},),
                outlines=(_outline("outline_a", (20, 50, 120, 150)),),
            ),
        ),
    )
    assert call("parts.assign", package)["parts"][0]["quantity"] == 8


def test_sheet_continuation_requires_the_same_revision():
    """§4.4a — SHEET n OF m unions only the same drawing number + revision."""
    pages = (
        _page(
            "page_001",
            ocr=({"id": "ocr_s1", "text": "SHEET 1 OF 2 REV A", "bbox": (1, 1, 90, 14)},),
            outlines=(_outline("outline_a", (10, 10, 100, 100)),),
            extra={"drawing_no": "ABC-1", "revision": "A"},
        ),
        _page(
            "page_002",
            ocr=({"id": "ocr_s2", "text": "SHEET 2 OF 2 REV B", "bbox": (1, 1, 90, 14)},),
            outlines=(_outline("outline_b", (10, 10, 100, 80)),),
            extra={"drawing_no": "ABC-1", "revision": "B"},
        ),
    )
    out = call("parts.assign", call("evidence.assemble", document_id="rev", pages=pages))
    assert len(out["parts"]) == 2


def test_ks452_shaped_bundle_is_five_parts_and_two_segments():
    """Test 17 — synthetic of 452-KS-452: 3 hand pages, 5 parts, 2 segments, addendum unresolved."""
    pages = (
        _page(
            "page_001",
            ocr=({"id": "g1", "text": "t3.2", "bbox": (12, 12, 40, 24)},),
            outlines=(
                _outline("p1a", (20, 40, 120, 150)),
                _outline("p1b", (180, 40, 280, 160)),
            ),
            extra={
                "footer": "1/2",
                "sheet_style": "hand_drawn",
                "geometry": {
                    "outlines": (
                        _outline("p1a", (20, 40, 120, 150)),
                        _outline("p1b", (180, 40, 280, 160)),
                    ),
                    "holes": (),
                    "links": (),
                    "scale": {},
                    "spatial": (),
                    "freehand": {
                        "quantity_boxes": (
                            {"bbox": (20, 160, 50, 175), "quantity": 4},
                            {"bbox": (180, 170, 210, 185), "quantity": 4},
                        ),
                        "sheet_style": "hand_drawn",
                    },
                },
            },
        ),
        _page(
            "page_002",
            ocr=({"id": "g2", "text": "t1.6", "bbox": (12, 12, 40, 24)},),
            outlines=(
                _outline("p2a", (20, 40, 110, 140)),
                _outline("p2b", (200, 40, 310, 155)),
            ),
            extra={
                "footer": "2/2",
                "sheet_style": "hand_drawn",
                "geometry": {
                    "outlines": (
                        _outline("p2a", (20, 40, 110, 140)),
                        _outline("p2b", (200, 40, 310, 155)),
                    ),
                    "holes": (),
                    "links": (),
                    "scale": {},
                    "spatial": (),
                    "freehand": {
                        "quantity_boxes": (
                            {"bbox": (20, 150, 50, 165), "quantity": 4},
                            {"bbox": (200, 165, 230, 180), "quantity": 1},
                        ),
                        "sheet_style": "hand_drawn",
                    },
                },
            },
        ),
        _page(
            "page_003",
            ocr=(
                {"id": "g3", "text": "t2.3", "bbox": (12, 12, 40, 24)},
                {"id": "ocr_058", "text": "先程FAXした内容の穴の追加加工です。よろしくお願いします。", "bbox": (10, 10, 280, 40)},
            ),
            outlines=(_outline("p3a", (20, 50, 90, 130)),),
            extra={"footer": None, "sheet_style": "hand_drawn"},
        ),
    )
    out = call("parts.assign", call("evidence.assemble", document_id="ks452", pages=pages))
    assert len(out["parts"]) == 5
    assert len(out["bundle_segments"]) == 2
    qtys = tuple(sorted(part["quantity"] for part in out["parts"]))
    assert qtys == (1, 1, 4, 4, 4)
    assert all(page["sheet_style"] == "hand_drawn" for page in out["pages"])
    assert out["cross_document_refs"]
    assert out["cross_document_refs"][0]["resolved_to"] is None


def test_tnyo_shaped_bundle_is_seven_parts_with_emphasis_preserved():
    """Test 18 — synthetic of TN-YO: 7 pages, 6 sizes, highlighter on 2, page-7 template change."""
    sizes = ((210, 297), (297, 210), (420, 297), (297, 420), (148, 210), (210, 148), (210, 148))
    pages = tuple(
        _page(
            f"page_{index:03d}",
            ocr=({"id": f"ocr_{index}", "text": f"φ{index}", "bbox": (10, 10, 40, 24)},),
            outlines=(_outline(f"o{index}", (10, 40, 80 + index, 110 + index)),),
            extra={
                "page_size": sizes[index - 1],
                "title_block": "office_b" if index == 7 else "office_a",
                "geometry": {
                    "outlines": (_outline(f"o{index}", (10, 40, 80 + index, 110 + index)),),
                    "holes": (),
                    "links": (),
                    "scale": {},
                    "spatial": (),
                    "annotations": {
                        "annotations": (
                            {"type": "customer_emphasis", "colour": "yellow", "bbox": (8, 8, 42, 26), "covers": (f"ocr_{index}",)},
                        )
                    }
                    if index in (1, 2)
                    else {"annotations": ()},
                },
            },
        )
        for index in range(1, 8)
    )
    assembled = call("evidence.assemble", document_id="tn-yo", pages=pages)
    out = call("parts.assign", assembled)
    assert len(out["parts"]) == 7
    assert len(out["bundle_segments"]) >= 6
    assert any("template" in (item.get("via") or ()) for item in out["segment_evidence"])
    emphasized = tuple(page for page in out["pages"] if any(ann.get("type") == "customer_emphasis" for ann in page["annotations"]))
    assert len(emphasized) == 2
    assert emphasized[0]["annotations"][0]["covers"] == ("ocr_1",)
    assert all("diameter_mm" not in hole for page in out["pages"] for hole in page["holes"])


def test_highlighter_annotations_reach_the_package():
    package = call(
        "evidence.assemble",
        document_id="mark",
        pages=(
            {
                "ocr": ({"id": "ocr_1", "text": "143", "bbox": (10, 10, 40, 24)},),
                "geometry": {
                    "holes": (),
                    "links": (),
                    "outlines": (),
                    "scale": {},
                    "spatial": (),
                    "annotations": {
                        "annotations": ({"type": "customer_emphasis", "bbox": (8, 8, 42, 26), "covers": ("ocr_1",)},),
                    },
                },
            },
        ),
    )
    notes = package["pages"][0]["annotations"]
    assert notes
    assert notes[0]["type"] == "customer_emphasis"
    assert "ocr_1" in notes[0]["covers"]


def test_cam_screenshot_page_does_not_join_the_plate():
    package = call(
        "evidence.assemble",
        document_id="nam_dialog",
        pages=(
            _page(
                "page_001",
                ocr=({"id": "ocr_w", "text": "306", "bbox": (20, 80, 50, 94)},),
                outlines=(_outline("outline_plate", (10, 20, 200, 70)),),
            ),
            _page(
                "page_002",
                ocr=({"id": "ocr_dlg", "text": "パターン作図", "bbox": (10, 10, 80, 24)},),
                outlines=(_outline("outline_dialog", (30, 30, 180, 140)),),
                extra={"page_role": "cam_screenshot"},
            ),
        ),
    )
    out = call("parts.assign", package)
    assert len(out["parts"]) == 1
    assert out["parts"][0]["pages"] == ("page_001",)


