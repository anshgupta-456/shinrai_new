"""A radius is drawn inside the part, so an outline may not exceed its own extent.

MEASURED 2026-09-13 on 596-260702-3147-BIN, a brass strip. The read was otherwise
excellent -- 9 x 30, R4.5, three holes at 4.5 / 15 / 25.5, and a 4.5+10.5+10.5+4.5
chain that sums to exactly 30 -- but the outline ran its straight sides the full 30 and
then put the semicircular end cap on top of them. The part measured 34.5 against its own
`outline.h` of 30: 15 % too much brass on every one of eight pieces.

It arrived as `dimension_target_not_a_rect` + `dimension_mismatch`, score 0.00, blocked,
and the repair lane had no operator that could act -- the rebuild-from-extent answers
those codes by discarding the arcs, which is how a rounded part ships square.

The stated number wins here not because a callout always outranks a shape, but because
THIS shape contradicts itself: the path carries `outline.h = 30` and then spans 34.5.
One of the two is wrong, and the one the drawing writes down is the one a person checked.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_outline_exceeding_stated_extent
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import path_extent
from factory_kernel.verify import verify_sketch_ir


def _ir(segments, *, w=9.0, h=30.0, start=(0.0, 0.0), extra_dims=()):
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "path", "id": "outline", "start": list(start),
                      "closed": True, "segments": segments}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "outline.w"},
            {"type": "linear", "id": "h", "value": h, "target": "outline.h"},
            *extra_dims,
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 2.0}],
    }


#: The strip exactly as the reader returned it: sides to 30, then the cap on top.
CAP_ON_TOP = [
    {"kind": "line", "to": [9.0, 0.0]},
    {"kind": "line", "to": [9.0, 30.0]},
    {"kind": "arc", "to": [0.0, 30.0], "radius": 4.5, "sweep": "ccw"},
    {"kind": "line", "to": [0.0, 0.0]},
]


def _outline(ir):
    return parse_sketch_ir(ir).ir.entities[0]


def _extent(ir):
    x0, y0, x1, y1 = path_extent(_outline(ir))
    return round(x1 - x0, 3), round(y1 - y0, 3)


def test_the_cap_comes_back_inside_the_stated_height() -> None:
    assert _extent(_ir(CAP_ON_TOP)) == (9.0, 34.5), "the fixture is the bug"
    out = _repair_outline_exceeding_stated_extent(_ir(CAP_ON_TOP), "")
    assert out is not None, "nothing repaired the overshoot"
    assert _extent(out) == (9.0, 30.0)


def test_the_radius_survives_the_repair() -> None:
    """Re-seating is not straightening. A rebuild that squares the end would satisfy
    the extent just as well and ship the wrong part."""
    out = _repair_outline_exceeding_stated_extent(_ir(CAP_ON_TOP), "")
    arcs = [s for s in _outline(out).segments if type(s).__name__ == "ArcSegment"]
    assert arcs, "the cap was straightened away"
    assert all(abs(float(a.radius) - 4.5) < 1e-6 for a in arcs), arcs
    stamp = (out.get("metadata") or {}).get("outline_reseated_in_extent") or {}
    assert stamp["outline"]["was"] == [9.0, 34.5]
    assert stamp["outline"]["radii"] == {"top_left": 4.5, "top_right": 4.5}


def test_the_repaired_strip_verifies() -> None:
    before = verify_sketch_ir(parse_sketch_ir(_ir(CAP_ON_TOP)).ir, ocr_text="")
    assert not before.ok and "dimension_target_not_a_rect" in {i.code for i in before.issues}
    out = _repair_outline_exceeding_stated_extent(_ir(CAP_ON_TOP), "")
    after = verify_sketch_ir(parse_sketch_ir(out).ir, ocr_text="")
    assert after.ok, [i.code for i in after.issues]


def test_an_outline_that_already_fits_is_left_alone() -> None:
    fits = [
        {"kind": "line", "to": [9.0, 0.0]},
        {"kind": "line", "to": [9.0, 25.5]},
        {"kind": "arc", "to": [4.5, 30.0], "radius": 4.5, "sweep": "ccw"},
        {"kind": "arc", "to": [0.0, 25.5], "radius": 4.5, "sweep": "ccw"},
        {"kind": "line", "to": [0.0, 0.0]},
    ]
    assert _repair_outline_exceeding_stated_extent(_ir(fits), "") is None


def test_a_slanted_edge_is_not_a_rounded_rectangle() -> None:
    """`rounded_rect_path` can only build axis-aligned sides, and nothing else here
    refuses this one.

    Convex, one axis already right, both arc ends exactly on corners, and a rebuild
    that would REMOVE material so the direction check passes -- every other guard says
    yes. Only the slant says no, and squaring it would hand back a part 1 mm wider at
    the bottom than the one that was drawn.
    """
    slanted = [
        {"kind": "line", "to": [9.0, 0.0]},
        {"kind": "line", "to": [9.0, 30.0]},
        {"kind": "arc", "to": [0.0, 30.0], "radius": 4.5, "sweep": "ccw"},
        {"kind": "line", "to": [1.0, 0.0]},
    ]
    assert _repair_outline_exceeding_stated_extent(
        _ir(slanted, start=(1.0, 0.0)), "") is None


def test_a_notched_outline_is_not_a_rounded_rectangle() -> None:
    """Every line axis-aligned, every arc at a corner, eight segments like a plain
    rounded rectangle -- and still not one. What separates them is that this one turns
    both ways. Rebuilding it would fill the bite and return a part with no slot in it."""
    notched = [
        {"kind": "line", "to": [9.0, 0.0]},
        {"kind": "line", "to": [9.0, 12.0]},
        {"kind": "line", "to": [6.0, 12.0]},
        {"kind": "line", "to": [6.0, 18.0]},
        {"kind": "line", "to": [9.0, 18.0]},
        {"kind": "line", "to": [9.0, 30.0]},
        {"kind": "arc", "to": [0.0, 30.0], "radius": 4.5, "sweep": "ccw"},
        {"kind": "line", "to": [0.0, 0.0]},
    ]
    assert len(notched) == 8, "the point is that a bite fits inside a plain count"
    assert _repair_outline_exceeding_stated_extent(_ir(notched), "") is None


def test_an_outline_with_no_arc_is_not_this_problem() -> None:
    """A plain rectangle that overshoots is a scale error, not an appended cap, and
    `rounded_rect_path` would only restate it at the stated size -- hiding the fault."""
    plain = [
        {"kind": "line", "to": [9.0, 0.0]},
        {"kind": "line", "to": [9.0, 34.5]},
        {"kind": "line", "to": [0.0, 34.5]},
        {"kind": "line", "to": [0.0, 0.0]},
    ]
    assert _repair_outline_exceeding_stated_extent(_ir(plain), "") is None


def test_both_axes_wrong_is_not_an_appended_cap() -> None:
    """A cap lengthens ONE axis.

    A shape over on BOTH is the wrong size, not the wrong end, and re-seating it would
    quietly restate it at a size nothing measured. Kept small enough on each axis that
    the arcs still land near corners and the radii still fit -- so this is the guard
    that refuses it, not the radius cap.
    """
    big = [
        {"kind": "line", "to": [10.0, 0.0]},
        {"kind": "line", "to": [10.0, 29.0]},
        {"kind": "arc", "to": [8.0, 31.0], "radius": 2.0, "sweep": "ccw"},
        {"kind": "line", "to": [2.0, 31.0]},
        {"kind": "arc", "to": [0.0, 29.0], "radius": 2.0, "sweep": "ccw"},
        {"kind": "line", "to": [0.0, 0.0]},
    ]
    assert _extent(_ir(big)) == (10.0, 31.0), "over on both axes, by little"
    assert _repair_outline_exceeding_stated_extent(_ir(big), "") is None


def test_without_both_numbers_no_corner_can_be_placed() -> None:
    ir = _ir(CAP_ON_TOP)
    ir["dimensions"] = [d for d in ir["dimensions"] if d["id"] != "w"]
    assert _repair_outline_exceeding_stated_extent(ir, "") is None


def test_the_repair_is_reachable_from_the_lane() -> None:
    """Registering an operator is not the same as being able to reach it."""
    from factory_kernel.cad_j_repair import repair_ir_from_verify

    out = repair_ir_from_verify(_ir(CAP_ON_TOP), "")
    assert (out.get("metadata") or {}).get("outline_reseated_in_extent"), out.get("metadata")
    assert verify_sketch_ir(parse_sketch_ir(out).ir, ocr_text="").ok


def test_a_reseated_outline_tells_the_operator() -> None:
    """Re-seating is the right correction and still a change to the part's shape.

    It is made because two readings contradict each other, so which end is which is
    exactly what this cannot know: 596-260702-3147-BIN draws BOTH ends of its strip
    round, the reader reported one arc, and the modelled part therefore has a square end
    the drawing does not. Inventing the second cap would be guessing. Saying so is not,
    and a part whose outline was rebuilt is not one to quote unseen.
    """
    from factory_kernel.clarify_policy import is_blocking
    from factory_kernel.standing_notes import standing_notes, with_standing_notes

    out = _repair_outline_exceeding_stated_extent(_ir(CAP_ON_TOP), "")
    notes = standing_notes(out)
    codes = [n["code"] for n in notes]
    assert "outline_reseated_note" in codes, codes

    note = next(n for n in notes if n["code"] == "outline_reseated_note")
    assert "34.5" in note["message_en"] and "30.0" in note["message_en"], note
    assert note["message_ja"].strip(), "the operator may be reading Japanese"

    assert not is_blocking(["outline_reseated_note"]), "it asks; it does not stop"
    assert len(with_standing_notes(out, notes)) == len(notes), "and never twice"


def test_an_untouched_outline_says_nothing() -> None:
    from factory_kernel.standing_notes import standing_notes

    assert standing_notes(_ir(CAP_ON_TOP)) == []
