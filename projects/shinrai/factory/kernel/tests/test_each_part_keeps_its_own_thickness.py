"""A thickness that names a profile belongs to that profile.

MEASURED 2026-09-13 on 452-260702-100-KS-452, a three-page Metalman fax carrying five
parts. Pages 1 and 3 were read correctly at t3.2 -- the sheet says `t3.2 切板` and
`t3.2 L曲げ` in its own handwriting -- and page 2's plate came back at 10.

`combine_page_irs` joined them keeping each page's own extrude: 3.2, 10, 3.2. Then
`_apply_thickness_to_extrude` took `max()` of every thickness on the IR and stamped it
onto every add extrude, so all three became 10 mm. Two 3.2 mm plates were quoted at
three times their material, and the operator's toolbar read `t=10` for a sheet that says
3.2 twice.

The `max()` is right for ONE part -- it is there so a conflicting OCR pair (0.25 vs 0.5)
cannot leave the solid on an unrelated preview height -- and a sheet of several parts is
not one part. A sheet holds parts of different gauges all the time.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import _apply_thickness_to_extrude, _thickness_by_profile


def _ir(parts, *, extra_dims=()):
    """``parts`` is (profile_id, width, stated_thickness_or_None, op_height)."""
    entities, ops, dims = [], [], list(extra_dims)
    for i, (pid, width, stated, height) in enumerate(parts):
        entities.append({"kind": "rect", "id": pid, "corner": [i * 400.0, 0.0],
                         "width": width, "height": 100.0})
        ops.append({"kind": "extrude", "profile": pid, "height": height, "op": "add"})
        dims.append({"type": "linear", "id": f"{pid}_w", "value": width,
                     "target": f"{pid}.w"})
        if stated is not None:
            dims.append({"type": "linear", "id": f"{pid}_t", "value": stated,
                         "target": f"{pid}.t"})
    return parse_sketch_ir({
        "units": "mm", "view": "front", "entities": entities,
        "dimensions": dims, "features": [], "ops": ops,
    }).ir


#: KS-452 as the pages were joined: two plates that state 3.2, one that states 10.
KS452 = [("p1_plate", 308.0, 3.2, 3.2), ("p2_plate", 69.7, 10.0, 10.0),
         ("p3_plate", 258.0, 3.2, 3.2)]


def _heights(ir):
    return [(str(o.profile), float(o.height)) for o in ir.ops]


def test_the_thickest_part_does_not_set_the_others() -> None:
    ir = _ir(KS452)
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("p1_plate", 3.2), ("p2_plate", 10.0), ("p3_plate", 3.2)]


def test_a_part_that_states_nothing_takes_the_document_s() -> None:
    """The fallback is the point of `max()` and it still applies -- to the part that
    has no number of its own, which is who it was for."""
    ir = _ir([("p1_plate", 308.0, 3.2, 3.2), ("p2_plate", 200.0, None, 99.0)])
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("p1_plate", 3.2), ("p2_plate", 3.2)]


def test_one_part_still_behaves_exactly_as_before() -> None:
    """A single plate with a conflicting OCR pair keeps the larger: that rule is why
    `max()` exists and this must not have changed it."""
    ir = _ir([("plate", 300.0, None, 1.0)], extra_dims=[
        {"type": "linear", "id": "t_a", "value": 0.25, "target": "thickness"},
        {"type": "linear", "id": "t_b", "value": 0.5, "target": "thickness"},
    ])
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("plate", 0.5)]


def test_two_numbers_for_one_part_state_neither() -> None:
    """A profile dimensioned 3.2 AND 6.0 has not said which. It falls back with the
    rest rather than this picking a winner it has no grounds to pick."""
    ir = _ir([("p1_plate", 308.0, 3.2, 3.2)], extra_dims=[
        {"type": "linear", "id": "p1_t2", "value": 6.0, "target": "p1_plate.t"},
    ])
    assert _thickness_by_profile(ir) == {}
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("p1_plate", 6.0)], "the document's largest, as before"


def test_only_the_dotted_spelling_names_a_part() -> None:
    """`t` and `thickness` are the document's; `<profile>.t` is one part's."""
    ir = _ir([("p1_plate", 308.0, 3.2, 3.2), ("p2_plate", 200.0, None, 1.0)],
             extra_dims=[{"type": "linear", "id": "t", "value": 9.0, "target": "t"}])
    assert _thickness_by_profile(ir) == {"p1_plate": 3.2}
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("p1_plate", 3.2), ("p2_plate", 9.0)]


def test_a_cut_is_not_given_the_sheet_gauge() -> None:
    """Only ADD extrudes take a thickness -- a cut's depth is its own number."""
    ir = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0,
             "height": 100.0},
            {"kind": "rect", "id": "win", "corner": [10, 10], "width": 20.0,
             "height": 20.0},
        ],
        "dimensions": [{"type": "linear", "id": "t", "value": 3.2, "target": "plate.t"}],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": 1.0, "op": "add"},
            {"kind": "extrude", "profile": "win", "height": 50.0, "op": "cut"},
        ],
    }).ir
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("plate", 3.2), ("win", 50.0)]


def test_a_formed_part_s_gauge_is_not_the_flat_plate_s_reading() -> None:
    """MEASURED 2026-11-26 on 4586-HT: once the channel was formed, the one flat plate left took the channel's
    OCR-read 6 mm over its own note's 4 -- the one-plate rule read every `.t` on the document as its own."""
    ir = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [
            {"kind": "polygon", "id": "p1_l_profile",
             "points": [[0, 0], [150, 0], [150, 6], [6, 6], [6, 44], [0, 44]]},
            {"kind": "rect", "id": "p1b_plate", "corner": [170, 0], "width": 170, "height": 125},
        ],
        "dimensions": [
            {"type": "linear", "id": "p1_thickness", "value": 6.0, "target": "p1_l_profile.t", "source": "ocr_callout"},
            {"type": "linear", "id": "p1b_note_thickness", "value": 4.0, "target": "p1b_plate.t", "source": "vlm"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "p1_l_profile", "height": 150.0, "op": "add"},
                {"kind": "extrude", "profile": "p1b_plate", "height": 6.0, "op": "add"}],
    }).ir
    _apply_thickness_to_extrude(ir)
    assert _heights(ir) == [("p1_l_profile", 150.0), ("p1b_plate", 4.0)]
