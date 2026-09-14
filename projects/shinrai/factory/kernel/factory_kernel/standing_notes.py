"""Notes an IR's own record makes un-erasable.

A job's clarify list is REBUILT at every commit point -- the reset in
`_refresh_verify_on_operator_ir` exists so a stale verify report cannot keep a corrected
plate at needs_clarify -- and that reset disposed of everything: the stale entries it was
written for, the informational ones nobody missed, and the two notes a reading attaches
about its own geometry. MEASURED 2026-09-13 on 590-260625-9253-MH: Pipeline A placed one
slot on the plate's centreline with its length unread, said so twice, and the job
shipped `quote_ready` with an empty worklist -- a 12 x 12 "slot" for a 24 x 12 one.

Keeping every non-verify note instead flipped six previously quote-ready drawings to
review over `page_autoselected`, `arc_relief_unplaced` and a VLM's `op_profile_missing`
for a profile that plainly exists. So neither the note nor its code decides. The IR's
RECORD does: a feature whose ``position_source`` says it was laid out is a feature the
operator has to move, and a slot the metadata says has an unread length is one whose
length has to be confirmed. Those facts survive any rebuild because they are read off
the geometry each time, not carried as text.
"""
from __future__ import annotations

from typing import Any

from factory_kernel.ir import LAID_OUT_POSITION_SOURCES
from factory_kernel.verify import (
    bend_dropped_note,
    described_holes_note,
    measured_corner_radius_note,
    outline_reseated_note,
    slot_length_note,
)

#: A slot the SHEET did not locate. `_slots_from_callouts` places a slot two ways --
#: evenly along the axis (`midline_default`) or symmetric about the centre with only
#: the pitch stated (`pitch_centred`, "the SPACING is the drawing's, the centring is
#: ours") -- and attaches the placement note to both. The shared laid-out set was
#: written for holes and does not carry `pitch_centred`; for a slot it must, or the
#: emitter and this rebuild would disagree about the same feature.
PLACED_SLOT_SOURCES: frozenset[str] = LAID_OUT_POSITION_SOURCES | {"pitch_centred"}


def placed_slot_note(count: int) -> dict[str, str]:
    """The one wording for "these slots were placed, not located"."""
    return {
        "code": "slot_position",
        "message_en": (
            f"{count} slot(s) read from the callout and placed on the centreline — the "
            "drawing does not state their positions. Move them to the drawn locations "
            "before quoting."
        ),
        "message_ja": (
            f"注記から長穴{count}個を読み取り、中心線上に配置しました。"
            "図面上の位置に移動してください。"
        ),
    }


def standing_notes(ir: dict[str, Any] | None) -> list[dict[str, str]]:
    """Clarify entries the IR's own record requires, in a fixed order.

    * ``slot_position`` when any slot feature carries a laid-out ``position_source``;
    * ``slot_length_note`` when ``metadata.slot_length_unread`` is a positive count;
    * ``corner_radius_measured_note`` when ``metadata.corner_radii_from_ink`` holds
      radii the reader measured off the outline rather than read from a callout;
    * ``outline_reseated_note`` when ``metadata.outline_reseated_in_extent`` records an
      outline rebuilt to fit the size its own dimensions state;
    * ``bend_dropped_on_join`` when ``metadata.bends_dropped_on_join`` records a folded
      part that had to be shown flat because the emitter forms only one solid;
    * ``holes_placed_from_description`` when ``metadata.holes_placed_from_description``
      counts holes placed from the sheet's words and chains rather than from its ink.

    Empty for an IR whose slots are located and measured -- or that has no slots.
    """
    if not isinstance(ir, dict):
        return []
    placed = 0
    for f in ir.get("features") or []:
        if not isinstance(f, dict) or f.get("kind") != "feature":
            continue
        if str(f.get("feature_type") or "") not in ("slot", "obround"):
            continue
        if str(f.get("position_source") or "read") in PLACED_SLOT_SOURCES:
            placed += 1
    out: list[dict[str, str]] = []
    if placed:
        out.append(placed_slot_note(placed))
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    try:
        unread = int(meta.get("slot_length_unread") or 0)
    except (TypeError, ValueError):
        unread = 0
    if unread > 0:
        out.append(slot_length_note(unread))
    measured = meta.get("corner_radii_from_ink")
    if isinstance(measured, dict) and measured:
        try:
            radii = {str(k): float(v) for k, v in measured.items() if float(v) > 0}
        except (TypeError, ValueError):
            radii = {}
        if radii:
            out.append(measured_corner_radius_note(radii))
    reseated = meta.get("outline_reseated_in_extent")
    if isinstance(reseated, dict) and reseated:
        out.append(outline_reseated_note(reseated))
    dropped = meta.get("bends_dropped_on_join")
    if isinstance(dropped, list) and dropped:
        out.append(bend_dropped_note(dropped))
    # Holes whose POSITIONS are the drawing's own chains but whose existence nothing in
    # the ink corroborates. Re-derived here because a clarify rebuild drops one-off
    # entries, and this one must reach the operator every time.
    try:
        described = int(meta.get("holes_placed_from_description") or 0)
    except (TypeError, ValueError):
        described = 0
    if described > 0:
        out.append(described_holes_note(described))
    return out


def with_standing_notes(ir: dict[str, Any], clarify: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``clarify`` plus whatever the record requires, without duplicating a code."""
    have = {str(c.get("code") or "") for c in clarify if isinstance(c, dict)}
    return list(clarify) + [n for n in standing_notes(ir) if n["code"] not in have]
