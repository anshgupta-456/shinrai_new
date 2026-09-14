"""Soft vs hard clarify policy — decides whether best-estimate CAD may generate.

A genius engineer still produces a best-estimate 3D model when the only open
questions are advisory (hole positions estimated, finish/material notes, corner
radius, hole through-vs-tapped) and attaches those as review notes. They STOP and
ask only for HARD blockers that would make the solid the wrong part (a bend, a
turned shaft read as a plate, ambiguous units/scale, a multi-part page, or a
verify-gate failure).

Fail-closed by design: a clarify code is treated as HARD unless it clearly maps
to an advisory (soft) concern. Unknown/new codes block.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from collections.abc import Iterable

# Substrings that mark an advisory (soft) clarify. Matching is case-insensitive
# and by substring so model-invented variants (e.g. "material_thickness_note")
# still classify correctly.
_SOFT_STEMS: tuple[str, ...] = (
    "hole_position",
    "hole_type",
    "tap",            # tapped vs through
    "counterbore",
    "countersink",
    "zaguri",         # ザグリ (counterbore) romaji
    "chamfer",
    "fillet",
    "corner_radius",
    "radius_diameter",
    "material",
    "thickness",
    "quantity",
    "finish",
    "surface",
    "tolerance",
    "feature_detail",
    "note",           # *_note advisory annotations
    "advisory",       # *_advisory — a check that runs and reports but is not yet a gate
                      # (reprojection_mismatch_advisory while MIN_VIEW_IOU calibrates)
)


# Hard blockers — never emit quote-grade READY / misleading 3D for these.
_HARD_CODES: frozenset[str] = frozenset(
    {
        "complex_drawing",
        "multi_part_drawing",
        # The sheet has several parts and nobody chose; the model is the FIRST of them.
        # Real geometry, honestly read -- and not the part the operator may have meant,
        # so it is quotable only after they confirm which part this is.
        "multi_part_autoselected",
        # Several separate parts were drawn; this model is the largest of them.
        "multi_body_split",
        # The sheet's own dimension chain does not sum to the overall it states.
        "chain_sum_mismatch",
        # A circular bite read off the sheet and cut into the outline, or an R callout
        # we could not place. Either way the profile needs a human before it is quoted.
        "arc_relief_applied",
        "arc_relief_unplaced",
        # The traced boundary crossed itself and the profile was rebuilt from the
        # overall the drawing states. The extent is read; the corner radii and any
        # notch are gone, so a human owns the shape before it is quoted.
        "outline_rebuilt",
        # A boundary that crosses itself encloses whatever the fill rule says; no quote
        # can rest on that. The repair normally replaces it — this is for when it cannot.
        "outline_self_crossing",
        # The gauge was never read off the drawing; it sets material cost and bend allowance.
        "gauge_unread",
        # The document's pages describe different parts; this model is one page of it.
        "page_autoselected",
        # Every disagreeing page was modelled and placed side by side. Real geometry,
        # honestly read — and not a single quoted part until the operator says so.
        "pages_modelled",
        # An op named a shape the reader never drew. `op_profile_rebound` bound it to the
        # only body it could have meant; `op_profile_missing` dropped it, so a cutout or
        # feature the drawing calls for is NOT in this solid. Both are hard: the model is
        # emitted and reviewable, neither is quote-grade.
        "op_profile_rebound",
        "op_profile_missing",
        "bend_geometry",
        "topology_mismatch",
        "degraded_flat_plate",
        "degraded_disk",
        "degraded_shaft",
        "vision_degraded",
        "rect_cutout",
        "feature_count_underfit",
        "ocr_underfit",
        "holes_off_plate",
        "invalid_ir",
        # An arc whose radius cannot span its own chord. The reading is wrong, and
        # `resolve()` refuses the path rather than quietly growing it to fit.
        "path_geometry_invalid",
        "no_entities",
        "synthetic_dimension",
        "hole_pattern_unresolved",
        "hole_grid_count_mismatch",
        "hole_pitch_x_missing",
        "hole_pitch_y_missing",
        "hole_offset_x_missing",
        "hole_offset_y_missing",
        "hole_pattern_outside",
        "source_pages_unread",
        # Nobody was there to read the drawing: the OCR / vision plane did not answer.
        # Not a review -- nothing the operator confirms brings a service back.
        "service_unavailable",
        # feature_cap: the model enumerated more than the sheet supports and the
        # surplus was dropped — what remains is a best-supported subset, not a reading.
        "hole_count_overrun",
        "feature_count_overrun",
    }
)


def is_soft(code: str) -> bool:
    c = (code or "").strip().lower()
    if not c:
        return False
    return any(stem in c for stem in _SOFT_STEMS)


def is_hard(code: str) -> bool:
    c = (code or "").strip().lower()
    if not c:
        return False
    if c in _HARD_CODES:
        return True
    return not is_soft(c)


def is_blocking(codes: Iterable[str]) -> bool:
    """True if ANY clarify code is a hard blocker (or the list is effectively empty
    of soft-only items). Empty input is NOT blocking."""
    codes = [c for c in codes if c]
    if not codes:
        return False
    return any(is_hard(c) for c in codes)


def split_codes(codes: Iterable[str]) -> tuple[list[str], list[str]]:
    """Return (hard, soft) code lists."""
    hard: list[str] = []
    soft: list[str] = []
    for c in codes:
        if not c:
            continue
        (soft if is_soft(c) else hard).append(c)
    return hard, soft


# ── always-emit: a defect is a note on a model, not a refusal to build one ───
#
# FOUNDER DIRECTIVE 2026-09-05. The pipeline must ALWAYS produce 3D CAD; what it
# cannot resolve it POINTS OUT for the human in the loop to settle. This reverses the
# earlier "never show placeholder CAD — surface needs_review instead" rule, and the
# measurement behind the reversal is `STL-GATE-ON-THE-BOX-2026-09-05.md`: five customer
# jobs, five NO-CAD verdicts, and an operator left with no geometry, no starting point
# and no checklist. A wrong solid that says exactly what is wrong with it is worth more
# than a refusal, because the operator is going to review the geometry either way.
#
# The rule is ALWAYS EMIT, NEVER CLAIM. The model is always built; it is never LABELLED
# manufacturable while a blocker stands — readiness stays `review_required`, and the
# codes below ride along as the operator's worklist rather than as a gate.
#
# The one honest exception is geometry that does not exist. No directive can model a
# part from nothing, and an empty solid presented as a draft would be the very
# misleading placeholder the old rule was right about.
#
# NOT the same set as ``api.main._HITL_HARD_CODES``, and the difference is the point.
# That set asks "what can an operator's sign-off NOT wave away" — a fabricated dimension
# belongs there, because no amount of clicking makes an invented number read. This set
# asks the narrower question "is there a solid to build at all", and a fabricated
# dimension answers YES: the geometry exists, it is just partly guessed, which is
# precisely the sort of thing to hand the operator with a flag on it.
NO_GEOMETRY_CODES: frozenset[str] = frozenset(
    {
        "no_entities",     # nothing to build from
        "invalid_ir",      # the IR will not parse
        # NOT path_geometry_invalid. It was here, on the reasoning that resolve() cannot
        # flatten such a path so every emitter would raise anyway. That was true until
        # `arc_to_chord` shipped: the repair replaces the impossible segment with its own
        # chord and the part builds. Refusing geometry up front pre-empts the repair and
        # costs the whole sheet — MEASURED 2026-09-10, easy_drawing_1, an 80 x 80 x 8
        # flange returned NO-CAD over one bad segment. If the path really cannot be built
        # the emitter still raises and `emit_failed` above says so, which is the honest
        # order: try, then refuse on what actually happened.
        "emit_failed",     # the emitter raised
        "emit_empty",      # the emitter produced no body
        "extrude_height",  # a profile with no thickness is not a solid
        "service_unavailable",  # nobody was there to read the drawing; retry, not review
    }
)


def blocks_geometry(codes: Iterable[str]) -> bool:
    """True when there is no solid to build — the only reason left to refuse.

    Distinct from ``is_blocking``, which asks whether a job may be called READY. Under
    the always-emit directive those two questions separated: nearly everything that
    blocks readiness still permits a best-estimate model to be built and reviewed.
    """
    return any((c or "").strip().lower() in NO_GEOMETRY_CODES for c in codes)


def always_emit() -> bool:
    """Whether a best-estimate model is built even when blockers stand. Default ON."""
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_ALWAYS_EMIT", default=True)
