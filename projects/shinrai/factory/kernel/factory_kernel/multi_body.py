"""Two parts drawn side by side are two parts, not one solid with two lumps.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-07, normaldrawing_2 sheet 1: the vision model read BOTH parts on that
notebook page correctly -- ① at 110 x 110 and the ② triangle's envelope -- and emitted an
``add`` extrude for each. Everything downstream treats an IR as ONE part, so the emitter
unioned them and the job shipped a 120 x 110 x 1.6 solid that is neither part, with a
volume that is neither part's. The bbox gate then scored that against a real part and
called the READING wrong, which it was not.

THE TEST IS GEOMETRIC, not textual. Two ``add`` profiles that OVERLAP are one part built
from two solids -- a boss on a plate, a doubler, a flange ring -- and must stay together.
Two that do not touch were never one body, whatever the sheet says about them. So this
splits only on disjointness, and keeps the LARGEST, which is a sheet's primary subject
for the same reason the part catalog picks it.

It never invents and never silently drops: the parts it sets aside are listed by name and
size in the clarify, and the job carries ``multi_body_split`` so the operator can ask for
a different one.
"""
from __future__ import annotations

from typing import Any

from .ir import ClarifyItem

#: Boxes closer than this fraction of the smaller box's short side count as touching.
TOUCH_FRAC = 0.02


