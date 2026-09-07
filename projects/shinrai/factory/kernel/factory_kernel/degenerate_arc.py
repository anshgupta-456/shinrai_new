"""An arc stretched to reach its own endpoints was constructed, not read.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. normaldrawing_1 is a saddle — 1150 x 550 x 3.2 with an arc cut out of its top edge —
and the vision model returns its outline as a closed path:

    line to (1150, 0) · line to (1150, 765) · ARC to (0, 765) r=576 · line to (0, 0)

That arc spans the plate's full 1150 width corner to corner, which forces its radius: no
circle smaller than 575 can span a 1150 chord. The model prints 576. It did not read 576
off the sheet as the arc's radius; it needed a number at least 575 and took the nearest
printed one, then stretched the outline to 765 tall so the construction would close.

The real arc is R551 centred 766 above the bottom edge, its ends at x = 68 and 1082 where
it crosses the top edge — read from the printed `551 | 215` stack and verified against the
customer's own solid at 0.00 % bbox and 0.79 % volume (`arc_relief`).

WHAT THIS DETECTS. A path arc whose radius sits within a whisker of half its chord: the
degenerate case, where the arc is as flat as geometry permits and the radius is therefore
a consequence of the endpoints rather than a fact about the part. A real arc read off a
drawing is not normally within 0.2 % of its own lower bound.

WHY IT MATTERS BEYOND ONE SHEET. Such a path also defeats every lane that works on a
rectangle — `arc_relief` places the printed arc, `dimension_binding` binds the extent,
`stock_gauge` fixes the thickness — because none of them apply to a `path`. Measured
2026-09-07 through the product API: with this path accepted, normaldrawing_1 shipped an
outline extruded 50 mm and no arc cut, having previously passed at 0.00 %.
"""
from __future__ import annotations

import math
from typing import Any

#: A radius this close to half its chord is the flattest arc that can span it, so the
#: radius follows from the endpoints. 576 against a 1150 chord is 0.17 % over the bound.
DEGENERATE_FRAC = 0.02


def _pt(v: Any) -> tuple[float, float] | None:
    try:
        return float(v[0]), float(v[1])
    except (TypeError, ValueError, IndexError):
        return None


def degenerate_arc_path(ir: dict[str, Any]) -> str | None:
    """Why this IR's outline arc is a construction artefact, or ``None``.

    Never raises: an IR this cannot read has no degenerate arc as far as callers know.
    """
    try:
        for ent in (ir.get("entities") or []):
            if not isinstance(ent, dict) or str(ent.get("kind")) != "path":
                continue
            segments = ent.get("segments") or []
            if not isinstance(segments, list):
                continue
            cursor = _pt(ent.get("start") or [0.0, 0.0]) or (0.0, 0.0)
            for seg in segments:
                if not isinstance(seg, dict):
                    continue
                end = _pt(seg.get("to"))
                if end is None:
                    continue
                if str(seg.get("kind")) == "arc":
                    try:
                        radius = float(seg.get("radius") or 0)
                    except (TypeError, ValueError):
                        radius = 0.0
                    chord = math.dist(cursor, end)
                    if radius > 0 and chord > 0:
                        floor = chord / 2.0
                        if radius <= floor * (1.0 + DEGENERATE_FRAC):
                            return (
                                f"path {ent.get('id', '?')}: arc r={radius:g} spans a chord "
                                f"of {chord:g}, whose flattest possible arc is r={floor:g} "
                                f"— the radius follows from the endpoints, not the drawing"
                            )
                cursor = end
        return None
    except Exception:  # noqa: BLE001 — a check we cannot run is not a finding
        return None
