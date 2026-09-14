"""A traced profile that cuts away the part's own features is not the part.

MEASURED 2026-09-13 on 590-260625-9253-MH. The contour lane traces INK, and this sheet
runs two `12.0` extension lines from the plate's top edge down to the slot -- so the ink
is one blob. The tracer walked the boundary, dived along an extension line, around the
slot and back up, and returned ten points with a notch reaching from the top edge to
y = 24. The operator was shown a torn plate.

Neither of the obvious tests refuses it: the polygon does not self-intersect, and it
fills 0.76 of its bounding box, which is what a real L-bracket fills. What refuses it is
the reading's own features -- the slot this same IR places at (20, 30) lies OUTSIDE that
boundary, and both cannot be right. The stated rectangle is kept instead.
"""
from __future__ import annotations

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.ir_from_constraints import ir_from_constraints

#: A 60 x 90 plate with one slot, and a trace that dives from the top edge around it.
#: Page-normalised, y DOWN -- the frame `profile_to_mm` expects.
TORN = [(0.0, 0.05), (0.30, 0.0), (0.30, 0.30), (0.20, 0.45), (0.35, 0.60),
        (0.70, 0.55), (0.62, 0.0), (1.0, 0.04), (1.0, 1.0), (0.0, 1.0)]
#: The same plate traced cleanly as an L -- a real shape, and it must survive. Its
#: material is the top band, which is where the slot below sits; the centre of an L's
#: BOUNDING BOX is legitimately outside the L, so a feature has to be put in material.
L_SHAPE = [(0.0, 0.0), (1.0, 0.0), (1.0, 0.45), (0.45, 0.45), (0.45, 1.0), (0.0, 1.0)]

SLOTTED = (
    "Overall Width: 60\nOverall Height: 90\n"
    "Slot Width: 8.0\nSlot Height: 8.0\n"
    "Slot Vertical Position: 70.0 (from bottom edge)\nt=3.2\n"
)
PLAIN = "Overall Width: 60\nOverall Height: 90\nt=3.2\n"


def _ir(text: str, profile):
    graph = build_constraint_graph(text, part_family="plate")
    ir, _conf = ir_from_constraints(graph, text, profile_points=profile,
                                    drawn_aspect=60.0 / 90.0)
    assert ir is not None
    return ir


def _plate(ir):
    return next(e for e in ir["entities"] if e.get("id") == "plate")


def test_a_trace_that_excludes_the_slot_is_refused() -> None:
    ir = _ir(SLOTTED, TORN)
    plate = _plate(ir)
    assert plate["kind"] == "rect", plate
    assert (plate["width"], plate["height"]) == (60.0, 90.0)
    assert (ir.get("metadata") or {}).get("profile_excluded_features"), "it says which"


def test_a_trace_that_contains_them_is_kept() -> None:
    ir = _ir(SLOTTED, L_SHAPE)
    plate = _plate(ir)
    assert plate["kind"] == "polygon", plate
    assert len(plate["points"]) == 6
    assert "profile_excluded_features" not in (ir.get("metadata") or {})


def test_with_no_features_there_is_nothing_to_exclude() -> None:
    """The guard asks the reading's own features. A plate with none keeps its trace."""
    ir = _ir(PLAIN, TORN)
    assert _plate(ir)["kind"] == "polygon"


def test_no_profile_at_all_is_still_the_rectangle() -> None:
    ir = _ir(SLOTTED, None)
    plate = _plate(ir)
    assert plate["kind"] == "rect"
    assert "profile_excluded_features" not in (ir.get("metadata") or {})
