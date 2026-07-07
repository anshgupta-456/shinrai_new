"""Dimension tolerance report — requested labels vs resolved geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from typing import Any

from factory_kernel.ir import CircleEntity, HoleFeature, RectEntity, SketchIR
from factory_kernel.resolve import ResolvedModel, resolve

TOL_MM = 0.05  # absolute tolerance for mm-scale sketches


def _resolved_value(resolved: ResolvedModel, target: str, dim_type: str) -> float | None:
    if "." in target:
        eid, prop = target.split(".", 1)
        for r in resolved.rects:
            if r.id == eid:
                if prop == "w":
                    return r.width
                if prop == "h":
                    return r.height
        return None
    for h in resolved.holes:
        if h.id == target and dim_type == "diameter":
            return h.diameter
    for c in resolved.circles:
        if c.id == target:
            return c.diameter
    for r in resolved.rects:
        if r.id == target:
            return r.width
    if target == resolved.extrude_profile and dim_type == "linear":
        return resolved.extrude_height
    return None


def build_tolerance_report(ir: SketchIR) -> list[dict[str, Any]]:
    """Return per-dimension requested vs resolved rows for operator TRUST."""
    resolved = resolve(ir)
    rows: list[dict[str, Any]] = []
    degraded = False
    if ir.metadata and isinstance(ir.metadata, dict):
        degraded = bool(ir.metadata.get("vision_degraded"))

    for dim in ir.dimensions:
        actual = _resolved_value(resolved, dim.target, dim.type)
        if actual is None:
            rows.append(
                {
                    "id": dim.id,
                    "type": dim.type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": False,
                    "note": "vision_degraded" if degraded else "unresolved",
                }
            )
            continue
        delta = abs(actual - dim.value)
        ok = (not degraded) and delta <= TOL_MM
        rows.append(
            {
                "id": dim.id,
                "type": dim.type,
                "target": dim.target,
                "requested": dim.value,
                "resolved": actual,
                "delta": delta,
                "ok": ok,
                "note": "vision_degraded" if degraded else ("match" if ok else "mismatch"),
            }
        )

    if resolved.extrude_height is not None:
        rows.append(
            {
                "id": "extrude_height",
                "type": "linear",
                "target": resolved.extrude_profile or "extrude",
                "requested": resolved.extrude_height,
                "resolved": resolved.extrude_height,
                "delta": 0.0,
                "ok": not degraded,
                "note": "vision_degraded" if degraded else "extrude",
            }
        )

    return rows
