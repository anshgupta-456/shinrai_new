"""CAD-J planner — latent construction-plan reflection for Factory.

Maps scanned drawings to an explicit internal workspace:
  units/scale/projection → outline → dimensions → feature sequence →
  uncertainty state → script target (CadQuery/OpenSCAD/STEP).

This is the runtime analogue of J-space for open-weight VLMs: we materialize
the silent CAD planning state as JSON (for operator trust, eval, and future
counterfactual-reflection SFT). Steering/J-lens training is eval-gated offline.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from typing import Any, Literal

NextAction = Literal[
    "emit_cad_ir_then_validate",
    "need_review",
    "ask_operator",
    "repair_from_verify",
]

INTERRUPTION_QUESTION = (
    "What are you currently using as the CAD construction plan?"
)
INTERRUPTION_QUESTION_JA = "現在の CAD 構築プランは何ですか？"


def cad_j_enabled() -> bool:
    return os.environ.get("FACTORY_CAD_J", "1") == "1"


def _part_type_label(family: str) -> str:
    mapping = {
        "plate": "sheet_metal_plate",
        "shaft": "turned_shaft",
        "disk": "circular_plate",
        "l_profile": "sheet_metal_l_profile",
        "sheet_metal_bend": "sheet_metal_bend",
        "multi_part_sheet": "multi_part_sheet",
        "unknown": "unknown",
    }
    return mapping.get((family or "unknown").strip().lower(), family or "unknown")


def _unknowns_from_graph(graph: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for code in getattr(graph, "unresolved", None) or []:
        out.append(
            {
                "field": str(code),
                "policy": "ask_or_flag_do_not_guess",
            }
        )
    return out


def _unknowns_from_annotations(annotations: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for ann in annotations:
        if not isinstance(ann, dict):
            continue
        kind = str(ann.get("kind") or "note")
        if kind in ("note", "correction"):
            out.append(
                {
                    "field": f"handwritten_{kind}",
                    "policy": "ask_or_flag_do_not_guess",
                    "text": str(ann.get("text") or "")[:120],
                }
            )
    return out


def _features_from_graph(graph: Any, ocr_text: str = "") -> list[dict[str, Any]]:
    """Feature sequence from constraint graph (pre-IR planning view)."""
    import re

    features: list[dict[str, Any]] = []
    family = _part_type_label(getattr(graph, "part_family", "unknown"))
    linears = list(getattr(graph, "linear_values", lambda: [])())
    thickness = getattr(graph, "thickness", lambda: None)()
    diameters = list(getattr(graph, "diameters", lambda: [])())
    hole_n = int(getattr(graph, "expected_hole_count", 0) or 0)
    bend = (getattr(graph, "metadata", None) or {}).get("bend") if graph else None

    w, h = None, None
    if len(linears) >= 2:
        w, h = linears[0], linears[1]
    else:
        m = re.search(
            r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
            ocr_text or "",
        )
        if m:
            w, h = float(m.group(1)), float(m.group(2))

    if family in ("sheet_metal_plate", "unknown") and w is not None and h is not None:
        features.append(
            {
                "type": "base_plate",
                "width": w,
                "height": h,
            }
        )
    elif family == "turned_shaft" and diameters:
        features.append({"type": "revolve_shaft", "diameter": diameters[0]})
        if linears:
            features.append({"type": "shaft_length", "length": linears[0]})

    if hole_n >= 1 and diameters:
        features.append(
            {
                "type": "hole",
                "count": hole_n,
                "diameter": diameters[0],
                "position_rule": "edge_offset_or_midline",
            }
        )

    if bend and isinstance(bend, dict):
        features.append(
            {
                "type": "bend",
                "angle": bend.get("angle_deg", 90),
                "radius": bend.get("radius"),
                "leg_a": bend.get("leg_a"),
                "leg_b": bend.get("leg_b"),
            }
        )

    return features


def _features_from_ir(ir_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Feature sequence from resolved SketchIR."""
    features: list[dict[str, Any]] = []
    for ent in ir_dict.get("entities") or []:
        if not isinstance(ent, dict):
            continue
        kind = ent.get("kind")
        if kind == "rect":
            features.append(
                {
                    "type": "base_plate",
                    "width": ent.get("width"),
                    "height": ent.get("height"),
                }
            )
        elif kind == "polygon":
            features.append({"type": "profile_polygon", "points": len(ent.get("points") or [])})
    for feat in ir_dict.get("features") or []:
        if isinstance(feat, dict) and feat.get("kind") == "hole":
            features.append(
                {
                    "type": "hole",
                    "diameter": feat.get("diameter"),
                    "center": feat.get("center"),
                }
            )
    for op in ir_dict.get("ops") or []:
        if not isinstance(op, dict):
            continue
        if op.get("kind") == "extrude":
            features.append({"type": "extrude", "height": op.get("height")})
        elif op.get("kind") == "revolve":
            features.append({"type": "revolve", "angle": op.get("angle", 360)})
        elif op.get("kind") == "sheet_bend":
            # One entry per BEND of the section (an L has one, a channel or a Z two, a hat
            # four); an older record without the chain is its single bend.
            turns = op.get("turns_deg") or [op.get("angle_deg")]
            radii = op.get("radii") or [op.get("radius")] * len(turns)
            for turn, radius in zip(turns, radii):
                features.append(
                    {
                        "type": "bend",
                        "angle": abs(turn) if isinstance(turn, (int, float)) else turn,
                        "radius": radius,
                    }
                )
    return features


