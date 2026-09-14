"""Soft vs hard clarify policy — controls best-estimate generate vs stop."""
from __future__ import annotations

from factory_kernel.clarify_policy import is_blocking, is_hard, is_soft, split_codes


def test_soft_codes_are_advisory():
    for code in [
        "hole_position",
        "hole_type",
        "corner_radius",
        "chamfer_note",
        "material_thickness",
        "thickness_ambiguity",
        "radius_diameter",
        "quantity",
        "tap_feature",
        "finish_note",
        "tolerance_note",
        "feature_detail",
    ]:
        assert is_soft(code), code


def test_hard_codes_block():
    for code in [
        "complex_drawing",
        "complex_geometry",
        "bend_geometry",
        "feature_type",
        "geometry_ambiguity",
        "no_outline",
        "units",
        "degraded_disk",
        "feature_count_underfit",
        "topology_mismatch",
        "qa_hole_count",
        "hole_count",
    ]:
        assert not is_soft(code), code


def test_is_blocking_semantics():
    assert is_blocking([]) is False
    assert is_blocking(["hole_position", "corner_radius"]) is False
    assert is_blocking(["hole_position", "complex_drawing"]) is True
    assert is_blocking(["complex_drawing"]) is True


def test_split_codes():
    hard, soft = split_codes(["hole_position", "complex_drawing", "material", ""])
    assert hard == ["complex_drawing"]
    assert soft == ["hole_position", "material"]


def test_unknown_code_is_blocking_fail_closed():
    assert is_soft("some_new_unrecognised_code") is False
    assert is_blocking(["some_new_unrecognised_code"]) is True


# ── always emit, never claim ─────────────────────────────────────────────────
#
# Founder directive 2026-09-05, measured against STL-GATE-ON-THE-BOX-2026-09-05.md:
# five customer jobs, five NO-CAD verdicts, five operators handed a clarify list and no
# geometry to check it against. The pipeline must always produce a model and POINT OUT
# what it could not resolve.

from factory_kernel.clarify_policy import (  # noqa: E402
    NO_GEOMETRY_CODES,
    always_emit,
    blocks_geometry,
)


def test_a_hard_blocker_still_permits_a_model_to_be_built():
    """The whole directive in one assertion: these codes stop a job being called READY,
    and none of them stops a solid existing for the operator to correct."""
    for code in ("bend_geometry", "topology_mismatch", "vision_degraded",
                 "multi_part_drawing", "feature_count_underfit", "hole_pattern_unresolved",
                 "pages_modelled", "page_autoselected"):
        assert is_hard(code), code
        assert not blocks_geometry([code]), code


def test_a_fabricated_dimension_is_flagged_not_refused():
    """`synthetic_dimension` was the measured blocker on 4 of the 5 customer pairs. An
    invented number is geometry that EXISTS with a flag on it — the exact case the
    directive is about — so it stays hard (no sign-off makes it a read) and stops
    nothing being built."""
    assert is_hard("synthetic_dimension")
    assert not blocks_geometry(["synthetic_dimension"])


def test_only_the_absence_of_geometry_refuses():
    """The one honest exception: no directive can model a part from nothing, and an
    empty solid shown as a draft is the misleading placeholder the old rule was right
    about."""
    for code in ("no_entities", "invalid_ir", "emit_failed", "emit_empty", "extrude_height"):
        assert blocks_geometry([code]), code
    assert blocks_geometry(["bend_geometry", "no_entities"]), "one is enough"
    assert not blocks_geometry([]), "nothing open is not a refusal"


def test_the_two_sets_answer_different_questions():
    """`is_blocking` asks whether a job may be called READY; `blocks_geometry` asks
    whether a solid can exist. Conflating them is what produced 0/5 NO-CAD."""
    codes = ["bend_geometry"]
    assert is_blocking(codes) and not blocks_geometry(codes)


def test_always_emit_is_on_by_default():
    assert always_emit() is True


def test_the_switch_is_registered_so_a_run_can_turn_it_off():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_ALWAYS_EMIT" in ALLOWED_SWITCHES


def test_no_geometry_codes_are_a_subset_of_the_hard_ones():
    """A code that stops the solid must also stop the job being called ready — the
    reverse is what changed, not this."""
    for code in NO_GEOMETRY_CODES:
        assert is_hard(code), code
