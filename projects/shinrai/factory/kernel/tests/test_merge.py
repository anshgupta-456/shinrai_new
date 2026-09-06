"""Hybrid OCR + vision merge tests."""
import os

from factory_kernel.merge import (
    ensure_plate_extrude,
    flag_fabricated_extrude,
    harvest_sheet_thickness,
    merge_sketch_ir,
    parse_ocr_dimensions,
    resolve_authoritative_thickness,
    strip_markup,
    sanitize_plate_extrude,
)
from factory_kernel.resolve import resolve
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def test_ensure_plate_extrude_creates_from_thickness_dim() -> None:
    """EUD-path primary_op fix: a flat plate with no extrude gets one from the OCR gauge."""
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "width": 120, "height": 80}],
        "ops": [], "dimensions": [
            {"id": "ocr_thickness", "type": "linear", "value": 6, "target": "thickness"}
        ],
    }
    ensure_plate_extrude(ir, ocr_text="")
    ex = [o for o in ir["ops"] if o.get("kind") == "extrude"]
    assert ex and ex[0]["height"] == 6 and ex[0]["profile"] == "plate"


def test_ensure_plate_extrude_idempotent_when_extrude_exists() -> None:
    """The legacy one-shot path already emits an extrude — must NOT be doubled/changed."""
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "width": 120, "height": 80}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 15}], "dimensions": [],
    }
    ensure_plate_extrude(ir, ocr_text="板厚 6")
    ex = [o for o in ir["ops"] if o.get("kind") == "extrude"]
    assert len(ex) == 1 and ex[0]["height"] == 15


def test_ensure_plate_extrude_no_thickness_no_fabrication() -> None:
    """No authoritative thickness → NO op invented (TRUST); verify raises the clarify."""
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "width": 120, "height": 80}],
        "ops": [], "dimensions": [],
    }
    ensure_plate_extrude(ir, ocr_text="")
    assert not [o for o in ir["ops"] if o.get("kind") == "extrude"]


def _plate_with_extrude(height: float, ocr_text: str) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120, "height": 60}],
        "features": [], "dimensions": [], "ops": [{"kind": "extrude", "profile": "plate", "height": height}],
        "metadata": {"ocr_text": ocr_text},
    }


def test_fabricated_extrude_flagged_when_thickness_absent_from_ocr() -> None:
    """The Phase 3 defect: VLM invents a thickness on a drawing that never stated one
    (2-D drawing, OCR has only outline dims). It must be flagged, not shipped ready."""
    ir = _plate_with_extrude(1.0, ocr_text="249.57mm  270")  # 1.0 nowhere in OCR
    flag_fabricated_extrude(ir, ocr_text="249.57mm  270")
    assert ir["metadata"]["fabricated_dimensions"] == ["thickness"]
    # and it becomes a HARD verify block (operator clarify), never ready
    parsed = parse_sketch_ir(ir)
    report = verify_sketch_ir(parsed.ir, ocr_text="249.57mm  270")
    assert not report.ok
    assert any(i.code == "synthetic_dimension" for i in report.issues)


def test_real_thickness_in_ocr_not_flagged_even_if_garbled() -> None:
    """A real t=15 that OCR garbled to '1-15' — the digits '15' survive, so it is a
    reading, not a fabrication. Must NOT be flagged (no false-positive regression)."""
    ir = _plate_with_extrude(15.0, ocr_text="60 mm  120mm  1-15")  # '15' present
    flag_fabricated_extrude(ir, ocr_text="60 mm  120mm  1-15")
    assert "fabricated_dimensions" not in ir["metadata"] or not ir["metadata"]["fabricated_dimensions"]


def test_harvested_gauge_backs_thickness() -> None:
    """An explicit sheet gauge (板厚 6) is authoritative even if the number is not
    repeated elsewhere — resolve_authoritative_thickness sees it, so no flag."""
    ir = _plate_with_extrude(6.0, ocr_text="板厚 6")
    assert resolve_authoritative_thickness(ir, "板厚 6") == 6
    flag_fabricated_extrude(ir, ocr_text="板厚 6")
    assert not ir["metadata"].get("fabricated_dimensions")


def test_formed_polygon_extrude_exempt() -> None:
    """A formed profile's extrude height is bracket width, not a sheet gauge — exempt."""
    ir = {
        "units": "mm",
        "entities": [{"kind": "polygon", "id": "lp", "points": [[0, 0], [50, 0], [50, 30]]}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "lp", "height": 40}],
        "metadata": {"ocr_text": "no thickness here"},
    }
    flag_fabricated_extrude(ir, ocr_text="no thickness here")
    assert not ir["metadata"].get("fabricated_dimensions")


