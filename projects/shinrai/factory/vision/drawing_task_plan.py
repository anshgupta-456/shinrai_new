"""Drawing task planner — classify pages, handwriting, geometry plan for complex PDFs.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from factory_kernel.document_context import (
    infer_doc_kind,
    parse_document_context,
    score_page_for_drawing,
)

TaskKind = Literal[
    "classify_pages",
    "extract_title_block",
    "separate_handwriting",
    "pick_geometry_page",
    "extract_geometry",
    "verify_dimensions",
    "reverify_brief",
]
TaskStatus = Literal["pending", "done", "skipped", "failed"]

_HANDWRITING = re.compile(
    r"手書|ラフ|スケッチ|handwritten|\[handwritten note",
    re.IGNORECASE,
)
_HANDWRITING_MD = re.compile(
    r">\s*\[handwritten note[^\]]*\]:\s*(.+)|~~(.+?)~~\s*→\s*(.+)",
    re.IGNORECASE,
)
_NOTES = re.compile(r"(?:注意事項|備考|特記|メモ)\s*[:：]?\s*([^\n\r]{3,120})", re.I)
_CORRECTION = re.compile(r"~~(.+?)~~\s*→\s*(.+)")


@dataclass
class DrawingTask:
    id: str
    kind: TaskKind
    status: TaskStatus = "pending"
    detail_en: str = ""
    detail_ja: str = ""


@dataclass
class DrawingTaskPlan:
    tasks: list[DrawingTask] = field(default_factory=list)
    target_summary_en: str = ""
    target_summary_ja: str = ""
    geometry_page: int = 1
    page_scores: list[float] = field(default_factory=list)
    handwriting_notes: list[str] = field(default_factory=list)
    doc_kind: str = "unknown"
    confidence: float = 0.5

    def to_metadata(self) -> dict[str, Any]:
        return {
            "target_summary_en": self.target_summary_en,
            "target_summary_ja": self.target_summary_ja,
            "geometry_page": self.geometry_page,
            "page_scores": self.page_scores,
            "handwriting_notes": self.handwriting_notes[:12],
            "doc_kind": self.doc_kind,
            "confidence": self.confidence,
            "tasks": [
                {
                    "id": t.id,
                    "kind": t.kind,
                    "status": t.status,
                    "detail_en": t.detail_en,
                    "detail_ja": t.detail_ja,
                }
                for t in self.tasks
            ],
            "tasks_done": sum(1 for t in self.tasks if t.status == "done"),
            "tasks_total": len(self.tasks),
        }


def task_planner_enabled() -> bool:
    return os.environ.get("FACTORY_TASK_PLANNER", "1") == "1"


def should_plan_tasks(
    *,
    page_count: int,
    complexity: str,
    ocr_text: str,
) -> bool:
    if not task_planner_enabled():
        return False
    if page_count > 1 or complexity == "complex":
        return True
    if _HANDWRITING.search(ocr_text or ""):
        return True
    kind = infer_doc_kind(ocr_text or "")
    return kind in ("quote_request", "order_form", "mixed")


def _page_texts(ocr_text: str, page_count: int) -> list[str]:
    if not ocr_text:
        return [""] * max(1, page_count)
    parts = re.split(r"<PAGE>\s*", ocr_text, flags=re.IGNORECASE)
    if len(parts) >= page_count:
        return [p.strip() for p in parts[:page_count]]
    return [ocr_text] * max(1, page_count)


def extract_handwriting_annotations(
    ocr_text: str,
    *,
    doc_markdown: str = "",
) -> list[dict[str, Any]]:
    """Heuristic annotation extraction from OCR / PixelRAG markdown."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    blob = f"{ocr_text}\n{doc_markdown}"

    for m in _HANDWRITING_MD.finditer(blob):
        text = (m.group(1) or m.group(3) or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        kind = "correction" if m.group(2) else "note"
        ann: dict[str, Any] = {"kind": kind, "text": text[:200]}
        if m.group(2) and m.group(3):
            ann["supersedes"] = m.group(2).strip()[:80]
        out.append(ann)

    for m in _NOTES.finditer(blob):
        text = m.group(1).strip()
        if text and text not in seen:
            seen.add(text)
            out.append({"kind": "note", "text": text[:200]})

    if _HANDWRITING.search(blob) and not out:
        out.append(
            {
                "kind": "note",
                "text": "Handwriting detected — operator verify before quote-grade CAD.",
            }
        )
    return out[:20]


def _pick_geometry_page(scores: list[float], page_count: int) -> int:
    if not scores:
        return 1
    best = max(scores)
    if best <= 0 and page_count > 1:
        return page_count
    return max(range(len(scores)), key=lambda i: (scores[i], i)) + 1


def plan_drawing_tasks(
    ocr_text: str,
    *,
    page_count: int = 1,
    complexity: str = "simple",
    source_path: str = "",
    designer_page: int | None = None,
    brief_summary_en: str = "",
    brief_summary_ja: str = "",
) -> DrawingTaskPlan:
    """Build an ordered task list for complex manufacturing PDFs."""
    ctx = parse_document_context(ocr_text, source_path=source_path)
    texts = _page_texts(ocr_text, page_count)
    scores = [score_page_for_drawing(t) for t in texts]
    geo_page = designer_page or _pick_geometry_page(scores, page_count)

    target_en = brief_summary_en or _target_en(ctx, geo_page, scores)
    target_ja = brief_summary_ja or _target_ja(ctx, geo_page, scores)
    hw = extract_handwriting_annotations(ocr_text)

    tasks = [
        DrawingTask(
            id="t1_classify",
            kind="classify_pages",
            status="done",
            detail_en=f"doc_kind={ctx.doc_kind}; {page_count} page(s); scores={[round(s, 1) for s in scores]}",
            detail_ja=f"文書種別={ctx.doc_kind}; {page_count}ページ",
        ),
        DrawingTask(
            id="t2_title",
            kind="extract_title_block",
            status="done" if ctx.part_name or ctx.material else "pending",
            detail_en=_title_detail_en(ctx),
            detail_ja=_title_detail_ja(ctx),
        ),
        DrawingTask(
            id="t3_handwriting",
            kind="separate_handwriting",
            status="done" if hw else ("skipped" if not _HANDWRITING.search(ocr_text or "") else "pending"),
            detail_en=f"{len(hw)} annotation(s) separated from geometry",
            detail_ja=f"手書き注記 {len(hw)} 件を幾何と分離",
        ),
        DrawingTask(
            id="t4_geometry_page",
            kind="pick_geometry_page",
            status="done",
            detail_en=f"geometry page {geo_page} (score={scores[geo_page - 1]:.1f})",
            detail_ja=f"図面ページ {geo_page} を選択",
        ),
        DrawingTask(
            id="t5_extract",
            kind="extract_geometry",
            status="pending",
            detail_en="Extract SketchIR from selected geometry view",
            detail_ja="選択ビューから SketchIR を抽出",
        ),
        DrawingTask(
            id="t6_verify",
            kind="verify_dimensions",
            status="pending",
            detail_en="Deterministic verify + OCR parity",
            detail_ja="決定論的検証 + OCR 照合",
        ),
        DrawingTask(
            id="t7_reverify",
            kind="reverify_brief",
            status="pending",
            detail_en="Compare resolved CAD against manufacturing brief",
            detail_ja="製造ブリーフと生成 CAD の照合",
        ),
    ]

    conf = 0.55
    if ctx.part_name and ctx.material:
        conf += 0.15
    if max(scores) >= 6:
        conf += 0.15
    if geo_page >= 1:
        conf += 0.05

    return DrawingTaskPlan(
        tasks=tasks,
        target_summary_en=target_en,
        target_summary_ja=target_ja,
        geometry_page=geo_page,
        page_scores=scores,
        handwriting_notes=[a.get("text", "") for a in hw if a.get("text")],
        doc_kind=ctx.doc_kind,
        confidence=min(1.0, conf),
    )


def _target_en(ctx, geo_page: int, scores: list[float]) -> str:
    parts = [f"Machinable part from page {geo_page}"]
    if ctx.part_name:
        parts.append(f"part={ctx.part_name}")
    if ctx.material:
        parts.append(f"material={ctx.material}")
    if ctx.thickness_mm is not None:
        parts.append(f"t={ctx.thickness_mm}mm")
    if ctx.quantity is not None:
        parts.append(f"qty={ctx.quantity}")
    return "; ".join(parts)


def _target_ja(ctx, geo_page: int, scores: list[float]) -> str:
    parts = [f"ページ{geo_page}の加工図面"]
    if ctx.part_name:
        parts.append(f"品名={ctx.part_name}")
    if ctx.material:
        parts.append(f"材質={ctx.material}")
    if ctx.thickness_mm is not None:
        parts.append(f"板厚={ctx.thickness_mm}mm")
    return "; ".join(parts)


def _title_detail_en(ctx) -> str:
    bits = []
    if ctx.part_name:
        bits.append(f"part={ctx.part_name}")
    if ctx.material:
        bits.append(f"material={ctx.material}")
    if ctx.quantity is not None:
        bits.append(f"qty={ctx.quantity}")
    return ", ".join(bits) or "title block sparse"


def _title_detail_ja(ctx) -> str:
    bits = []
    if ctx.part_name:
        bits.append(f"品名={ctx.part_name}")
    if ctx.material:
        bits.append(f"材質={ctx.material}")
    return ", ".join(bits) or "表題欄情報不足"


def merge_annotations_into_ir(
    ir_dict: dict[str, Any],
    annotations: list[dict[str, Any]],
) -> dict[str, Any]:
    if not annotations:
        return ir_dict
    existing = list(ir_dict.get("annotations") or [])
    codes = {(a.get("kind"), a.get("text")) for a in existing if isinstance(a, dict)}
    for ann in annotations:
        key = (ann.get("kind"), ann.get("text"))
        if key not in codes:
            existing.append(ann)
            codes.add(key)
    ir_dict["annotations"] = existing
    return ir_dict


def mark_task_done(plan: DrawingTaskPlan, kind: TaskKind) -> None:
    for t in plan.tasks:
        if t.kind == kind and t.status == "pending":
            t.status = "done"


def mark_task_failed(plan: DrawingTaskPlan, kind: TaskKind, detail: str = "") -> None:
    for t in plan.tasks:
        if t.kind == kind:
            t.status = "failed"
            if detail:
                t.detail_en = detail[:200]


def attach_task_plan_metadata(ir_dict: dict[str, Any], plan: DrawingTaskPlan) -> dict[str, Any]:
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["drawing_task_plan"] = plan.to_metadata()
    return ir_dict
