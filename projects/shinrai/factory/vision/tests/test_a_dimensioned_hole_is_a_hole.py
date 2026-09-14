"""Holes the model dimensioned and never created must still become holes.

MEASURED 2026-09-13 on Metalman FAX 452-260702. Qwen named the plate 308 x 145,
emitted nine linear dimensions targeting ``h1``..``h9`` (pitches 74/80 and a 16
margin), raised ``hole_position``, and left ``features: []``. ``dangling_targets``
recorded the skip; nothing materialised the holes. Emit cannot cut what is not
there, so the STEP was three unbored solids.

The pitches are not diameters. ``×4`` on that sheet is a quantity of parts, not
a hole count. The size comes from the note that says the holes ARE that size
(``穴は 13φ`` / ``5φ穴``). A bare φ on a shaft is still not a hole.
"""
from __future__ import annotations

from extract_sketch import _normalize_vision_ir
from factory_kernel.ir import parse_sketch_ir


def _fax_page1(*, features=None, dimensions=None, clarify=True):
    doc = {
        "units": "mm",
        "view": "front",
        "entities": [{
            "kind": "rect", "id": "plate", "corner": [0, 0],
            "width": 308, "height": 145,
        }],
        "features": list(features or []),
        "dimensions": list(dimensions or [
            {"type": "linear", "id": "w", "value": 308, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 145, "target": "plate.h"},
            {"type": "linear", "id": "t", "value": 3.2, "target": "plate.t"},
            {"type": "linear", "id": "d1", "value": 74, "target": "h1"},
            {"type": "linear", "id": "d2", "value": 80, "target": "h2"},
            {"type": "linear", "id": "d3", "value": 80, "target": "h3"},
            {"type": "linear", "id": "d4", "value": 74, "target": "h4"},
            {"type": "linear", "id": "d5", "value": 74, "target": "h5"},
            {"type": "linear", "id": "d6", "value": 80, "target": "h6"},
            {"type": "linear", "id": "d7", "value": 80, "target": "h7"},
            {"type": "linear", "id": "d8", "value": 74, "target": "h8"},
            {"type": "linear", "id": "d9", "value": 16, "target": "h9"},
        ]),
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "clarify": (
            [{"code": "hole_position",
              "message_en": "Hole positions estimated — review."}]
            if clarify else []
        ),
    }
    return doc


def _holes(norm):
    return [f for f in (norm.get("features") or []) if f.get("kind") == "hole"]


def test_holes_the_model_dimensioned_are_holes() -> None:
    """complex_drawing_1 / Metalman page 1: nine named holes, zero features."""
    norm = _normalize_vision_ir(
        _fax_page1(), ocr_text="発注 KEYTEC t3.2 切板 (ミガキ) 穴は 13φ"
    )
    holes = _holes(norm)
    assert {f["id"] for f in holes} == {f"h{i}" for i in range(1, 10)}
    assert all(f["diameter"] == 13.0 for f in holes)
    assert all(f.get("position_source") == "midline_default" for f in holes)
    plate = next(e for e in norm["entities"] if e["id"] == "plate")
    assert (plate["width"], plate["height"]) == (308, 145)
    parsed = parse_sketch_ir(norm)
    assert parsed.ir is not None, parsed.errors
    assert len([f for f in parsed.ir.features if f.kind == "hole"]) == 9
    assert "hole_position" in {c.get("code") for c in (norm.get("clarify") or [])}


def test_pitch_and_margin_numbers_are_not_diameters() -> None:
    """74/80/16 are spacings. Cutting Ø74 through a 145-wide plate is the failure."""
    holes = _holes(_normalize_vision_ir(
        _fax_page1(), ocr_text="穴は 13φ"
    ))
    assert holes
    assert {f["diameter"] for f in holes} == {13.0}


def test_ha_ids_on_an_l_bar_are_holes_too() -> None:
    """Page 3 named ``ha1``..``ha3`` the same way page 1 named ``h1``."""
    doc = _fax_page1(dimensions=[
        {"type": "linear", "id": "w", "value": 258, "target": "plate.w"},
        {"type": "linear", "id": "h", "value": 53.5, "target": "plate.h"},
        {"type": "linear", "id": "d1", "value": 31, "target": "ha1"},
        {"type": "linear", "id": "d2", "value": 420, "target": "ha2"},
        {"type": "linear", "id": "d3", "value": 31, "target": "ha3"},
    ])
    doc["entities"][0]["width"] = 258
    doc["entities"][0]["height"] = 53.5
    holes = _holes(_normalize_vision_ir(doc, ocr_text="t3.2 L曲げ 5φ穴 ℓ=2582"))
    assert {f["id"] for f in holes} == {"ha1", "ha2", "ha3"}
    assert all(f["diameter"] == 5.0 for f in holes)


