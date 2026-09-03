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


# ── the rule stated on provenance alone, with no id convention to lean on ──────────

def test_the_stamped_source_decides_not_the_size() -> None:
    """Neither id starts with ocr_, so only `source` can separate them. A printed
    callout at 240 must beat an extent guess at 991 even though it is a quarter of it."""
    rect = _resolved_plate(
        _plate(
            991.0,
            911.0,
            [
                {"type": "linear", "id": "d1", "value": 240.0, "target": "plate.w",
                 "source": "ocr_callout"},
                {"type": "linear", "id": "d2", "value": 991.0, "target": "plate.w",
                 "source": "extent_guess"},
            ],
        )
    )
    assert rect.width == 240.0


def test_an_operator_correction_outranks_every_machine_reading() -> None:
    rect = _resolved_plate(
        _plate(
            991.0,
            911.0,
            [
                {"type": "linear", "id": "ocr_w", "value": 991.0, "target": "plate.w",
                 "source": "extent_guess"},
                {"type": "linear", "id": "d2", "value": 660.0, "target": "plate.w",
                 "source": "ocr_callout"},
                {"type": "linear", "id": "user_1", "value": 495.0, "target": "plate.w",
                 "source": "operator"},
            ],
        )
    )
    assert rect.width == 495.0


def test_a_vision_plate_is_not_shrunk_by_a_lone_much_smaller_callout() -> None:
    """The guard that survives: when the entity is NOT the extent guess — a vision
    topology said 360 — a single far-smaller labeled dim is more often a detail callout
    mis-bound to the outline than a correction, and the entity is kept. §6
    re-projection, not this rule, is the check on that."""
    rect = _resolved_plate(
        _plate(
            360.0,
            120.0,
            [
                {"type": "linear", "id": "w", "value": 80.0, "target": "plate.w", "source": "vlm"},
            ],
        )
    )
    assert rect.width == 360.0


# ── unstamped fallback must not invert on circles (found by the design review) ────

def test_an_unstamped_labeled_diameter_beats_an_unstamped_ocr_sibling() -> None:
    """The first draft of the provenance fallback ranked ANY unstamped `ocr_*` id as a
    read callout (5) and an unstamped labeled id at 2 — so on an older job an
    `ocr_d1`=9 beat `d1`=100 and a Ø100 disk resolved to Ø9. Unstamped means the id is
    all we have, and the pre-provenance rule was always "labeled preferred"."""
    # Ø2 is the documented underfit shape ("outer_circle Ø2 while d1=100"): with a
    # tiny entity the size guard steps aside and the rank table alone decides.
    parsed = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": 2.0}],
        "dimensions": [
            {"type": "diameter", "id": "d1", "value": 100.0, "target": "disk"},
            {"type": "diameter", "id": "ocr_d1", "value": 9.0, "target": "disk"},
        ],
    })
    assert parsed.ir is not None, parsed.errors
    assert resolve(parsed.ir).circles[0].diameter == 100.0


def test_the_unstamped_rank_table_prefers_labeled_over_any_ocr_id() -> None:
    from factory_kernel.resolve import _evidence_rank

    assert _evidence_rank(None, "d1") > _evidence_rank(None, "ocr_d1")
    assert _evidence_rank(None, "w") > _evidence_rank(None, "ocr_w")
    assert _evidence_rank(None, "ocr_d1") == _evidence_rank(None, "ocr_w")
    # A STAMPED read callout still outranks an unstamped label — that is the point.
    assert _evidence_rank("ocr_callout", "ocr_d1") > _evidence_rank(None, "d1")