def test_fabrication_guard_env_disable() -> None:
    """FACTORY_FABRICATION_GUARD=0 rolls the guard back cleanly."""
    ir = _plate_with_extrude(1.0, ocr_text="249.57mm  270")
    os.environ["FACTORY_FABRICATION_GUARD"] = "0"
    try:
        flag_fabricated_extrude(ir, ocr_text="249.57mm  270")
        assert not ir["metadata"].get("fabricated_dimensions")
    finally:
        del os.environ["FACTORY_FABRICATION_GUARD"]


def test_parse_ocr_phi_and_mm() -> None:
    text = "plate 120mm x 80mm  φ10  t=15"
    dims = parse_ocr_dimensions(text)
    kinds = {d.kind for d in dims}
    assert "diameter" in kinds
    assert "thickness" in kinds
    assert "linear" in kinds


def test_parse_ocr_phi_misread_as_o_space() -> None:
    dims = parse_ocr_dimensions("O 10 80mm\n120mm\nt=15")
    assert any(d.kind == "diameter" and d.value == 10 for d in dims)
    assert any(d.kind == "linear" and d.value == 120 for d in dims)
    assert any(d.kind == "thickness" and d.value == 15 for d in dims)


def test_business_form_bare_numbers_are_not_dimensions() -> None:
    text = "見積回答 2026年 3月3日 No.1332-0011 TEL 048-222-9830 FAX 048-225-9846"
    assert parse_ocr_dimensions(text) == []


def test_height_colon_is_not_thickness() -> None:
    """English 'Height: 340' must NOT become t=340 (hopper→cube bug)."""
    text = """
    Overall Height: 340
    Overall Width: 490
    Wall Thickness: 3.2
    材質: SPHC 3.2t
    """
    dims = parse_ocr_dimensions(text)
    thicknesses = [d.value for d in dims if d.kind == "thickness"]
    assert 340.0 not in thicknesses
    assert 490.0 not in thicknesses
    assert harvest_sheet_thickness(text) == 3.2


def test_sphc_gauge_harvest() -> None:
    assert harvest_sheet_thickness("材質 SPHC 2.3t 表面塗装") == 2.3
    assert harvest_sheet_thickness("SUS304 1.6ｔ") == 1.6


def test_sanitize_plate_extrude_clamps_outline_height() -> None:
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 490, "height": 340}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 340}],
        "metadata": {"ocr_text": "図面名称 ホッパー 材質: SPHC 3.2t Overall Height: 340"},
    }
    sanitize_plate_extrude(ir, ocr_text=ir["metadata"]["ocr_text"])
    assert ir["ops"][0]["height"] == 3.2


def test_resolve_clamps_hopper_cube() -> None:
    data = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 490.0, "height": 340.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [245.0, 170.0], "diameter": 2.0}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 490.0, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 340.0, "target": "plate.h"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 340.0}],
        "metadata": {"ocr_text": "ホッパー SPHC 3.2t Overall Height: 340 Overall Width: 490"},
    }
    parsed = parse_sketch_ir(data)
    assert parsed.ir is not None
    model = resolve(parsed.ir)
    assert model.extrude_height == 3.2


def test_merge_applies_ocr_dims_to_vision_ir() -> None:
    vision = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 1, "height": 1}],
        "features": [{"kind": "hole", "id": "h1", "center": [60, 40], "diameter": 1}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1}],
    }
    ingest = {"chunks": [{"content": "120mm x 80mm φ10 t=15"}]}
    merged = merge_sketch_ir(vision, ingest)
    assert merged["entities"][0]["width"] == 120
    assert merged["entities"][0]["height"] == 80
    assert merged["features"][0]["diameter"] == 10
    assert merged["ops"][0]["height"] == 15


def test_merge_injects_hole_when_ocr_has_phi_but_vision_missed() -> None:
    vision = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 60, "height": 40}],
        "features": [],
        "ops": [],
    }
    ingest = {"chunks": [{"content": "60mm x 40mm φ8"}]}
    merged = merge_sketch_ir(vision, ingest)
    assert len(merged["features"]) == 1
    assert merged["features"][0]["diameter"] == 8
    assert merged["features"][0]["center"] == [30.0, 20.0]


def test_ja_ocr_phi_as_no_and_grid_callout() -> None:
    """Handwritten φ often OCRs as の; 2×3-の6 is a 6-hole flange callout."""
    from factory_kernel.hole_pattern import parse_hole_pattern

    dims = parse_ocr_dimensions("落下防止フランジ ø90 の59 2×3-の6 SUS304")
    dias = sorted(d.value for d in dims if d.kind == "diameter")
    assert 6.0 in dias and 59.0 in dias and 90.0 in dias
    # Must not harvest part-number noise like AO770-08 → ø8 via bare O/0.
    assert 8.0 not in dias

    pattern = parse_hole_pattern("2×3-の6 P.C.D 80")
    assert pattern.count == 6
    assert pattern.diameter == 6.0
    assert pattern.pcd == 80.0


