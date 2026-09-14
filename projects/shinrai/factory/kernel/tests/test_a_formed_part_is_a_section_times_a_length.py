"""An L or a Z is a cross-section extruded along its LENGTH.

MEASURED 2026-09-14 on 452-260702-100-KS-452, whose pages 2 and 3 are `t3.2 Z曲げ` and
`t3.2 L曲げ`, each `ℓ=2582` long. Three separate numbers were wrong at once:

  * `ℓ = 2582` became a LEG. The leg fallback takes the two largest linears on the page,
    and the length is the largest number a long bar carries. Nothing ever supplied a
    length, so the extrude fell to its own visible default --
    `max(min(leg) * 0.35, 20t, 25)` = 40 -- and a 2582 mm bar was modelled as a
    2582 x 70 section 40 mm long. The `bend` dict has read `length` all along.
  * The GAUGE was the 2.0 mm default. Every thickness pattern wanted a separator
    (`t = 3.2`, `Thickness: 3.2`) and a Japanese sheet writes `t3.2`, tight -- which is
    exactly what `harvest_sheet_thickness` exists to read. 60 % of material, twice.
  * `_apply_thickness_to_extrude` then stamped that gauge ONTO the extrude, so even the
    40 mm became 3.2. The wall thickness of a formed part is already in the polygon;
    its extrude is the length. `merge.sanitize_plate_extrude` has skipped polygon
    profiles for this reason all along, and this pass never learned to.
"""
from __future__ import annotations

import pytest

from factory_kernel.cad_j_repair import (
    _infer_bend_meta_from_ocr,
    _repair_bend_to_l_profile,
)
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import _apply_thickness_to_extrude

#: The three formed parts on the fax, as their pages read.
P3_L = "t3.2 L曲げ (ミガキ) 70 66.5 ℓ=2582 5φ穴 53.5 13"
P2_Z = "t3.2 Z曲げ (黒皮でok) 125 128.2 69.7 70 66.8 穴は13φ ℓ=2582"
P2_SMALL_L = "t2.3 L曲げ (黒皮でok) 50.3 50 25 25 5φ穴"


@pytest.mark.parametrize(
    ("ocr", "legs", "thickness", "length"),
    [
        (P3_L, (70.0, 66.5), 3.2, 2582.0),
        (P2_Z, (128.2, 125.0), 3.2, 2582.0),
        (P2_SMALL_L, (50.3, 50.0), 2.3, None),
    ],
)
def test_the_section_the_gauge_and_the_length_are_read(ocr, legs, thickness, length):
    meta = _infer_bend_meta_from_ocr(ocr)
    assert meta is not None, ocr
    assert (meta["leg_a"], meta["leg_b"]) == legs, meta
    assert meta["thickness"] == thickness, meta
    assert meta.get("length") == length, meta


def test_the_length_is_kept_out_of_the_legs() -> None:
    """The length is the largest number a long bar carries, and the leg fallback takes
    the largest numbers -- so without excluding it, it IS a leg."""
    meta = _infer_bend_meta_from_ocr(P3_L)
    assert 2582.0 not in (meta["leg_a"], meta["leg_b"]), meta


def _flat_ir(ocr: str) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 258.0, "height": 53.5}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "metadata": {"ocr_text": ocr},
    }


def test_the_bar_is_extruded_by_its_length() -> None:
    out = _repair_bend_to_l_profile(_flat_ir(P3_L), P3_L)
    ir = parse_sketch_ir(out).ir
    heights = [float(o.height) for o in ir.ops if o.kind == "extrude"]
    assert heights == [2582.0], heights


def test_the_thickness_pass_leaves_a_formed_profile_alone() -> None:
    """The one that undid the other two: a gauge stamped onto a length."""
    out = _repair_bend_to_l_profile(_flat_ir(P3_L), P3_L)
    ir = parse_sketch_ir(out).ir
    _apply_thickness_to_extrude(ir)
    heights = [float(o.height) for o in ir.ops if o.kind == "extrude"]
    assert heights == [2582.0], f"the bar was re-cut to its own wall thickness: {heights}"


def test_a_flat_plate_still_takes_its_gauge() -> None:
    """The pass must keep doing its job for the parts it was written for."""
    ir = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 308.0, "height": 170.0}],
        "dimensions": [{"type": "linear", "id": "t", "value": 3.2, "target": "plate.t"}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1.0, "op": "add"}],
    }).ir
    _apply_thickness_to_extrude(ir)
    assert [float(o.height) for o in ir.ops] == [3.2]


#: Page 2's length as the doc lane copies it out: the chain, unevaluated.
Z_CHAIN = (
    "t3.2 Z曲げ "
    "Total Length: 25 + 49 + 160 + 49 + 650 + 49 + 160 + 49 + 650 + 49 + 160 + 49 "
    "+ 200 + 49 + 160 + 49 + 25 "
    "Profile Dimensions (Side View): Total Height: 125 mm Overall Height: 128.2 mm 穴は13φ"
)


def test_a_length_stated_as_a_sum_is_a_length() -> None:
    """A long bar is dimensioned by the chain running along it, and the doc lane copies
    that chain out rather than adding it up. Seventeen terms, and their sum is exactly
    the `ℓ=2582` written on page 3 for the same bar."""
    meta = _infer_bend_meta_from_ocr(Z_CHAIN)
    assert meta["length"] == 2582.0, meta


def test_no_term_of_the_chain_is_a_leg() -> None:
    """Every term is a position ALONG the bar. The largest is 650 -- a gap between hole
    groups -- and it became a leg of a 125 mm section."""
    meta = _infer_bend_meta_from_ocr(Z_CHAIN)
    assert (meta["leg_a"], meta["leg_b"]) == (128.2, 125.0), meta
    assert 650.0 not in (meta["leg_a"], meta["leg_b"]), meta


def test_a_single_number_is_not_a_chain() -> None:
    """`Total Length: 227 mm` is an overall, and the existing reader already binds it.
    Only a `+`-joined chain is summed."""
    meta = _infer_bend_meta_from_ocr("t3.2 L曲げ Total Length: 227 mm 70 66.5")
    assert meta.get("length") is None, meta
