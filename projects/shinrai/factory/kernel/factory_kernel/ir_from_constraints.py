"""Synthesize SketchIR from constraint graph (Pipeline A — no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from typing import Any

from factory_kernel.constraint_graph import ConstraintGraph
from factory_kernel.hole_pattern import parse_hole_pattern, solve_hole_centers
from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions
from factory_kernel.verify import build_shaft_ir_from_ocr

_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_TOP_SIZE = re.compile(
    r"(?:上部|上口|top|inlet)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_BOTTOM_SIZE = re.compile(
    r"(?:下部|下口|bottom|outlet)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_FORM_HEIGHT = re.compile(
    r"(?:全高|高さ|height|H)\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_TRAY_BASE = re.compile(
    r"(?:底|底面|bottom|base)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_WALL_HEIGHT = re.compile(
    r"(?:立上り|壁高|wall\s*height|flange\s*height)\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _units_from_graph(graph: ConstraintGraph) -> str:
    units = [n.unit for n in graph.nodes if n.unit]
    if units and sum(1 for u in units if u == "in") > sum(1 for u in units if u == "mm"):
        return "in"
    return "mm"


def _plate_dims(
    graph: ConstraintGraph, ocr_text: str
) -> tuple[float, float, float, bool, str] | None:
    """Resolve plate width, height, thickness from OCR + constraint graph.

    The fifth element is HOW the span was obtained, because the two paths below are not
    the same kind of evidence and the resolver has to be able to tell them apart:

    * an explicit ``W×H`` callout in the OCR text is a printed statement of the outline
      (``ocr_callout``);
    * the fallback takes the two LARGEST linears on the sheet and assumes they are the
      outline (``extent_guess``). That assumption is exactly what put 991 x 911 on a
      495 x 660 part — the two largest numbers were somewhere else on the drawing.
    """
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
            return w, h, thickness, gauge is None and graph_t is None, "ocr_callout"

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
    return w, h, float(thickness), gauge is None and graph.thickness() is None, "extent_guess"


def _plate_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any] | None:
    dims = _plate_dims(graph, ocr_text)
    if dims is None:
        return None
    w, h, thickness, synthetic_thickness, span_source = dims

    features: list[dict[str, Any]] = []
    clarify: list[dict[str, str]] = []
    pattern = parse_hole_pattern(ocr_text)
    centers, unresolved = solve_hole_centers(pattern, width=w, height=h)
    if centers and pattern.diameter:
        features = [
            {
                "kind": "hole",
                "id": f"h{i + 1}",
                "center": [cx, cy],
                "diameter": pattern.diameter,
            }
            for i, (cx, cy) in enumerate(centers)
        ]
    elif graph.expected_hole_count:
        clarify.append(
            {
                "code": "hole_pattern_unresolved",
                "message_en": "Hole count is known but pitch/offset evidence is incomplete.",
                "message_ja": "穴数は判明していますが、ピッチ/オフセット根拠が不足しています。",
            }
        )
    if synthetic_thickness:
        clarify.append(
            {
                "code": "synthetic_dimension",
                "message_en": "Sheet thickness was not found; preview thickness is estimated and is not quote-ready.",
                "message_ja": "板厚が見つからないためプレビュー値を推定しました。見積には使用できません。",
            }
        )

    ir: dict[str, Any] = {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h},
        ],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w", "source": span_source},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h", "source": span_source},
        ],
        "features": features,
        "ops": [{"kind": "extrude", "profile": "plate", "height": thickness}],
        "clarify": clarify,
        "metadata": {
            "pipeline_a": True,
            "source": "constraint_graph",
            "hole_pattern_evidence": pattern.evidence,
            "hole_pattern_unresolved": unresolved,
            "fabricated_dimensions": ["thickness"] if synthetic_thickness else [],
        },
    }
    if pattern.diameter and features:
        ir["dimensions"].append(
            {
                "type": "diameter",
                "id": "d_hole",
                "value": pattern.diameter,
                "target": features[0]["id"],
            }
        )
    return ir


def _disk_profile_from_ocr(ocr_text: str) -> tuple[float, list[float], float | None] | None:
    """Largest φ = OD; remaining large φ = concentric rings; small φ = hole size."""
    dims = parse_ocr_dimensions(ocr_text or "")
    diameters = sorted({float(d.value) for d in dims if d.kind == "diameter" and d.value > 0}, reverse=True)
    if not diameters:
        return None
    hole_band = [d for d in diameters if 0.8 <= d <= 50.0]
    profile = [d for d in diameters if d > 50.0]
    # If every φ is ≤50 (small flange), keep the largest as OD and the rest as rings/holes.
    if not profile:
        outer = diameters[0]
        rings = diameters[1:]
        hole_d = min(hole_band) if hole_band and hole_band[0] < outer * 0.4 else None
        if hole_d is not None:
            rings = [r for r in rings if abs(r - hole_d) > 0.05]
        return outer, rings, hole_d
    outer = profile[0]
    rings = profile[1:]
    hole_d = min(hole_band) if hole_band else None
    return outer, rings, hole_d


def _disk_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any] | None:
    """Circular flange / disk: concentric circles + optional PCD bolt holes + bore."""
    profile = _disk_profile_from_ocr(ocr_text)
    if profile is None:
        return None
    outer, rings, hole_d_from_ocr = profile
    gauge = harvest_sheet_thickness(ocr_text or "")
    graph_t = graph.thickness()
    if gauge is not None:
        thickness = float(gauge)
        synthetic_thickness = False
    elif graph_t is not None and 0.2 <= float(graph_t) <= 50.0:
        thickness = float(graph_t)
        synthetic_thickness = False
    else:
        thickness = min(max(outer * 0.02, 0.5), 12.0)
        synthetic_thickness = True

    cx = cy = outer / 2.0
    entities: list[dict[str, Any]] = [
        {"kind": "circle", "id": "disk", "center": [cx, cy], "diameter": outer},
    ]
    dimensions: list[dict[str, Any]] = [
        {"type": "diameter", "id": "d_outer", "value": outer, "target": "outer"},
        {"type": "diameter", "id": "d_disk", "value": outer, "target": "disk"},
    ]
    features: list[dict[str, Any]] = []
    clarify: list[dict[str, str]] = []

    # Split remaining large φ into PCD (mid) vs bore (smallest ring).
    bore_d: float | None = None
    inferred_pcd: float | None = None
    ring_dias: list[float] = []
    if rings:
        if len(rings) >= 2:
            bore_d = min(rings)
            mids = [r for r in rings if r > bore_d + 0.05]
            if mids:
                inferred_pcd = max(mids)
                ring_dias = sorted(set(mids + [bore_d]), reverse=True)
            else:
                ring_dias = list(rings)
        else:
            bore_d = rings[0]
            ring_dias = list(rings)

    ring_targets = ("inner", "core", "ring3", "ring4")
    for i, dia in enumerate(ring_dias[:4]):
        eid = "inner" if i == 0 else ("core" if i == 1 else f"ring{i + 1}")
        entities.append({"kind": "circle", "id": eid, "center": [cx, cy], "diameter": dia})
        dimensions.append(
            {
                "type": "diameter",
                "id": f"d_{eid}",
                "value": dia,
                "target": ring_targets[i] if i < len(ring_targets) else eid,
            }
        )

    if bore_d is not None and bore_d < outer * 0.95:
        features.append(
            {
                "kind": "hole",
                "id": "bore",
                "center": [cx, cy],
                "diameter": bore_d,
            }
        )
        dimensions.append(
            {"type": "diameter", "id": "d_bore", "value": bore_d, "target": "bore"}
        )

    pattern = parse_hole_pattern(ocr_text)
    if pattern.diameter is None and hole_d_from_ocr is not None:
        pattern.diameter = hole_d_from_ocr
    # NxM-φD on flanges is a bolt COUNT (N*M), not a rectangular pitch grid.
    if (
        pattern.count >= 2
        and pattern.pcd is None
        and pattern.rows > 1
        and pattern.cols > 1
        and pattern.pitch_x is None
        and pattern.pitch_y is None
    ):
        pattern.rows = 1
        pattern.cols = pattern.count
    if pattern.pcd is None and inferred_pcd is not None and inferred_pcd < outer:
        pattern.pcd = inferred_pcd
        pattern.evidence = list(pattern.evidence) + [f"inferred_pcd:{inferred_pcd}"]
    elif pattern.pcd is None and pattern.count >= 2:
        pattern.pcd = round(outer * 0.8, 3)
        pattern.evidence = list(pattern.evidence) + ["inferred_pcd:0.8od"]
        clarify.append(
            {
                "code": "pcd_inferred",
                "message_en": "Bolt-circle diameter was inferred from the outer diameter — confirm P.C.D.",
                "message_ja": "ボルト円直径を外径から推定しました。P.C.Dを確認してください。",
            }
        )

    centers, unresolved = solve_hole_centers(pattern, width=outer, height=outer)
    bolt_d = pattern.diameter
    if centers and bolt_d:
        for i, (hx, hy) in enumerate(centers):
            features.append(
                {
                    "kind": "hole",
                    "id": f"h{i + 1}",
                    "center": [hx, hy],
                    "diameter": bolt_d,
                }
            )
        dimensions.append(
            {"type": "diameter", "id": "d_hole", "value": bolt_d, "target": features[-1]["id"]}
        )
    elif pattern.count >= 2 or graph.expected_hole_count:
        clarify.append(
            {
                "code": "hole_pattern_unresolved",
                "message_en": "Bolt holes are indicated but P.C.D / size evidence is incomplete.",
                "message_ja": "ボルト穴の指示がありますが、P.C.Dまたは穴径の根拠が不足しています。",
            }
        )
        if unresolved:
            clarify[-1]["message_en"] += f" ({', '.join(unresolved)})"

    if synthetic_thickness:
        clarify.append(
            {
                "code": "synthetic_dimension",
                "message_en": "Sheet thickness was not found; preview thickness is estimated and is not quote-ready.",
                "message_ja": "板厚が見つからないためプレビュー値を推定しました。見積には使用できません。",
            }
        )

    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": entities,
        "dimensions": dimensions,
        "features": features,
        "ops": [{"kind": "extrude", "profile": "disk", "height": thickness}],
        "clarify": clarify,
        "metadata": {
            "pipeline_a": True,
            "source": "constraint_graph",
            "part_family": "disk",
            "hole_pattern_evidence": pattern.evidence,
            "hole_pattern_unresolved": unresolved,
            "fabricated_dimensions": ["thickness"] if synthetic_thickness else [],
        },
    }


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
    width_estimated = width <= 0
    if width_estimated:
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
                "length": width,
                "leg_a": leg_a,
                "leg_b": leg_b,
            },
        ],
        "clarify": (
            [
                {
                    "code": "synthetic_dimension",
                    "message_en": "Bracket width/depth is missing; preview depth is estimated.",
                    "message_ja": "ブラケット幅/奥行きが不足しているため、プレビュー値を推定しました。",
                }
            ]
            if width_estimated
            else []
        ),
        "metadata": {
            "pipeline_a": True,
            "source": "l_profile_bend",
            "formed_solid": True,
            "sheet_thickness": thickness,
            "extrude_is_bracket_width": True,
            "fabricated_dimensions": ["width"] if width_estimated else [],
        },
    }


def _hopper_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any]:
    top, bottom, height = (
        _RE_TOP_SIZE.search(ocr_text or ""),
        _RE_BOTTOM_SIZE.search(ocr_text or ""),
        _RE_FORM_HEIGHT.search(ocr_text or ""),
    )
    thickness = harvest_sheet_thickness(ocr_text or "") or graph.thickness()
    if not (top and bottom and height and thickness):
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "hopper_constraints_missing",
                    "message_en": "Hopper requires labeled top size, bottom size, height, and sheet thickness.",
                    "message_ja": "ホッパーには上口寸法、下口寸法、高さ、板厚のラベル付き寸法が必要です。",
                }
            ],
            "metadata": {"pipeline_a": True, "part_family": "hopper"},
        }
    tw, td = float(top.group(1)), float(top.group(2))
    bw, bd = float(bottom.group(1)), float(bottom.group(2))
    h, t = float(height.group(1)), float(thickness)
    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "hopper_bottom", "corner": [-bw / 2, -bd / 2], "width": bw, "height": bd},
            {"kind": "rect", "id": "hopper_top", "corner": [-tw / 2, -td / 2], "width": tw, "height": td},
        ],
        "dimensions": [
            {"type": "linear", "id": "bottom_w", "value": bw, "target": "hopper_bottom.w"},
            {"type": "linear", "id": "bottom_d", "value": bd, "target": "hopper_bottom.h"},
            {"type": "linear", "id": "top_w", "value": tw, "target": "hopper_top.w"},
            {"type": "linear", "id": "top_d", "value": td, "target": "hopper_top.h"},
            {"type": "linear", "id": "height", "value": h, "target": "hopper.height"},
            {"type": "linear", "id": "thickness", "value": t, "target": "hopper.t"},
        ],
        "features": [],
        "ops": [{"kind": "loft", "profile": "hopper_bottom", "top_profile": "hopper_top", "height": h, "thickness": t}],
        "clarify": [],
        "metadata": {"pipeline_a": True, "source": "hopper_constraints", "formed_solid": True},
    }


def _tray_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any]:
    base, wall = _RE_TRAY_BASE.search(ocr_text or ""), _RE_WALL_HEIGHT.search(ocr_text or "")
    thickness = harvest_sheet_thickness(ocr_text or "") or graph.thickness()
    if not (base and wall and thickness):
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "tray_constraints_missing",
                    "message_en": "Tray requires labeled base size, wall height, and sheet thickness.",
                    "message_ja": "トレイには底面寸法、立上り高さ、板厚のラベル付き寸法が必要です。",
                }
            ],
            "metadata": {"pipeline_a": True, "part_family": "tray"},
        }
    w, d = float(base.group(1)), float(base.group(2))
    wall_h, t = float(wall.group(1)), float(thickness)
    return {
        "units": _units_from_graph(graph),
        "view": "top",
        "entities": [{"kind": "rect", "id": "tray_base", "corner": [0, 0], "width": w, "height": d}],
        "dimensions": [
            {"type": "linear", "id": "base_w", "value": w, "target": "tray_base.w"},
            {"type": "linear", "id": "base_d", "value": d, "target": "tray_base.h"},
            {"type": "linear", "id": "wall_h", "value": wall_h, "target": "tray.wall"},
            {"type": "linear", "id": "thickness", "value": t, "target": "tray.t"},
        ],
        "features": [],
        "ops": [{"kind": "sheet_tray", "profile": "tray_base", "wall_height": wall_h, "thickness": t, "radius": max(t, 1.0)}],
        "clarify": [],
        "metadata": {"pipeline_a": True, "source": "tray_constraints", "formed_solid": True},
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

    if family == "hopper":
        ir = _hopper_ir_from_graph(graph, ocr_text)
        ir.setdefault("metadata", {})["confidence"] = graph.confidence
        return ir, graph.confidence

    if family == "tray":
        ir = _tray_ir_from_graph(graph, ocr_text)
        ir.setdefault("metadata", {})["confidence"] = graph.confidence
        return ir, graph.confidence

    if family in ("disk", "flange"):
        ir = _disk_ir_from_graph(graph, ocr_text)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.5

    if family in ("plate", "unknown"):
        # Diameter-only drawings misclassified as plate still get a disk attempt.
        if family == "unknown" or not _plate_dims(graph, ocr_text):
            disk = _disk_ir_from_graph(graph, ocr_text)
            if disk and len(disk.get("entities") or []) >= 1:
                disk.setdefault("metadata", {})
                disk["metadata"]["pipeline_a"] = True
                disk["metadata"]["confidence"] = graph.confidence
                return disk, graph.confidence
        ir = _plate_ir_from_graph(graph, ocr_text)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence

    return None, graph.confidence