def test_merge_sphc_not_height_as_extrude() -> None:
    vision = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 490, "height": 340}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 340}],
    }
    ingest = {
        "chunks": [
            {
                "content": (
                    "Overall Height: 340\nOverall Width: 490\n"
                    "材質: SPHC 3.2t\nWall Thickness: 3.2\nホッパー"
                )
            }
        ]
    }
    merged = merge_sketch_ir(vision, ingest)
    assert merged["ops"][0]["height"] == 3.2



# ── HTML table markup is layout, not dimensions ──────────────────────────────
# The document lanes return the title block as an HTML table. Inside a tag,
# rowspan="3" reads as 3" — three inches — and one such attribute flipped a
# millimetre JA flange drawing to imperial across the whole spec.


def test_html_attributes_are_not_inch_dimensions() -> None:
    dims = parse_ocr_dimensions('<td rowspan="3" colspan="2">SUS304</td>')
    assert not any(d.unit == "in" for d in dims)


def test_table_markup_contributes_no_dimensions() -> None:
    row = (
        '<table><tr><td rowspan="3">-</td><td colspan="2">落下防止フランジ</td>'
        '<td colspan="2">SUS304</td></tr></table>'
    )
    assert [d for d in parse_ocr_dimensions(row) if d.unit == "in"] == []


def test_real_inch_callouts_still_parse() -> None:
    dims = parse_ocr_dimensions('plate 12" x 8" t=0.5in')
    assert any(d.kind == "linear" and d.value == 12 and d.unit == "in" for d in dims)
    assert any(d.kind == "thickness" and d.value == 0.5 and d.unit == "in" for d in dims)


def test_tolerance_callout_is_not_treated_as_markup() -> None:
    # "<0.05" has no letter after "<", so it must survive the tag strip.
    assert strip_markup("ø25 <0.05 flatness") == "ø25 <0.05 flatness"
    assert any(d.kind == "diameter" and d.value == 25 for d in parse_ocr_dimensions("ø25 <0.05"))


def test_strip_markup_keeps_cell_text() -> None:
    assert "SUS304" in strip_markup('<td rowspan="3">SUS304</td>')


# ── the extent pair is oriented by the entity, not by "wider than tall" ──────
# STL-RESCORE-2026-09-04: a dimension-less 495 x 660 IR became 660 x 495 in merge.


def _extent_payload(text: str) -> dict:
    return {"chunks": [{"content": text, "page_start": 1, "page_end": 1}], "regions": [], "metadata": {}}


def _rect_ir(width, height) -> dict:
    ent = {"id": "plate", "kind": "rect", "corner": [0, 0]}
    if width is not None:
        ent["width"] = width
    if height is not None:
        ent["height"] = height
    return {
        "units": "mm", "view": "front", "entities": [ent], "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
    }


def _plate_and_guess(merged: dict) -> tuple[tuple[float, float], dict]:
    plate = merged["entities"][0]
    guess = {d["id"]: d for d in merged["dimensions"] if d.get("source") == "extent_guess"}
    return (float(plate["width"]), float(plate["height"])), guess


def test_extent_pair_keeps_a_taller_than_wide_plate_oriented() -> None:
    merged = merge_sketch_ir(_rect_ir(495, 660), _extent_payload("BASE PLATE SS400 495 x 660 t6"))
    (w, h), guess = _plate_and_guess(merged)
    assert (w, h) == (495.0, 660.0), "the larger linear is the HEIGHT of a portrait plate"
    assert guess["ocr_w"]["value"] == 495.0 and guess["ocr_w"]["target"] == "plate.w"
    assert guess["ocr_h"]["value"] == 660.0 and guess["ocr_h"]["target"] == "plate.h"


def test_extent_pair_matching_numbers_follow_the_entity_either_way() -> None:
    merged = merge_sketch_ir(_rect_ir(660, 495), _extent_payload("495 x 660 t6"))
    (w, h), _ = _plate_and_guess(merged)
    assert (w, h) == (660.0, 495.0)


def test_extent_pair_unmatched_follows_the_entity_aspect() -> None:
    # The complex_1 shape: the model drew 495 x 660, OCR read 991 and 0911 off a rotated scan.
    (w, h), _ = _plate_and_guess(merge_sketch_ir(_rect_ir(495, 660), _extent_payload("991 x 911")))
    assert (w, h) == (911.0, 991.0), "portrait entity → the larger guess is the height"
    (w, h), _ = _plate_and_guess(merge_sketch_ir(_rect_ir(660, 495), _extent_payload("991 x 911")))
    assert (w, h) == (991.0, 911.0), "landscape entity → the larger guess is the width"


