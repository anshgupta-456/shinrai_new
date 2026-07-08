"""CAD-J repair loop — mutate SketchIR from verify failures, then re-verify.

This is the deterministic "repair loop or human review" bridge: when verify
finds a fixable mismatch (dimension drift, missing plate dims, hole count),
apply a repair operator and re-run verify.  Unfixable failures still emit
needs_clarify.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.ir import SketchIR, parse_sketch_ir


_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _clone_ir(ir: SketchIR) -> dict[str, Any]:
    return copy.deepcopy(ir.model_dump())


def _apply_dimension_match(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    tol: float = 0.6,
) -> dict[str, Any] | None:
    """If OCR has two distinct linear dims and IR rect differs, force rect to OCR."""
    # Accept family hint from metadata if available, otherwise default plate.
    family_hint = "plate"
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    if isinstance(meta.get("part_family"), str):
        family_hint = meta["part_family"]
    elif isinstance(meta.get("fugu"), dict) and isinstance(meta["fugu"].get("part_family"), str):
        family_hint = meta["fugu"]["part_family"]
    graph = build_constraint_graph(ocr_text, part_family=family_hint)
    candidates = graph.distinct_linear_candidates()
    if len(candidates) < 2:
        return None

    ent = None
    idx = -1
    for i, e in enumerate(ir_dict.get("entities") or []):
        if isinstance(e, dict) and e.get("kind") == "rect":
            ent = e
            idx = i
            break
    if not ent or idx < 0:
        return None

    w = _safe_float(ent.get("width"))
    h = _safe_float(ent.get("height"))
    target_w, target_h = candidates[0], candidates[1]
    if w is None or h is None:
        return None

    if abs(w - target_w) > tol or abs(h - target_h) > tol:
        ent = dict(ent)
        ent["width"] = target_w
        ent["height"] = target_h
        ir_dict["entities"][idx] = ent
        return ir_dict
    return None


def _repair_hole_count(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """If OCR calls out N holes and IR has fewer, try to redistribute existing holes."""
    graph = build_constraint_graph(ocr_text, part_family=ir_dict.get("part_family", "plate"))
    expected = graph.expected_hole_count
    if expected < 2:
        return None

    features = list(ir_dict.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    if len(holes) >= expected or not holes:
        return None

    # Find plate dims for redistribution
    plate = None
    for e in ir_dict.get("entities") or []:
        if isinstance(e, dict) and e.get("kind") == "rect":
            plate = e
            break
    if not plate:
        return None

    w = _safe_float(plate.get("width")) or 0
    h = _safe_float(plate.get("height")) or 0
    if w <= 0 or h <= 0:
        return None

    dia = _safe_float(holes[0].get("diameter")) or 10
    # Create a single row of N holes centered along plate midline, evenly spaced
    margin = max(dia, min(w, h) * 0.15)
    usable = w - 2 * margin
    if usable <= 0:
        return None

    count = expected
    new_holes: list[dict[str, Any]] = []
    if count == 1:
        xs = [w / 2]
    else:
        step = usable / (count - 1)
        xs = [margin + step * i for i in range(count)]
    y = h / 2
    for i, x in enumerate(xs):
        new_holes.append(
            {
                "kind": "hole",
                "id": f"h_repair_{i}",
                "diameter": dia,
                "center": [round(x, 3), round(y, 3)],
            }
        )

    # Remove old holes, keep non-hole features
    kept = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
    kept.extend(new_holes)
    ir_dict["features"] = kept
    return ir_dict


_REPAIR_OPERATORS: list[tuple[str, Any]] = [
    ("dimension_match", _apply_dimension_match),
    ("hole_count", _repair_hole_count),
]


def repair_ir_from_verify(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    max_rounds: int = 3,
    tol_mm: float = 0.6,
) -> dict[str, Any]:
    """Run fixable repair operators until verify passes or no progress."""
    current = copy.deepcopy(ir_dict)
    parsed = parse_sketch_ir(current)
    if not parsed.ir:
        return current

    for _ in range(max_rounds):
        # Defer verify import to runtime to avoid circular import at module load.
        from factory_kernel.verify import verify_sketch_ir
        report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text)
        if report.ok:
            break
        codes = {i.code for i in report.issues}

        repaired = False
        for name, operator in _REPAIR_OPERATORS:
            if name == "dimension_match" and ("dimension_mismatch" not in codes):
                continue
            if name == "hole_count" and ("feature_count_underfit" not in codes):
                continue
            out = operator(current, ocr_text, tol=tol_mm) if name == "dimension_match" else operator(current, ocr_text)
            if out is not None:
                current = out
                # Normalize holes so centers stay inside plate; disable if it would reset dim repair.
                normalized, _ = normalize_holes_in_plate(current)
                if normalized.get("entities") and current.get("entities") and len(normalized["entities"]) == len(current["entities"]):
                    current = normalized
                parsed = parse_sketch_ir(current)
                if parsed.ir:
                    current = parsed.ir.model_dump()
                repaired = True
                break
        if not repaired:
            break

    if isinstance(current["metadata"], dict):
        current["metadata"]["cad_j_repair"] = {"rounds": max_rounds, "status": "completed"}
    return current


def repair_operators_available() -> list[dict[str, str]]:
    return [
        {"name": name, "description": fn.__doc__ or ""}
        for name, fn in _REPAIR_OPERATORS
    ]
