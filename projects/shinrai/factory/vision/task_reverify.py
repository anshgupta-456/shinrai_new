"""Brief-level task reverify — does the resolved IR match the manufacturing plan?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from typing import Any

from drawing_task_plan import DrawingTaskPlan, mark_task_done, mark_task_failed
from factory_kernel.ir import SketchIR
from factory_kernel.verify import verify_sketch_ir
from qa_review import qa_enabled, qa_reverify

TOL_MM = float(os.environ.get("FACTORY_TASK_REVERIFY_TOL_MM", "0.6"))


def task_reverify_enabled() -> bool:
    return os.environ.get("FACTORY_TASK_REVERIFY", "1") == "1"


def _rect_dims(ir: SketchIR) -> tuple[float | None, float | None]:
    for e in ir.entities:
        if e.kind == "rect":
            return float(e.width), float(e.height)
    return None, None


def _hole_stats(ir: SketchIR) -> tuple[int, float | None]:
    holes = [f for f in ir.features if f.kind == "hole"]
    dia = float(holes[0].diameter) if holes else None
    return len(holes), dia


def _extrude_h(ir: SketchIR) -> float | None:
    for op in ir.ops:
        if op.kind == "extrude":
            return float(op.height)
    return None


def brief_task_reverify(
    ir_dict: dict[str, Any],
    plan: DrawingTaskPlan,
    *,
    ocr_text: str = "",
    verify_report: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Return clarify items when resolved IR diverges from the task plan / brief metadata."""
    if not task_reverify_enabled():
        mark_task_done(plan, "reverify_brief")
        return []

    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    brief = meta.get("designer_brief") if isinstance(meta.get("designer_brief"), dict) else {}

    clarify: list[dict[str, str]] = []
    parsed = None
    try:
        from factory_kernel.ir import parse_sketch_ir

        parsed = parse_sketch_ir(ir_dict)
    except Exception:
        mark_task_failed(plan, "reverify_brief", "ir_parse_failed")
        return [
            {
                "code": "task_reverify_parse_failed",
                "message_en": "Could not parse SketchIR for brief reverify.",
                "message_ja": "ブリーフ照合のための SketchIR 解析に失敗しました。",
            }
        ]

    if not parsed.ok or parsed.ir is None:
        mark_task_failed(plan, "reverify_brief", "ir_invalid")
        return clarify

    ir = parsed.ir
    w, h = _rect_dims(ir)
    hole_n, hole_d = _hole_stats(ir)
    extrude_h = _extrude_h(ir)

    # Brief expectations (designer fusion targets)
    exp_w = _f(brief.get("plate_width_mm"))
    exp_h = _f(brief.get("plate_height_mm"))
    exp_t = _f(brief.get("thickness_mm"))
    exp_holes = brief.get("hole_count")
    exp_hole_d = _f(brief.get("hole_diameter_mm"))

    if exp_w is not None and w is not None and abs(w - exp_w) > TOL_MM:
        clarify.append(
            {
                "code": "task_brief_width_mismatch",
                "message_en": f"Brief expects plate width {exp_w} mm; IR has {w} mm.",
                "message_ja": f"ブリーフの板幅 {exp_w} mm と IR の {w} mm が一致しません。",
            }
        )
    if exp_h is not None and h is not None and abs(h - exp_h) > TOL_MM:
        clarify.append(
            {
                "code": "task_brief_height_mismatch",
                "message_en": f"Brief expects plate height {exp_h} mm; IR has {h} mm.",
                "message_ja": f"ブリーフの板高 {exp_h} mm と IR の {h} mm が一致しません。",
            }
        )
    if exp_t is not None and extrude_h is not None and abs(extrude_h - exp_t) > TOL_MM:
        clarify.append(
            {
                "code": "task_brief_thickness_mismatch",
                "message_en": f"Brief expects thickness {exp_t} mm; extrude height is {extrude_h} mm.",
                "message_ja": f"板厚 {exp_t} mm と押出高 {extrude_h} mm が一致しません。",
            }
        )
    if isinstance(exp_holes, int) and exp_holes > 0 and hole_n != exp_holes:
        clarify.append(
            {
                "code": "task_brief_hole_count_mismatch",
                "message_en": f"Brief expects {exp_holes} holes; IR has {hole_n}.",
                "message_ja": f"ブリーフの穴数 {exp_holes} と IR の {hole_n} が一致しません。",
            }
        )
    if exp_hole_d is not None and hole_d is not None and abs(hole_d - exp_hole_d) > TOL_MM:
        clarify.append(
            {
                "code": "task_brief_hole_dia_mismatch",
                "message_en": f"Brief expects Ø{exp_hole_d} mm; IR has Ø{hole_d} mm.",
                "message_ja": f"ブリーフの穴径 Ø{exp_hole_d} mm と IR の Ø{hole_d} mm が一致しません。",
            }
        )

    # Pending handwriting tasks → soft advisory (not blocking unless strict)
    hw_pending = any(
        t.kind == "separate_handwriting" and t.status == "pending" for t in plan.tasks
    )
    if hw_pending and plan.handwriting_notes:
        clarify.append(
            {
                "code": "handwriting_note",
                "message_en": "Handwritten notes detected — confirm corrections before quote-grade CAD.",
                "message_ja": "手書き注記があります — 見積級 CAD の前に確認してください。",
            }
        )

    vr = verify_report or {}
    if vr and not vr.get("ok", True):
        mark_task_failed(plan, "verify_dimensions", "verify_failed")
    else:
        mark_task_done(plan, "verify_dimensions")

    if clarify:
        hard = [c for c in clarify if c["code"].startswith("task_brief_")]
        if hard:
            mark_task_failed(plan, "reverify_brief", f"{len(hard)} mismatch(es)")
        else:
            mark_task_done(plan, "reverify_brief")
    else:
        mark_task_done(plan, "reverify_brief")

    return clarify


async def brief_task_reverify_with_qa(
    vision_input,
    ir_dict: dict[str, Any],
    plan: DrawingTaskPlan,
    *,
    ocr_text: str,
    genius_url: str | None = None,
    model: str | None = None,
) -> list[dict[str, str]]:
    """Deterministic brief reverify + optional genius QA (fail-soft)."""
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    vr = meta.get("verify_report") if isinstance(meta.get("verify_report"), dict) else {}
    items = brief_task_reverify(ir_dict, plan, ocr_text=ocr_text, verify_report=vr)

    if qa_enabled() and not any(c["code"].startswith("task_brief_") for c in items):
        try:
            qa_items = await qa_reverify(
                vision_input,
                ir_dict,
                ocr_text,
                genius_url=genius_url,
                model=model,
            )
            items.extend(qa_items)
        except Exception:
            pass

    if isinstance(ir_dict.get("metadata"), dict):
        ir_dict["metadata"]["task_reverify"] = {
            "consistent": len([c for c in items if c["code"].startswith("task_brief_")]) == 0,
            "count": len(items),
            "plan_tasks_done": plan.to_metadata().get("tasks_done"),
        }
        ir_dict["metadata"]["drawing_task_plan"] = plan.to_metadata()
    return items


def _f(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
