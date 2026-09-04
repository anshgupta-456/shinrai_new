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
