"""Normalize hole centers into plate-local coordinates for SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from typing import Any


def _primary_rect(entities: list[dict[str, Any]]) -> dict[str, Any] | None:
    for e in entities:
        if isinstance(e, dict) and e.get("kind") == "rect":
            return e
    return None


def _primary_disk(entities: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Largest circle entity — flange / disk outline when no rect plate exists."""
    disks = [
        e
        for e in entities
        if isinstance(e, dict) and e.get("kind") == "circle" and float(e.get("diameter") or 0) > 0
    ]
    if not disks:
        return None
    return max(disks, key=lambda e: float(e.get("diameter") or 0))


def hole_inside_plate(hole: dict[str, Any], rect: dict[str, Any], *, margin: float = 0.0) -> bool:
    center = hole.get("center") or [0.0, 0.0]
    if len(center) < 2:
        return False
    hx, hy = float(center[0]), float(center[1])
    dia = float(hole.get("diameter") or 0)
    r = max(dia / 2.0, margin)
    corner = rect.get("corner") or [0.0, 0.0]
    x0, y0 = float(corner[0]), float(corner[1])
    w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    if w <= 0 or h <= 0:
        return False
    return x0 + r <= hx <= x0 + w - r and y0 + r <= hy <= y0 + h - r


def hole_inside_disk(hole: dict[str, Any], disk: dict[str, Any], *, margin: float = 0.0) -> bool:
    """True when the hole circle fits inside the primary disk outline."""
    center = hole.get("center") or [0.0, 0.0]
    if len(center) < 2:
        return False
    hx, hy = float(center[0]), float(center[1])
    hole_r = max(float(hole.get("diameter") or 0) / 2.0, margin)
    disk_c = disk.get("center") or [0.0, 0.0]
    if len(disk_c) < 2:
        return False
    cx, cy = float(disk_c[0]), float(disk_c[1])
    disk_r = float(disk.get("diameter") or 0) / 2.0
    if disk_r <= 0:
        return False
    # Allow a tiny epsilon so concentric center holes on the labeled Ø still pass.
    limit = disk_r - hole_r
    if limit < -1e-6:
        return False
    dist_sq = (hx - cx) ** 2 + (hy - cy) ** 2
    return dist_sq <= (max(limit, 0.0) + 1e-6) ** 2


def redistribute_linear_holes(
    holes: list[dict[str, Any]],
    rect: dict[str, Any],
) -> list[dict[str, Any]]:
    """Evenly space holes on the plate midline (deterministic recovery from bad VLM coords)."""
    if not holes:
        return holes
    corner = rect.get("corner") or [0.0, 0.0]
    x0, y0 = float(corner[0]), float(corner[1])
    w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    if w <= 0 or h <= 0:
        return holes
    cy = y0 + h / 2.0
    n = len(holes)
    dia = float(holes[0].get("diameter") or 7.0)
    margin = max(dia, min(w, h) * 0.08)
    if n == 1:
        xs = [x0 + w / 2.0]
    else:
        span = max(w - 2 * margin, dia)
        xs = [x0 + margin + i * span / (n - 1) for i in range(n)]
    out: list[dict[str, Any]] = []
    for i, hdef in enumerate(holes):
        item = dict(hdef)
        item["center"] = [round(xs[i], 3), round(cy, 3)]
        # Not a reading. `HoleFeature.position_source` carries that fact through the IR,
        # the STEP and the FE, so nothing downstream mistakes a placeholder for evidence.
        item["position_source"] = "midline_default"
        out.append(item)
    return out


def normalize_holes_in_plate(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Snap off-plate hole centers onto the plate midline when VLM used drawing-space coords."""
    entities = list(ir.get("entities") or [])
    features = list(ir.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    rect = _primary_rect(entities)
    if not rect or not holes:
        return ir, []

    notes: list[dict[str, Any]] = []
    outside = [h for h in holes if not hole_inside_plate(h, rect)]
    if not outside:
        return ir, notes

    fixed = redistribute_linear_holes(holes, rect)
    ir = dict(ir)
    non_holes = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
    ir["features"] = non_holes + fixed
    notes.append(
        {
            "code": "hole_position_adjusted",
            "message_en": (
                f"{len(outside)} hole center(s) were outside the plate outline — "
                "re-spaced on the plate midline from the drawing hole count. Confirm in the viewer."
            ),
            "message_ja": (
                f"{len(outside)}個の穴中心が平板外でした — "
                "図面の穴数から中線上に再配置しました。ビューアで確認してください。"
            ),
        }
    )
    ir.setdefault("metadata", {})
    if isinstance(ir["metadata"], dict):
        ir["metadata"]["hole_normalize"] = {"adjusted": len(outside), "pattern": "linear_midline"}
    return ir, notes


def holes_off_plate_count(ir: dict[str, Any]) -> int:
    """Count holes still outside the primary plate/disk outline after normalization.

    Circle-only flanges used to return len(holes) whenever no rect existed, which
    false-blocked every disk drawing even when holes sat on the disk center.
    """
    entities = ir.get("entities") or []
    holes = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"]
    if not holes:
        return 0
    rect = _primary_rect(entities)
    if rect:
        return sum(1 for h in holes if not hole_inside_plate(h, rect))
    disk = _primary_disk(entities)
    if disk:
        return sum(1 for h in holes if not hole_inside_disk(h, disk))
    return len(holes)
