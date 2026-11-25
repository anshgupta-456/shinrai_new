"""A radius dimensioned from a centre off the part is a bite out of its edge.

MEASURED 2026-09-07. normaldrawing_1 is 1150 x 550 x 3.2 with a large arc cut out of its
top edge, and that arc is 63.6 % of the part's volume — the pipeline emitted a plain
rectangle and said nothing about it, the single largest defect in the factory lane. The
sheet places the arc with a stack on the part's right reading 551 then 215: the radius,
then the distance from the arc's lowest point to the bottom edge. Their sum, 766, is the
centre height, and the plate is only 550 tall — a stack that OVERSHOOTS the part is
measuring from a centre that is not on it.

Rendered and scored against the customer's own plate body, R551 at (575, 766) passes at
0.00 % bbox and 0.79 % volume. The sheet also prints R576, which the vision model picks
on every prompt and seed, and which fails at 7.74 %.
"""
from __future__ import annotations

from dataclasses import dataclass

from factory_kernel.arc_relief import apply_arc_relief, find_arc_relief, radius_callouts


@dataclass(frozen=True)
class _N:
    value: float
    bbox: tuple[float, float, float, float]
    page: int = 1


def _stack(values, *, x=5700.0, y0=2321.0, scale=2.414, h=40.0):
    """Lay a dimension stack out as a drawing does: consecutive labels (v_i+v_i+1)/2
    millimetres apart, at `scale` page units per mm."""
    out, y = [], y0
    for i, v in enumerate(values):
        out.append(_N(v, (x - 40, y - h / 2, x + 40, y + h / 2)))
        if i + 1 < len(values):
            y += scale * (v + values[i + 1]) / 2.0
    return out


def test_the_overshooting_stack_places_the_arc() -> None:
    rel, why = find_arc_relief(
        1150, 550, ocr_text="R 576", linears=_stack([551, 215]), scale=2.414
    )
    assert rel is not None, why
    assert rel.radius == 551.0
    assert rel.centre == (575.0, 766.0)
    assert rel.edge == "top"
    assert rel.depth == 215.0
    assert round(rel.half_chord) == 507, "the arc meets the top edge at x = 68 and 1082"


def test_a_stack_drawn_at_the_wrong_scale_is_not_a_stack() -> None:
    """normaldrawing_1's R551 leader text shares an x with the 100 and 50 that dimension
    its hole rows. That column overshoots the part too, and only the scale separates
    them: it demands 2.906 then 2.32 page units per mm where the sheet is 2.414."""
    col = [
        _N(551, (3378 - 40, 2328 - 20, 3378 + 40, 2328 + 20)),
        _N(100, (3397 - 40, 3274 - 20, 3397 + 40, 3274 + 20)),
        _N(50, (3408 - 40, 3448 - 20, 3408 + 40, 3448 + 20)),
    ]
    rel, why = find_arc_relief(1150, 550, ocr_text="", linears=col, scale=2.414)
    assert rel is None
    assert "scale" in why


def test_a_stack_that_sums_inside_the_part_is_an_ordinary_dimension() -> None:
    rel, why = find_arc_relief(
        1150, 550, ocr_text="", linears=_stack([300, 200]), scale=2.414
    )
    assert rel is None and "inside the part" in why


def test_an_arc_that_would_take_the_whole_edge_is_refused() -> None:
    rel, why = find_arc_relief(
        200, 550, ocr_text="", linears=_stack([551, 215]), scale=2.414
    )
    assert rel is None and "whole edge away" in why


def test_the_radius_is_the_largest_element_of_the_stack() -> None:
    """A radius that reaches off the part is bigger than the offset left over."""
    rel, _ = find_arc_relief(
        1150, 550, ocr_text="", linears=_stack([215, 551]), scale=2.414
    )
    assert rel is None or rel.radius == 551.0


def test_a_full_width_R_callout_is_read() -> None:
    """The OCR returns the full-width Ｒ of `Ｒ 576`; a rule reading only ASCII R found
    neither radius printed on that sheet."""
    assert radius_callouts("Ｒ 576  R551") == [576.0, 551.0]


def test_apply_cuts_a_circle_and_says_what_it_did() -> None:
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 1150, "height": 550}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
    }
    out, notes = apply_arc_relief(
        ir, ocr_text="R 576", linears=_stack([551, 215]), scale=2.414
    )
    circle = next(e for e in out["entities"] if e["kind"] == "circle")
    assert circle["center"] == [575.0, 766.0]
    assert circle["diameter"] == 1102.0
    cut = next(o for o in out["ops"] if o.get("op") == "cut")
    assert cut["profile"] == circle["id"] and cut["height"] == 3.2
    assert [n.code for n in notes] == ["arc_relief_applied"]
    assert "551 + 215" in notes[0].message_en


def test_a_radius_we_cannot_place_is_reported_not_ignored() -> None:
    """On a part like this the arc is most of the material; silence is the worst answer."""
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 1150, "height": 550}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
    }
    out, notes = apply_arc_relief(ir, ocr_text="R 551", linears=[], scale=2.414)
    assert out is ir, "nothing is modelled from a radius we could not place"
    assert [n.code for n in notes] == ["arc_relief_unplaced"]
    assert "R551" in notes[0].message_en


def test_a_sheet_with_no_radius_is_left_alone_silently() -> None:
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 80, "height": 80}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 8, "op": "add"}],
    }
    out, notes = apply_arc_relief(ir, ocr_text="4-M8 P.C.D85", linears=[], scale=None)
    assert out is ir and notes == []


def test_a_stack_with_no_printed_radius_of_that_size_cuts_nothing() -> None:
    """One misread dimension makes an ordinary column 'overshoot' the part; without an R callout of
    about that size there is nothing to say it is an arc."""
    rel, why = find_arc_relief(306, 50, ocr_text="3-M12 SS16", linears=_stack([160, 24]), scale=2.414)
    assert rel is None, why
