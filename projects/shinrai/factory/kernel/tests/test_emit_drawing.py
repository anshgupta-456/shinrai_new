"""CADIMPROVEMENTPLAN20260828 §9 — the drawing that comes back out.

The quote packet ends with a drawing. Until now the pipeline could read one and could
not produce one, so a part it understood completely still left the shop with the
customer's original sheet and a number attached.

Two properties are worth testing and the rest is layout: the drawing is projected by the
SAME engine the verification uses (so it cannot show a different part from the one we
checked), and its dimensions come off the feature tree rather than from a heuristic (so
a datum missing from the drawing is a datum missing from the model — a finding, not a
formatting problem).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.emit_drawing import (
    auto_dimensions,
    build_sheet,
    emit_drawing_dxf,
    lay_out,
    title_block,
    uncovered_datums,
)
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.reproject import project
from factory_kernel.resolve import resolve

PLATE = {
    "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60}],
    "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
    "features": [{"kind": "hole", "id": "h1", "center": [50, 30], "diameter": 20}],
    "manufacturing": {"material": "SS400", "part_number": "A-1332", "revision": "B"},
}


def _ir(doc: dict):
    res = parse_sketch_ir(doc)
    assert res.ir is not None, res.errors
    return res.ir


# ── one projection engine, two consumers ────────────────────────────────────

def test_the_drawing_uses_the_same_projection_as_the_verification() -> None:
    """A second projection path would eventually disagree with the first, and the
    disagreement surfaces as a customer holding a drawing that is not the STEP."""
    ir = _ir(PLATE)
    model = resolve(ir)
    sheet = lay_out(model)
    assert sheet.views["front"].outer == project(model, "front").outer
    assert sheet.views["top"].principal_dims == project(model, "top").principal_dims


def test_all_three_views_are_laid_out_without_overlapping() -> None:
    sheet = lay_out(resolve(_ir(PLATE)))
    assert set(sheet.views) == {"front", "top", "side"}
    front_w, _front_h = sheet.views["front"].principal_dims
    assert sheet.placements["side"][0] > front_w, "the side view clears the front view"
    assert sheet.placements["top"][1] < 0, "first angle puts the top view BELOW"


def test_a_model_that_cannot_be_projected_says_so_instead_of_drawing_nothing() -> None:
    """Lines are not a profile. A 2-D sketch WITH a profile still draws — resolve gives
    it a preview extrude — so the case that must fail loudly is the one with no closed
    shape at all."""
    res = parse_sketch_ir({
        "entities": [{"kind": "line", "id": "l1", "start": [0, 0], "end": [10, 0]}]
    })
    ir = res.ir
    assert ir is not None

    sheet = lay_out(resolve(ir))
    assert sheet.views == {}
    assert "no front view" in sheet.notes[0]

    with pytest.raises(ValueError):
        emit_drawing_dxf(ir)


# ── dimensions come off the feature tree ────────────────────────────────────

def test_the_overall_size_and_thickness_are_stated() -> None:
    dims = {d.label: d.value for d in auto_dimensions(_ir(PLATE))}
    assert dims["W"] == 100.0 and dims["H"] == 60.0 and dims["t"] == 10.0


def test_every_hole_states_its_diameter_and_its_position() -> None:
    dims = auto_dimensions(_ir(PLATE))
    labels = {d.label for d in dims}
    assert "Ø20" in labels
    assert {"h1·X", "h1·Y"} <= labels


def test_a_realized_feature_states_its_own_parameters() -> None:
    ir = _ir({
        **PLATE,
        "features": [{
            "kind": "feature", "id": "cb1", "feature_type": "counterbore",
            "center": [50, 30],
            "params": {"thru_dia": 7, "cbore_dia": 12, "cbore_depth": 4},
        }],
    })
    labels = {d.label for d in auto_dimensions(ir)}
    assert "counterbore·cbore_depth" in labels
    assert "counterbore·thru_dia" in labels


def test_a_non_numeric_parameter_is_not_dimensioned() -> None:
    """A thread spec is a note, not a measurement — stating 'M8 = 0' would be nonsense."""
    ir = _ir({
        **PLATE,
        "features": [{
            "kind": "feature", "id": "t1", "feature_type": "thread",
            "center": [50, 30], "params": {"spec": "M8", "pitch": 1.25},
        }],
    })
    labels = {d.label for d in auto_dimensions(ir)}
    assert not any(label.endswith("·spec") for label in labels)
    assert "thread·pitch" in labels


def test_a_cut_op_states_its_depth() -> None:
    ir = _ir({
        "entities": [
            {"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60},
            {"kind": "rect", "id": "w", "corner": [10, 10], "width": 20, "height": 20},
        ],
        "ops": [
            {"kind": "extrude", "profile": "p", "height": 10},
            {"kind": "extrude", "profile": "w", "height": 4, "op": "cut"},
        ],
    })
    assert any(d.label == "cut·w" and d.value == 4.0 for d in auto_dimensions(ir))


def test_a_shaft_states_its_revolve() -> None:
    from factory_kernel.view_fusion import ShaftStep, shaft_ir

    ir = _ir(shaft_ir([ShaftStep(20, 30), ShaftStep(30, 15)]))
    assert any(d.kind == "angle" for d in auto_dimensions(ir))


# ── the P6 round-trip property, in its cheapest honest form ────────────────

def test_a_complete_drawing_leaves_no_datum_unstated() -> None:
    ir = _ir(PLATE)
    assert uncovered_datums(ir, auto_dimensions(ir)) == []


def test_an_unstated_feature_is_reported_rather_than_quietly_omitted() -> None:
    """A drawing that omits a datum cannot be re-ingested into the tree it came from."""
    ir = _ir(PLATE)
    dims = [d for d in auto_dimensions(ir) if d.source != "h1"]
    assert uncovered_datums(ir, dims) == ["h1"]


def test_the_sheet_carries_the_omission_as_a_note() -> None:
    ir = _ir({
        **PLATE,
        "features": [
            {"kind": "hole", "id": "h1", "center": [50, 30], "diameter": 20},
            {"kind": "feature", "id": "note1", "feature_type": "mystery", "params": {}},
        ],
    })
    sheet = build_sheet(ir)
    assert sheet.notes and "note1" in sheet.notes[0]


# ── the title block states what was specified, and nothing else ────────────

def test_the_title_block_carries_manufacturing_metadata() -> None:
    block = title_block(_ir(PLATE))
    assert block["MATERIAL"] == "SS400"
    assert block["PART No."] == "A-1332"
    assert block["REV."] == "B"


def test_an_unspecified_field_is_left_blank_not_filled_in() -> None:
    """A generated drawing that says SS400 because most plates are SS400 will be read
    as a specification by the shop that receives it."""
    ir = _ir({**PLATE, "manufacturing": {}})
    block = title_block(ir)
    assert block["MATERIAL"] == "" and block["FINISH"] == ""


def test_the_projection_convention_is_declared() -> None:
    """Unlabelled projection is how a part gets mirrored."""
    assert title_block(_ir(PLATE))["PROJECTION"] == "FIRST ANGLE"
    assert title_block(_ir(PLATE), locale="ja")["投影法"] == "第一角法"


def test_the_title_block_follows_the_ui_locale() -> None:
    block = title_block(_ir(PLATE), locale="ja")
    assert block["材質"] == "SS400"
    assert "スリスティバース" in block["作成"]


# ── the DXF itself ──────────────────────────────────────────────────────────

def test_the_dxf_has_the_expected_structure_and_layers() -> None:
    dxf = emit_drawing_dxf(_ir(PLATE))
    assert dxf.startswith("0\nSECTION\n2\nENTITIES\n")
    assert dxf.rstrip().endswith("EOF")
    for layer in ("VIEWS", "HOLES", "DIMS", "TITLE"):
        assert f"8\n{layer}\n" in dxf, layer


def test_the_geometry_and_the_annotations_are_on_separate_layers() -> None:
    """The first thing a shop does with a generated drawing is turn our notes off."""
    dxf = emit_drawing_dxf(_ir(PLATE))
    views_section = dxf.split("8\nDIMS\n")[0]
    assert "LWPOLYLINE" in views_section
    assert "0\nTEXT\n8\nDIMS\n" in dxf


def test_the_dxf_states_the_material_and_the_dimensions() -> None:
    dxf = emit_drawing_dxf(_ir(PLATE))
    assert "SS400" in dxf
    assert "W = 100" in dxf and "t = 10" in dxf


def test_a_japanese_sheet_is_japanese_throughout() -> None:
    dxf = emit_drawing_dxf(_ir(PLATE), locale="ja")
    assert "材質: SS400" in dxf
    assert "第一角法" in dxf


def test_text_scales_with_the_part_so_a_3mm_part_is_readable() -> None:
    small = _ir({
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 3, "height": 2}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 0.5}],
    })
    big = _ir({
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 3000, "height": 2000}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 50}],
    })

    def _height(dxf: str) -> float:
        block = dxf.split("0\nTEXT\n")[1]
        return float(block.split("40\n")[1].split("\n")[0])

    assert _height(emit_drawing_dxf(small)) < _height(emit_drawing_dxf(big))
