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
)


def is_soft(code: str) -> bool:
    c = (code or "").strip().lower()
    if not c:
        return False
    return any(stem in c for stem in _SOFT_STEMS)


def is_blocking(codes: Iterable[str]) -> bool:
    """True if ANY clarify code is a hard blocker (or the list is effectively empty
    of soft-only items). Empty input is NOT blocking."""
    codes = [c for c in codes if c]
    if not codes:
        return False
    return any(not is_soft(c) for c in codes)


def split_codes(codes: Iterable[str]) -> tuple[list[str], list[str]]:
    """Return (hard, soft) code lists."""
    hard: list[str] = []
    soft: list[str] = []
    for c in codes:
        if not c:
            continue
        (soft if is_soft(c) else hard).append(c)
    return hard, soft
