"""Synthesize SketchIR from constraint graph (Pipeline A — no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from typing import Any

from factory_kernel.constraint_graph import ConstraintGraph
from factory_kernel.hole_normalize import redistribute_linear_holes
from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions
from factory_kernel.verify import build_shaft_ir_from_ocr

_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)


def _units_from_graph(graph: ConstraintGraph) -> str:
    units = [n.unit for n in graph.nodes if n.unit]
    if units and sum(1 for u in units if u == "in") > sum(1 for u in units if u == "mm"):
        return "in"
    return "mm"


def _plate_dims(graph: ConstraintGraph, ocr_text: str) -> tuple[float, float, float] | None:
    """Resolve plate width, height, thickness from OCR + constraint graph."""
    gauge = harvest_sheet_thickness(ocr_text or "")
    m = _RE_WXH.search(ocr_text or "")
    if m:
        w, h = float(m.group(1)), float(m.group(2))
        if w > 0 and h > 0:
            # Prefer title-block gauge; never use 10% of outline as "thickness" when
            # that yields a near-cube (e.g. 490×340 → t=34).
            graph_t = graph.thickness()
            if gauge is not None:
                thickness = gauge
            elif graph_t is not None and 0.2 <= float(graph_t) <= 50.0:
                thickness = float(graph_t)
            else:
                thickness = min(max(min(w, h) * 0.02, 1.0), 12.0)
            return w, h, thickness

    thickness = gauge if gauge is not None else graph.thickness()
    linears = graph.linear_values()
    if thickness is not None:
        linears = [v for v in linears if abs(v - float(thickness)) > 0.01]
        if float(thickness) > 50.0:
            thickness = gauge
    if len(linears) < 2:
        return None
    w, h = linears[0], linears[1]
    if thickness is None or float(thickness) > 50.0:
        thickness = gauge if gauge is not None else min(max(min(w, h) * 0.02, 1.0), 12.0)
    return w, h, float(thickness)


def _plate_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any] | None:
    dims = _plate_dims(graph, ocr_text)
    if dims is None:
        return None
    w, h, thickness = dims

    diameters = [d for d in graph.diameters() if 0.8 <= d <= 50.0]
    hole_d = min(diameters) if diameters else None
    expected = graph.expected_hole_count
    if expected >= 1:
        hole_count = expected
    elif hole_d:
        hole_count = 1
    else:
        hole_count = 0

    features: list[dict[str, Any]] = []
    if hole_d and hole_count >= 1:
        holes = [
            {"kind": "hole", "id": f"h{i + 1}", "center": [0.0, 0.0], "diameter": hole_d}
            for i in range(hole_count)
        ]
        rect = {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}
        features = redistribute_linear_holes(holes, rect)

    ir: dict[str, Any] = {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h},
        ],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w"},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h"},
        ],
        "features": features,
        "ops": [{"kind": "extrude", "profile": "plate", "height": thickness}],
        "clarify": [],
        "metadata": {"pipeline_a": True, "source": "constraint_graph"},
    }
    if hole_d:
        ir["dimensions"].append(
            {"type": "diameter", "id": "d_hole", "value": hole_d, "target": features[0]["id"] if features else "h1"}
        )
    return ir


def _l_profile_ir_from_graph(graph: ConstraintGraph, bend: dict[str, Any] | None) -> dict[str, Any] | None:
    if not bend:
        linears = graph.linear_values()
        if len(linears) < 2:
            return None
        leg_a, leg_b = linears[0], linears[1]
        thickness = graph.thickness() or (linears[2] if len(linears) >= 3 else 2.0)
        radius = max(thickness, 1.0)
        angle = 90.0
    else:
        leg_a = float(bend.get("leg_a") or 0)
        leg_b = float(bend.get("leg_b") or 0)
        thickness = float(bend.get("thickness") or 2.0)
        radius = float(bend.get("radius") or max(thickness, 1.0))
        angle = float(bend.get("angle_deg") or 90.0)

    if leg_a <= 0 or leg_b <= 0 or thickness <= 0:
        return None

    # L cross-section in XY: wall thickness is encoded in the polygon.
    # Extrude depth is the bracket LENGTH (third axis) — NOT sheet thickness.
    # Extruding by t made paper-thin "wireframe" solids (e.g. 247×77×1.6).
    width = 0.0
    if bend:
        for key in ("width", "extrude", "length", "depth"):
            try:
                cand = float(bend.get(key) or 0)
            except (TypeError, ValueError):
                cand = 0.0
            if cand > 0:
                width = cand
                break
    if width <= 0:
        # Visible default: ~35% of the shorter leg, at least 20×t / 25mm.
        width = max(min(leg_a, leg_b) * 0.35, thickness * 20.0, 25.0)

    points = [
        [0.0, 0.0],
        [leg_a, 0.0],
        [leg_a, thickness],
        [thickness, thickness],
        [thickness, leg_b],
        [0.0, leg_b],
    ]
    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [{"kind": "polygon", "id": "l_profile", "points": points}],
        "dimensions": [
            {"type": "linear", "id": "leg_a", "value": leg_a, "target": "l_profile"},
            {"type": "linear", "id": "leg_b", "value": leg_b, "target": "l_profile"},
            {"type": "linear", "id": "thickness", "value": thickness, "target": "l_profile.t"},
            {"type": "linear", "id": "width", "value": width, "target": "l_profile.extrude"},
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "l_profile", "height": width},
            {
                "kind": "sheet_bend",
                "profile": "l_profile",
                "angle_deg": angle,
                "radius": radius,
                "axis": "edge_0",
                "thickness": thickness,
            },
        ],
        "clarify": [],
        "metadata": {
            "pipeline_a": True,
            "source": "l_profile_bend",
            "formed_solid": True,
            "sheet_thickness": thickness,
            "extrude_is_bracket_width": True,
        },
    }


def ir_from_constraints(
    graph: ConstraintGraph,
    ocr_text: str,
) -> tuple[dict[str, Any] | None, float]:
    """Build SketchIR dict from constraint graph; return (ir, confidence)."""
    family = graph.part_family
    bend_meta = graph.metadata.get("bend")

    if family == "multi_part_sheet":
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "multi_part_drawing",
                    "message_en": "Multiple parts on one sheet — select which part to generate.",
                    "message_ja": "1枚に複数部品があります — 生成する部品を選択してください。",
                }
            ],
            "metadata": {"pipeline_a": True, "confidence": graph.confidence},
        }, graph.confidence

    if family == "shaft":
        ir = build_shaft_ir_from_ocr(ocr_text, units=_units_from_graph(graph))
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.5

    if family in ("sheet_metal_bend", "l_profile"):
        ir = _l_profile_ir_from_graph(graph, bend_meta if isinstance(bend_meta, dict) else None)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.6

    if family in ("plate", "unknown"):
        ir = _plate_ir_from_graph(graph, ocr_text)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence

    return None, graph.confidence
