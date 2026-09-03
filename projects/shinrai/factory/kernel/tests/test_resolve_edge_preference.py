"""Which dimension wins when two of them target the same edge.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE MEASUREMENT THESE PIN (STL-RESCORE-2026-09-04). Two real customer drawings, both
scored against the STL the customer actually machined, produce the SAME shape of input —
a labeled dimension and an ``ocr_*`` sibling pointing at one edge, disagreeing — and the
current rule gets one right and one wrong:

* ``complex_drawing_1``: labeled 495 vs ``ocr_w`` 991, entity already 991. Truth is 495.
  The resolver returned 991. The pipeline then raised ``dimension_mismatch`` because ten
  dimensions disagreed with the geometry it had just chosen over them — it held the right
  answer and reported it as the defect.
* ``normaldrawing_1``: labeled 1150 vs ``ocr_w`` 57, entity 57. Truth is 1150. The
  resolver returned 1150, which is correct.

Both are the SAME rule ("prefer the larger credible edge"), and that is exactly why this
regression pair has to exist before the rule is touched: any fix that only chases the
first case will silently break the second, and the second is the one that currently
works. A test that only encodes the bug is a trap for the next person.

WHAT IS AND IS NOT ASSERTED. Only the edge the resolver is responsible for. On
``normaldrawing_1`` the labeled height 765 is itself a misreading (the STL is 600), so
this file asserts the WIDTH and deliberately does not bless 765 — encoding a wrong number
as expected because it happens to be what we produce is how a golden becomes a lie.
Extraction accuracy is a separate problem from which candidate the resolver picks, and
these tests are about the second one.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve


def _plate(width: float, height: float, dims: list[dict]) -> dict:
    """A one-rect sheet whose plate carries the given competing dimensions."""
    return {
        "units": "mm",
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}
        ],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    }


def _resolved_plate(data: dict):
    parsed = parse_sketch_ir(data)
    assert parsed.ir is not None, parsed.errors
    model = resolve(parsed.ir)
    assert model.rects, "expected the plate to survive resolution"
    return model.rects[0]


# ── the two real cases, verbatim ────────────────────────────────────────────────

def test_labeled_edge_beats_a_larger_ocr_sibling() -> None:
    """complex_drawing_1: labeled 495/660 must win over ocr_ 991/911.

    The entity arrives at 991 x 911 because Pipeline A's constraint graph built it from
    the OCR text, in which `991` and `0911` appear verbatim on a rotated JA scan. The
    labeled reading is the correct one and it is SMALLER, which is the whole difficulty:
    a rule that prefers size cannot express this.
    """
    rect = _resolved_plate(
        _plate(
            991.0,
            911.0,
            [
                {"type": "linear", "id": "w", "value": 495.0, "target": "plate.w"},
                {"type": "linear", "id": "h", "value": 660.0, "target": "plate.h"},
                {"type": "linear", "id": "t", "value": 6.0, "target": "plate.t"},
                {"type": "linear", "id": "ocr_w", "value": 991.0, "target": "plate.w"},
                {"type": "linear", "id": "ocr_h", "value": 911.0, "target": "plate.h"},
            ],
        )
    )
    assert rect.width == 495.0, "the labeled width must beat the larger ocr_ sibling"
    assert rect.height == 660.0, "the labeled height must beat the larger ocr_ sibling"


def test_labeled_edge_still_beats_a_smaller_ocr_sibling() -> None:
    """normaldrawing_1: labeled 1150 must keep winning over ocr_ 57.

    This one already passes. It is here so that a fix aimed at the case above cannot
    quietly invert into "prefer the smaller", which would be the same bug wearing the
    opposite sign. Height is not asserted: the labeled 765 is itself a misread (the STL
    is 600), and that is an extraction defect, not a resolver one.
    """
    rect = _resolved_plate(
        _plate(
            57.0,
            50.0,
            [
                {"type": "linear", "id": "w", "value": 1150.0, "target": "plate.w"},
                {"type": "linear", "id": "h", "value": 765.0, "target": "plate.h"},
                {"type": "linear", "id": "ocr_w", "value": 57.0, "target": "plate.w"},
                {"type": "linear", "id": "ocr_h", "value": 50.0, "target": "plate.h"},
            ],
        )
    )
    assert rect.width == 1150.0, "the labeled width must beat the smaller ocr_ sibling"


# ── the properties the pair implies, so the rule is pinned and not just the two rows ──

def test_an_ocr_edge_is_used_when_it_is_the_only_candidate() -> None:
    """Preferring labeled evidence is not the same as discarding OCR evidence.

    With no labeled sibling the ocr_ dimension is the best evidence available and must
    still be applied — otherwise "prefer labeled" degrades into "ignore OCR", and every
    drawing whose only reading came from OCR would silently keep its placeholder size.
    """
    rect = _resolved_plate(
        _plate(
            10.0,
            10.0,
            [
                {"type": "linear", "id": "ocr_w", "value": 240.0, "target": "plate.w"},
                {"type": "linear", "id": "ocr_h", "value": 65.0, "target": "plate.h"},
            ],
        )
    )
    assert rect.width == 240.0
    assert rect.height == 65.0


def test_a_labeled_edge_that_agrees_with_the_entity_is_kept() -> None:
    """The pre-existing guard: a labeled dim close to the entity must not be displaced
    by a noisy ocr_ sibling. This is the behaviour the original rule was written for and
    it has to survive the change."""
    rect = _resolved_plate(
        _plate(
            360.0,
            120.0,
            [
                {"type": "linear", "id": "w", "value": 360.0, "target": "plate.w"},
                {"type": "linear", "id": "ocr_w", "value": 80.0, "target": "plate.w"},
            ],
        )
    )
    assert rect.width == 360.0


def test_two_labeled_candidates_do_not_silently_pick_the_smaller() -> None:
    """When both candidates carry equal evidence weight there is no provenance signal to
    separate them, and the larger credible edge remains the least-bad tie-break: an
    outline dimension is more often the full span than a detail callout. Pinned so the
    fix does not change behaviour it was not aimed at."""
    rect = _resolved_plate(
        _plate(
            1.0,
            1.0,
            [
                {"type": "linear", "id": "w", "value": 360.0, "target": "plate.w"},
                {"type": "linear", "id": "w2", "value": 80.0, "target": "plate.w"},
            ],
        )
    )
    assert rect.width == 360.0
