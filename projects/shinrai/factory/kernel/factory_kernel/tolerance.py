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
        if prop == "t":
            return resolved.extrude_height
        for r in resolved.rects:
            if r.id == eid:
                if prop == "w":
                    return r.width
                if prop == "h":
                    return r.height
                if prop == "t":
                    return resolved.extrude_height
        # `hN.center.x` / `hN.center.y` — the hole-position callouts the vision lane
        # binds. Found on the first HEAD re-score (2026-09-04): once the resolver put
        # the right plate on complex_drawing_1, the job STILL fell to
        # `dimension_mismatch: 10 dimension(s)` — its ten hole-centre callouts, every
        # one equal to its hole, each returning None here and counted as a hard
        # mismatch. A drawing that dimensions its holes was NO-CAD by construction.
        if prop in ("center.x", "center.y", "cx", "cy", "x", "y"):
            for h in resolved.holes:
                if h.id == eid:
                    return h.cx if prop in ("center.x", "cx", "x") else h.cy
        return None
    t = target.lower()
    if "thickness" in t or t in ("t", "depth", "extrude", "height") or t.endswith(".t"):
        return resolved.extrude_height
    for h in resolved.holes:
        if h.id == target and dim_type in ("diameter", "linear", "radius"):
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
        dim_type = str(getattr(dim, "type", "") or "")
        # Angular / semantic dims are review carriers — not hard geometry gates.
        if dim_type == "dimension":
            rows.append(
                {
                    "id": dim.id,
                    "type": dim_type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": True,
                    "note": "non_geometry",
                }
            )
            continue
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
        # Thickness labels often conflict (0.25 vs 0.5 vs preview height) — allow
        # a looser relative band so they don't drown real Ø / edge mismatches.
        target_l = str(dim.target or "").lower()
        is_thickness = (
            "thickness" in target_l
            or target_l in ("t", "depth", "extrude")
            or target_l.endswith(".t")
        )
        tol = max(TOL_MM, abs(dim.value) * 0.35) if is_thickness else TOL_MM
        ok = (not degraded) and delta <= tol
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