def test_extent_pair_without_entity_size_keeps_larger_to_width() -> None:
    (w, h), _ = _plate_and_guess(merge_sketch_ir(_rect_ir(None, None), _extent_payload("495 x 660 t6")))
    assert (w, h) == (660.0, 495.0), "nothing to orient by: the old rule stands"


def test_extent_pair_square_entity_keeps_larger_to_width() -> None:
    (w, h), _ = _plate_and_guess(merge_sketch_ir(_rect_ir(100, 100), _extent_payload("200 x 120")))
    assert (w, h) == (200.0, 120.0)


# ── the bare-number sweep: the extents ARE bare numbers on a drawing ────────
#
# Scored on the five customer STL pairs (2026-09-05). The sweep used to run only when NO
# labelled dimension was found, so one spurious stock callout (`57x50x180`) suppressed every
# bare number on the sheet — including normaldrawing_1's true 1150 width. That pair bound
# 57 x 50 for an 1150 x 600 part: a 95 % extent error, now 20.8 %.


def test_bare_extents_survive_a_labelled_callout_on_the_same_sheet():
    """The measured failure. A drawing carrying any phi or t — every real drawing — must
    still be able to reach its own extents."""
    dims = parse_ocr_dimensions("\u03c66 through  1150  600  t=9")
    linears = {d.value for d in dims if d.kind == "linear"}
    assert 1150.0 in linears and 600.0 in linears, sorted(linears)
    assert any(d.kind == "diameter" and d.value == 6 for d in dims)


def test_a_number_a_labelled_pattern_already_read_is_not_read_again():
    """`120 x 80 t=10` is three dimensions, not four. Before the span guard the sweep
    re-read the thickness's own `10` as a linear — one number counted twice."""
    dims = parse_ocr_dimensions("120 x 80 t=10")
    assert len(dims) == 3, [(d.kind, d.value) for d in dims]
    assert sorted(d.value for d in dims if d.kind == "linear") == [80.0, 120.0]
    assert [d.value for d in dims if d.kind == "thickness"] == [10.0]


def test_a_bare_one_is_not_a_part_dimension():
    """Measured on normaldrawing_2: a bare `1` was bound as an extent. A quantity, an item
    index or a note number is not geometry."""
    dims = parse_ocr_dimensions("\u03c66 through  1  2  495  660")
    linears = {d.value for d in dims if d.kind == "linear"}
    assert 1.0 not in linears and 2.0 not in linears, sorted(linears)
    assert 495.0 in linears and 660.0 in linears


def test_a_business_form_is_still_not_swept_for_geometry():
    """The guard that was already here, kept under test: a quotation sheet's numbers are
    dates, quantities and phone numbers."""
    dims = parse_ocr_dimensions("\u898b\u7a4d\u4f9d\u983c\u66f8 No. 5334  2026 3 3  TEL 048-222-9830")
    assert [d for d in dims if d.kind == "linear"] == []

# ── commercial tokens + decimal/thousands commas (the 3d_1 fax, 2026-09-07) ──


def test_unit_price_is_not_a_plate_dimension() -> None:
    """`@9,710 x 1` is a yen unit price × quantity, not a 9.71 × 1 plate.

    The comma normaliser turned it into `9.710 x 1`, the W×H regex read that as a
    plate callout, and because the list was then non-empty the real 1830/500 outline
    numbers were never harvested. ocr_w=9.71 / ocr_h=9.64 → holes_off_plate.
    """
    text = "1830\n500\n@9,710 x 1\n@4,100 x 1\n@9,640 x 1\n487"
    values = {d.value for d in parse_ocr_dimensions(text)}
    assert not values & {9.71, 4.1, 9.64, 1.0}


def test_yen_page_and_fax_number_tokens_are_not_dimensions() -> None:
    text = "¥12,000\n￥3,500\nNO. 5735  P. 1/2\nP.001/001"
    assert parse_ocr_dimensions(text) == []


def test_thousands_separator_joins_and_decimal_comma_splits() -> None:
    assert [d.value for d in parse_ocr_dimensions("1,830mm")] == [1830.0]
    assert [d.value for d in parse_ocr_dimensions("12,9mm")] == [12.9]
    assert any(d.value == 3.2 for d in parse_ocr_dimensions("t=3,2"))


def test_plate_wxh_callout_still_parses_after_price_filter() -> None:
    values = {d.value for d in parse_ocr_dimensions("120 x 80  φ10")}
    assert {120.0, 80.0, 10.0} <= values


def test_quantity_suffix_is_not_a_dimension() -> None:
    """`x 20 枚` / `x5` after a price or a count is a quantity, never a length."""
    values = {d.value for d in parse_ocr_dimensions("板厚 6 t ×20 枚\n@9,640 x 1")}
    assert 20.0 not in values and 1.0 not in values
    assert 6.0 in values