def _pick_next_action(
    *,
    confidence: float,
    unknowns: list[dict[str, Any]],
    verify_ok: bool | None = None,
) -> NextAction:
    if unknowns:
        hw = any("handwritten" in str(u.get("field", "")) for u in unknowns)
        if hw:
            return "ask_operator"
        return "need_review"
    if verify_ok is False:
        return "repair_from_verify"
    if confidence >= 0.55:
        return "emit_cad_ir_then_validate"
    return "need_review"


def build_cad_j_reflection(
    *,
    ocr_text: str = "",
    part_family: str = "unknown",
    units: str = "mm",
    primary_view: str = "unknown",
    graph: Any = None,
    annotations: list[dict[str, Any]] | None = None,
    task_plan_meta: dict[str, Any] | None = None,
    confidence: float = 0.0,
    verify_ok: bool | None = None,
    ir_dict: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build counterfactual-reflection-shaped CAD-J state (runtime, not training)."""
    thickness = None
    if graph is not None:
        thickness = getattr(graph, "thickness", lambda: None)()
    if thickness is None and ir_dict:
        for op in ir_dict.get("ops") or []:
            if isinstance(op, dict) and op.get("kind") == "extrude":
                thickness = op.get("height")
                break

    unknowns = _unknowns_from_graph(graph) if graph else []
    unknowns.extend(_unknowns_from_annotations(annotations or []))
    if ir_dict:
        for c in ir_dict.get("clarify") or []:
            if isinstance(c, dict) and c.get("code"):
                unknowns.append(
                    {
                        "field": str(c["code"]),
                        "policy": "ask_or_flag_do_not_guess",
                        "message_en": str(c.get("message_en") or "")[:120],
                    }
                )

    if graph is not None:
        features = _features_from_graph(graph, ocr_text)
        conf = float(getattr(graph, "confidence", 0) or confidence)
        family = getattr(graph, "part_family", part_family)
    elif ir_dict:
        features = _features_from_ir(ir_dict)
        conf = confidence
        meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
        family = (meta or {}).get("part_family") or part_family
    else:
        features = []
        conf = confidence
        family = part_family

    # dedupe unknowns by field
    seen: set[str] = set()
    deduped_unknowns: list[dict[str, Any]] = []
    for u in unknowns:
        key = str(u.get("field") or "")
        if key and key not in seen:
            seen.add(key)
            deduped_unknowns.append(u)

    next_action = _pick_next_action(
        confidence=conf,
        unknowns=deduped_unknowns,
        verify_ok=verify_ok,
    )

    reflection: dict[str, Any] = {
        "part_type": _part_type_label(str(family)),
        "units": units or "mm",
        "thickness": thickness,
        "primary_view": primary_view or "unknown",
        "features": features,
        "unknowns": deduped_unknowns,
        "next_action": next_action,
        "confidence": round(conf, 3),
    }
    if task_plan_meta:
        reflection["geometry_page"] = task_plan_meta.get("geometry_page")
        reflection["doc_kind"] = task_plan_meta.get("doc_kind")

    return {
        "interruption_question": INTERRUPTION_QUESTION,
        "interruption_question_ja": INTERRUPTION_QUESTION_JA,
        "target_reflection": reflection,
        "policy": "never_fabricate_missing_dimensions",
    }


def build_cad_j_output(
    ir_dict: dict[str, Any],
    *,
    verify_report: dict[str, Any] | None = None,
    scad_bytes: int = 0,
    step_available: bool = False,
    cadquery_available: bool = False,
) -> dict[str, Any]:
    """Post-emit QA bundle — judged by STEP validity, not latent plots."""
    vr = verify_report or {}
    clarify = ir_dict.get("clarify") or []
    ambiguous = [
        str(c.get("code") or "")
        for c in clarify
        if isinstance(c, dict) and c.get("code")
    ]
    return {
        "cad_ir": "present" if ir_dict.get("entities") else "empty",
        "cadquery_script": "available" if cadquery_available else "pending",
        "openscad_script": "available" if scad_bytes >= 40 else "pending",
        "qa_checks": {
            "dimension_match": bool(vr.get("ok", False)),
            "verify_score": vr.get("score"),
            "step_export": step_available,
            "ambiguous_fields": ambiguous[:12],
            "part_family": vr.get("part_family"),
        },
    }


def attach_cad_j_metadata(
    ir_dict: dict[str, Any],
    *,
    reflection: dict[str, Any],
    output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not cad_j_enabled():
        return ir_dict
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["cad_j"] = {
            "reflection": reflection,
            "output": output,
            "version": "1",
        }
    return ir_dict


def reflection_training_record(
    *,
    sample_id: str,
    source_path: str,
    ocr_text: str,
    reflection: dict[str, Any],
    ir_dict: dict[str, Any] | None = None,
    output: dict[str, Any] | None = None,
    status: str = "unknown",
) -> dict[str, Any]:
    """Export shape for counterfactual-reflection SFT (offline WS train loop)."""
    record: dict[str, Any] = {
        "id": sample_id,
        "input": {
            "source": source_path,
            "ocr_excerpt": (ocr_text or "")[:4000],
        },
        "interruption_question": reflection.get("interruption_question"),
        "target_reflection": reflection.get("target_reflection"),
        "policy": reflection.get("policy"),
        "status": status,
    }
    if ir_dict is not None:
        record["cad_ir"] = ir_dict
    if output is not None:
        record["qa_checks"] = output.get("qa_checks")
        record["cadquery_script"] = output.get("cadquery_script")
    return record
