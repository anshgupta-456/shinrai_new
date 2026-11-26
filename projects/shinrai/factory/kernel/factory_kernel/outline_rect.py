"""A rectangle is a rectangle, however the model wrote it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. MEASURED 2026-11-26 on 182-260302-1823-NAM page 1 (an 80 x 80 flange plate): the same model, the same
weights, read the same page on two GPUs. On one it wrote the plate as a ``rect``; on the other as a closed
``path`` of four straight lines -- the identical 80 x 80 square. Every plate step after the model asks for
ONE ``rect`` (the stated-hole search, the corner radii, the bend look), so on the second machine all of them
stepped aside: four Ø5 holes were never looked for and the R5 corners never fitted. The geometry was right;
only its spelling differed.

WHAT. A closed path of straight lines, or a polygon, whose corners are exactly the four corners of its own
bounding box (axis-aligned, nothing cut away) becomes a ``rect`` with the same id -- the ops and dimensions
that name it keep working. Anything else (an arc, a notch, a fifth corner, a tilt) is left as it was. Nothing
is invented: the rectangle is the outline's own corners.
"""
from __future__ import annotations

from typing import Any

#: How far a corner may sit from its bounding box's corner, and an edge from axis-aligned, in mm.
TOL_MM = 1e-3


def _corners(entity: dict[str, Any]) -> list[tuple[float, float]] | None:
    """The outline's corners in order, or ``None`` when it is not a closed run of straight lines."""
    try:
        if entity.get("kind") == "path":
            if not entity.get("closed"):
                return None
            pts = [(float(entity["start"][0]), float(entity["start"][1]))]
            for seg in entity.get("segments") or []:
                if not isinstance(seg, dict) or seg.get("kind") != "line":
                    return None
                pts.append((float(seg["to"][0]), float(seg["to"][1])))
        elif entity.get("kind") == "polygon":
            pts = [(float(p[0]), float(p[1])) for p in entity.get("points") or []]
        else:
            return None
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) <= TOL_MM and abs(pts[0][1] - pts[-1][1]) <= TOL_MM:
        pts = pts[:-1]
    return pts


def rect_from_outline(entity: dict[str, Any]) -> dict[str, Any] | None:
    """``entity`` as a ``rect`` when it is exactly an axis-aligned rectangle, else ``None``."""
    pts = _corners(entity)
    if pts is None or len(pts) != 4:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 <= TOL_MM or y1 - y0 <= TOL_MM:
        return None
    box = {(x0, y0), (x1, y0), (x1, y1), (x0, y1)}
    snapped = set()
    for x, y in pts:
        hit = next(((bx, by) for bx, by in box if abs(x - bx) <= TOL_MM and abs(y - by) <= TOL_MM), None)
        if hit is None:
            return None
        snapped.add(hit)
    if snapped != box:
        return None
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if abs(ax - bx) > TOL_MM and abs(ay - by) > TOL_MM:
            return None                                   # a diagonal: the corners are crossed, not walked
    out = {k: v for k, v in entity.items() if k not in ("kind", "start", "segments", "closed", "points")}
    out.update({"kind": "rect", "corner": [round(x0, 6), round(y0, 6)],
                "width": round(x1 - x0, 6), "height": round(y1 - y0, 6)})
    return out


def canonical_rects(ir: dict[str, Any]) -> dict[str, Any]:
    """``ir`` with every rectangle-shaped path or polygon written as a ``rect`` (the same object when none is).

    The ids converted are recorded in ``metadata.outline_as_rect``.
    """
    ents = ir.get("entities") if isinstance(ir, dict) else None
    if not isinstance(ents, list):
        return ir
    changed, out = [], []
    for e in ents:
        r = rect_from_outline(e) if isinstance(e, dict) else None
        if r is None:
            out.append(e)
        else:
            out.append(r)
            changed.append(str(e.get("id") or ""))
    if not changed:
        return ir
    new = dict(ir)
    new["entities"] = out
    meta = dict(ir.get("metadata") or {}) if isinstance(ir.get("metadata"), (dict, type(None))) else {}
    meta["outline_as_rect"] = sorted(set(meta.get("outline_as_rect") or []) | set(changed))
    new["metadata"] = meta
    return new