def _box(entity: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """Axis-aligned extent of a closed profile, or ``None`` when it has no size."""
    try:
        kind = str(entity.get("kind") or "").lower()
        if kind == "rect":
            x, y = (float(v) for v in (entity.get("corner") or [0.0, 0.0])[:2])
            w, h = float(entity.get("width") or 0), float(entity.get("height") or 0)
            return (x, y, x + w, y + h) if w > 0 and h > 0 else None
        if kind == "circle":
            cx, cy = (float(v) for v in (entity.get("center") or [0.0, 0.0])[:2])
            d = float(entity.get("diameter") or 0)
            return (cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2) if d > 0 else None
        pts = entity.get("points") or entity.get("path")
        if isinstance(pts, list) and len(pts) >= 3:
            xs = [float(p[0]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2]
            ys = [float(p[1]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2]
            if xs and ys:
                return (min(xs), min(ys), max(xs), max(ys))
    except (TypeError, ValueError, IndexError):
        return None
    return None


def _area(b: tuple[float, float, float, float]) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _contains(outer: tuple[float, float, float, float],
              inner: tuple[float, float, float, float]) -> bool:
    return (outer[0] <= inner[0] + 1e-6 and outer[1] <= inner[1] + 1e-6
            and outer[2] + 1e-6 >= inner[2] and outer[3] + 1e-6 >= inner[3])


def _same_origin(a: tuple[float, float, float, float],
                 b: tuple[float, float, float, float]) -> bool:
    tol = TOUCH_FRAC * min(
        min(a[2] - a[0], a[3] - a[1]), min(b[2] - b[0], b[3] - b[1])
    )
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _touches(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    """Are these two added bodies part of ONE solid?

    Overlapping normally means yes -- a boss on a plate, a doubler, a flange ring. The
    exception is two bodies sitting on the SAME ORIGIN with neither inside the other,
    which no part is shaped like. That is what a reader produces when it recognises two
    parts on a sheet and has no layout to place them by: measured 2026-09-07 on
    normaldrawing_2 sheet 1, "110 x 110 at (0,0)" and "120 x 90 at (0,0)", unioned into a
    120 x 110 solid that is neither. A genuine multi-solid part still passes, because a
    boss IS contained by the face it stands on, and an L-profile is one polygon here
    rather than two overlapping rectangles.
    """
    if _same_origin(a, b) and not (_contains(a, b) or _contains(b, a)):
        return False
    pad = TOUCH_FRAC * min(
        min(a[2] - a[0], a[3] - a[1]), min(b[2] - b[0], b[3] - b[1])
    )
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def split_disjoint_bodies(ir: dict[str, Any]) -> tuple[dict[str, Any], list[ClarifyItem]]:
    """Keep the largest of several NON-TOUCHING added bodies; the rest become a finding.

    Returns the SAME ``ir`` object when there is nothing to split. Never raises.
    """
    try:
        meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
        if meta.get("keep_all_bodies"):
            return ir, []
        entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
        ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
        added = [
            str(o.get("profile") or "")
            for o in ops
            if str(o.get("op") or "add").lower() == "add" and o.get("profile")
        ]
        # Preserve order, drop repeats: one profile extruded twice is still one body.
        seen: set[str] = set()
        added = [p for p in added if not (p in seen or seen.add(p))]
        if len(added) < 2:
            return ir, []
        by_id = {str(e.get("id") or ""): e for e in entities}
        boxes = {pid: _box(by_id[pid]) for pid in added if pid in by_id}
        boxes = {pid: b for pid, b in boxes.items() if b is not None}
        if len(boxes) < 2:
            return ir, []
        # Group by touching, transitively: a chain of overlapping solids is one part.
        groups: list[list[str]] = []
        for pid, box in boxes.items():
            hit = [g for g in groups if any(_touches(box, boxes[q]) for q in g)]
            if not hit:
                groups.append([pid])
                continue
            merged = [pid]
            for g in hit:
                merged.extend(g)
                groups.remove(g)
            groups.append(merged)
        if len(groups) < 2:
            return ir, []

        groups.sort(key=lambda g: sum(_area(boxes[p]) for p in g), reverse=True)
        keep, dropped = set(groups[0]), [p for g in groups[1:] for p in g]
        out = dict(ir)
        out["ops"] = [
            o for o in ops
            if str(o.get("profile") or "") in keep
            or str(o.get("op") or "add").lower() != "add"
        ]
        kept_profiles = {str(o.get("profile") or "") for o in out["ops"]}
        out["entities"] = [
            e for e in entities
            if str(e.get("id") or "") not in dropped or str(e.get("id") or "") in kept_profiles
        ]
        # A SET-ASIDE PART TAKES ITS NUMBERS WITH IT. Leaving `plate2.w` behind after
        # `plate2` has gone turns a deliberate, recorded decision into a hard
        # `dimension_target_missing` -- "read off the drawing and not in the solid" -- which
        # says the reader lost something when the splitter chose to. MEASURED 2026-09-24 on
        # 452-260702-100-KS-452 page 2: a 650 x 20 body was set aside and its two
        # dimensions scored the joined document down. They are kept on the record.
        gone = set(dropped) - kept_profiles
        dims = [d for d in (ir.get("dimensions") or []) if isinstance(d, dict)]
        set_aside_dims = [
            d for d in dims if str(d.get("target") or "").split(".", 1)[0] in gone
        ]
        if set_aside_dims:
            out["dimensions"] = [d for d in dims if d not in set_aside_dims]
        sizes = ", ".join(
            f"{p} ({boxes[p][2] - boxes[p][0]:.0f}x{boxes[p][3] - boxes[p][1]:.0f})"
            for p in dropped[:6]
        )
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
        meta["multi_body_split"] = {"kept": sorted(keep), "set_aside": dropped}
        if set_aside_dims:
            meta["multi_body_split"]["set_aside_dimensions"] = [
                {"id": str(d.get("id") or ""), "target": str(d.get("target") or ""),
                 "value": d.get("value")} for d in set_aside_dims
            ]
        out["metadata"] = meta
        return out, [
            ClarifyItem(
                code="multi_body_split",
                message_en=(
                    f"{len(groups)} separate parts are drawn on this sheet. This model is the "
                    f"largest; set aside: {sizes}. Select another part to model it instead."
                ),
                message_ja=(
                    f"この図面には{len(groups)}個の独立した部品が描かれています。このモデルは"
                    f"最大のものです。対象外: {sizes}。別の部品が必要な場合は選択してください。"
                ),
            )
        ]
    except Exception:  # noqa: BLE001 — a split we cannot make is not a reason to lose the IR
        return ir, []
