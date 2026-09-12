"""A dimension naming a property the model has no concept of is carried, not gated.

MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange. The vision lane read the sheet's
hole-pattern spans correctly -- 62 between the M8 centres, 60.1 between the M5 centres,
40 from the centre to an M5 -- and bound them to properties of the OUTLINE that no
entity kind has: `outline.w_inner`, `outline.h_inner`, `outline.w_inner_top`,
`outline.h_inner_bottom`. Each resolved to None, and four correct readings became one
hard `dimension_mismatch` that told the operator to go and check a plate whose every
edge already matched.

`outline.w` = 80 either agrees with the model or it does not. `outline.w_inner` = 62
cannot do either: no model in this kernel has a `w_inner`, so no model can satisfy it
and none can contradict it. That is the same shape of fact as `corner_radius`,
`ambiguous_hole_linear` and `pcd_datum` -- the number is real, nothing in the solid
measures it -- and it gets the same answer: a visible row, never a gate.

The vocabulary itself is the load-bearing part, so it is pinned here against the
resolver rather than trusted: every name in KNOWN_DOTTED_PROPS must actually resolve.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import KNOWN_DOTTED_PROPS, build_tolerance_report
from factory_kernel.verify import verify_sketch_ir

# The four the flange carried, verbatim.
INVENTED = [
    ("w_inner", "outline.w_inner", 62.0),
    ("h_inner", "outline.h_inner", 60.1),
    ("w_inner_top", "outline.w_inner_top", 60.1),
    ("h_inner_bottom", "outline.h_inner_bottom", 40.0),
]


def _dim(did: str, target: str, value: float, type_: str = "linear"):
    return {"type": type_, "id": did, "value": value, "target": target, "source": "vlm"}


def _ir(dims):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [
            {"kind": "rect", "id": "outline", "corner": [0.0, 0.0], "width": 80.0, "height": 80.0},
            {"kind": "circle", "id": "circle_center", "center": [40.0, 40.0], "diameter": 12.0},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [9.0, 9.0], "diameter": 8.0},
            {"kind": "rect_cutout", "id": "win", "corner": [20.0, 20.0],
             "width": 8.0, "height": 8.0},
        ],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


THE_FLANGE = [
    _dim("w", "outline.w", 80.0), _dim("h", "outline.h", 80.0), _dim("t", "outline.t", 8.0),
    *[_dim(did, target, value) for did, target, value in INVENTED],
]


@pytest.mark.parametrize("did,target,value", INVENTED)
def test_each_invented_property_is_carried_as_advisory(did: str, target: str, value: float) -> None:
    row = next(r for r in build_tolerance_report(_ir(THE_FLANGE)) if r["id"] == did)
    assert row["note"] == "unbindable_target", row
    assert row["ok"] is True and row["matched"] is None and row["resolved"] is None, row
    assert row["requested"] == value, row


def test_the_flange_is_no_longer_a_dimension_mismatch() -> None:
    report = verify_sketch_ir(_ir(THE_FLANGE), ocr_text="80 x 80 t8 4-M8 4-M5 P.C.D85")
    assert "dimension_mismatch" not in [i.code for i in report.issues], report.issues


def test_a_real_disagreement_is_still_a_mismatch() -> None:
    """The rule is about the PROPERTY NAME, not about being unresolved: a known
    property that disagrees is exactly what the gate exists for.

    The disagreement has to be one the resolver REFUSES to apply, or applying it is
    what makes it agree -- `outline.w = 150` simply resizes the plate. A Ø60 bore is
    outside the plausible bore band, so it is not applied and the row stands at odds
    with the Ø8 hole that is there.
    """
    report = verify_sketch_ir(_ir([_dim("d", "h1.d", 60.0)]), ocr_text="80 x 80 t8")
    codes = [i.code for i in report.issues]
    assert "dimension_mismatch" in codes, codes


def test_an_undotted_target_is_untouched() -> None:
    """`thickness`, `h1`, a bare entity id — none of them is a dotted property."""
    rows = build_tolerance_report(_ir([_dim("ocr_t", "thickness", 8.0)]))
    assert next(r for r in rows if r["id"] == "ocr_t")["note"] != "unbindable_target"


@pytest.mark.parametrize("prop", sorted(KNOWN_DOTTED_PROPS))
def test_every_name_in_the_vocabulary_actually_resolves(prop: str) -> None:
    """Mutation guard on the set itself. If a property is listed here but the resolver
    cannot read it, this rule would gate a dimension the model DOES satisfy; if the
    resolver learns one that is not listed, that dimension is silently excused."""
    # Each property against an entity that HAS it: a bore and a centre belong to the
    # hole, a corner and its x/y to the cutout, width/height/thickness to the outline.
    owner = {
        "d": "h1", "dia": "h1", "diameter": "h1",
        "center.x": "h1", "center.y": "h1", "cx": "h1", "cy": "h1",
        "x": "win", "y": "win", "corner.x": "win", "corner.y": "win",
    }.get(prop, "outline")
    rows = build_tolerance_report(_ir([_dim("probe", f"{owner}.{prop}", 8.0)]))
    row = next(r for r in rows if r["id"] == "probe")
    assert row["note"] != "unbindable_target", (prop, row)
    assert row["resolved"] is not None, (prop, row)