def test_a_shaft_phi_is_not_a_hole() -> None:
    holes = _holes(_normalize_vision_ir(
        _fax_page1(), ocr_text="シャフト φ13 長さ 80"
    ))
    assert holes == []


def test_a_corner_radius_is_not_a_hole() -> None:
    doc = _fax_page1(dimensions=[
        {"type": "linear", "id": "w", "value": 120, "target": "plate.w"},
        {"type": "radius", "id": "r1", "value": 3, "target": "r1"},
    ])
    holes = _holes(_normalize_vision_ir(doc, ocr_text="4-R3"))
    assert holes == []


def test_without_a_stated_size_the_holes_are_not_invented() -> None:
    """Naming h1 is not knowing Ø. Inventing 7 mm would ship a bore nobody read."""
    holes = _holes(_normalize_vision_ir(_fax_page1(), ocr_text="t3.2 切板 308 x 145"))
    assert holes == []


def test_ocr_percent_still_sizes_the_named_holes() -> None:
    """Direct OCR of this FAX writes ``穴は13％`` for ``穴は 13φ``."""
    holes = _holes(_normalize_vision_ir(_fax_page1(), ocr_text="MAIL SHEET 切板 穴は13％"))
    assert len(holes) == 9
    assert {f["diameter"] for f in holes} == {13.0}


def test_existing_features_are_not_duplicated() -> None:
    doc = _fax_page1(features=[
        {"kind": "hole", "id": "h1", "center": [40, 72.5], "diameter": 13},
    ])
    holes = _holes(_normalize_vision_ir(doc, ocr_text="穴は 13φ"))
    assert [f["id"] for f in holes if f["id"] == "h1"] == ["h1"]


def test_a_parsed_dump_still_gains_the_holes() -> None:
    """The live path re-runs normalize on ``vision_result.ir.model_dump()`` after
    the VLM parse already succeeded with ``features: []``."""
    first = _normalize_vision_ir(_fax_page1())
    assert _holes(first) == []
    parsed = parse_sketch_ir(first)
    assert parsed.ir is not None
    repaired = _normalize_vision_ir(parsed.ir.model_dump(), ocr_text="穴は 13φ")
    assert {f["id"] for f in _holes(repaired)} == {f"h{i}" for i in range(1, 10)}
    assert all(f["diameter"] == 13.0 for f in _holes(repaired))


def test_the_pipeline_fill_uses_ocr_already_in_hand() -> None:
    """No extra OCR round-trip when the ingest already said ``穴は 13φ``."""
    import asyncio

    from factory_pipeline import _fill_holes_the_model_named

    parsed = parse_sketch_ir(_normalize_vision_ir(_fax_page1()))
    result, _, _ = asyncio.run(_fill_holes_the_model_named(
        parsed, ocr_text="穴は 13φ", payload={"chunks": []}, page=None,
    ))
    assert result.ir is not None
    assert len([f for f in result.ir.features if getattr(f, "kind", None) == "hole"]) == 9


def _fax_page3():
    return {
        "units": "mm",
        "view": "front",
        "entities": [{
            "kind": "rect", "id": "plate", "corner": [0, 0],
            "width": 258, "height": 53.5,
        }],
        "features": [],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 258, "target": "plate.w"},
            {"type": "linear", "id": "d1", "value": 31, "target": "ha1"},
            {"type": "linear", "id": "d2", "value": 420, "target": "ha2"},
            {"type": "linear", "id": "d3", "value": 31, "target": "ha3"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "clarify": [],
    }


def test_this_page_owns_the_bore_size() -> None:
    """Page 3 writes ``5φ穴``. Page 1 of the same FAX writes ``穴は 13φ``.

    Concatenating the whole document into the filler sized ha1..ha3 at Ø13
    (measured 2026-09-13, job 795a718e). The page that named the holes owns
    their diameter.
    """
    from factory_pipeline import _ocr_that_sizes_named_holes

    assert _ocr_that_sizes_named_holes(
        "発注 KEYTEC t3.2 切板 (ミガキ) 穴は 13φ",
        "t3.2 L曲げ 5φ穴 ℓ=2582",
    ) == "t3.2 L曲げ 5φ穴 ℓ=2582"
    repaired = _normalize_vision_ir(
        _fax_page3(),
        ocr_text=_ocr_that_sizes_named_holes(
            "穴は 13φ MAIL SHEET", "t3.2 L曲げ 5φ穴 ℓ=2582"
        ),
    )
    holes = _holes(repaired)
    assert {f["id"] for f in holes} == {"ha1", "ha2", "ha3"}
    assert all(f["diameter"] == 5.0 for f in holes)
