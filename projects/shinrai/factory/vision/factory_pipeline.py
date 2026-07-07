"""Fugu Factory pipeline — Worker VLM extract → verify → 26B reverify.

Replaces the legacy hybrid/critique/redo loop. The 26B genius NEVER extracts geometry;
it only runs qa_reverify (Thinker/Verifier). Small VLMs (Genie/ERNIE) are Workers.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from factory_kernel.clarify_policy import is_blocking, is_soft
from factory_kernel.document_context import score_page_for_drawing
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.verify import build_shaft_ir_from_ocr, verify_sketch_ir

from extract_sketch import extract_sketch_ir, vision_backend
from factory_conductor import FactoryExtractionPlan, plan_factory_extraction, resolve_worker_backend
from factory_designer import (
    apply_designer_fusion,
    designer_enabled,
    plan_manufacturing_brief,
    select_geometry_pages,
)
from factory_ocr import (
    attach_document_context,
    enrich_payload_with_doc_md,
    hybrid_doc_markdown,
    fallback_clarify_stub,
    fallback_ir_from_ocr,
    ingest_sketch,
    ocr_source_path,
    ocr_text_from_ingest,
    stamp_drawing_complexity,
)
from pipeline_a import run_pipeline_a, should_run_pipeline_a
from qa_review import qa_enabled, qa_reverify

DEFAULT_QA_URL = os.environ.get(
    "FACTORY_QA_URL", os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")
).rstrip("/")
DEFAULT_QA_MODEL = os.environ.get("FACTORY_QA_MODEL", "shinrai-genius")

# Small-VLM eval lanes (Fugu Worker). Production extraction uses gemma (26B+mmproj).
_EVAL_VLM_BACKENDS = frozenset(
    {"genie", "ernie", "geniesim", "genie-sim", "ernie-vl", "ernie4.5"}
)


def _extraction_backend(resolved_worker: str) -> str:
    """Honor FACTORY_VISION_BACKEND=gemma for production; conductor worker for eval VLMs."""
    configured = vision_backend()
    if configured not in _EVAL_VLM_BACKENDS:
        return configured
    return resolved_worker


def _merge_soft_notes(ir_dict: dict[str, Any], notes: list[dict[str, Any]]) -> dict[str, Any]:
    if not notes:
        return ir_dict
    clarify = list(ir_dict.get("clarify") or [])
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}
    for n in notes:
        if isinstance(n, dict) and n.get("code") not in codes:
            clarify.append(n)
    ir_dict["clarify"] = clarify
    return ir_dict


def _clarify_from_verify(ir_dict: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    issues = report.get("issues") or []
    clarify = list(ir_dict.get("clarify") or [])
    for issue in issues:
        if not isinstance(issue, dict):
            continue
        if issue.get("severity") != "error":
            continue
        code = str(issue.get("code") or "verify_failed")
        if any(isinstance(c, dict) and c.get("code") == code for c in clarify):
            continue
        clarify.append(
            {
                "code": code,
                "message_en": str(issue.get("message_en") or code),
                "message_ja": str(issue.get("message_ja") or ""),
            }
        )
    ir_dict["clarify"] = clarify
    return ir_dict


def _page_texts_from_ocr(ocr_text: str, page_count: int) -> list[str]:
    if not ocr_text:
        return [""] * page_count
    parts = re.split(r"<PAGE>\s*", ocr_text, flags=re.IGNORECASE)
    if len(parts) >= page_count:
        return [p.strip() for p in parts[:page_count]]
    return [ocr_text] * page_count


def _vision_pages(
    vision_images: list[Path] | None,
    plan: FactoryExtractionPlan,
    *,
    ocr_text: str = "",
) -> list[Path] | Path:
    if not vision_images:
        return []
    limit = max(1, plan.max_vision_pages)
    if len(vision_images) <= limit:
        return vision_images[:limit]

    page_texts = _page_texts_from_ocr(ocr_text, len(vision_images))
    scored = [
        (score_page_for_drawing(page_texts[i]), i, img)
        for i, img in enumerate(vision_images)
    ]
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [img for _, _, img in scored[:limit]]


async def run_factory_fugu_pipeline(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    ingest_url: str | None = None,
    vision_images: list[Path] | None = None,
    source_name: str = "",
) -> ValidationResult:
    """Fugu loop: OCR → Conductor plan → Worker VLM → verify → 26B qa_reverify."""
    ocr_path = ocr_source_path(image_path, vision_images)
    ingest_error: str | None = None
    payload: dict[str, Any] = {"chunks": [], "regions": []}
    try:
        payload = await ingest_sketch(
            ocr_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
        )
    except Exception as exc:
        ingest_error = str(exc)

    uocr_md, doc_lane = await hybrid_doc_markdown(ocr_path, vision_pages=vision_images)
    doc_markdown_meta: dict[str, Any] = {}
    if uocr_md:
        payload = enrich_payload_with_doc_md(payload, uocr_md, doc_lane or "pixelrag")
        doc_markdown_meta = {
            "lane": doc_lane or "pixelrag",
            "page_count": max(1, uocr_md.count("<PAGE>") + 1),
            "doc_chars": len(uocr_md),
        }
        if isinstance(payload.get("metadata"), dict):
            doc_markdown_meta["unlimited_ocr"] = bool(payload["metadata"].get("unlimited_ocr"))
            doc_markdown_meta["pixelrag_doc"] = bool(payload["metadata"].get("pixelrag_doc"))
            payload["metadata"]["doc_markdown"] = doc_markdown_meta
        print(
            f"[factory] doc_lane={doc_lane} pages={doc_markdown_meta['page_count']} "
            f"chars={doc_markdown_meta['doc_chars']} vision_pages={len(vision_images or [])}",
            flush=True,
        )

    ocr_text = ocr_text_from_ingest(payload)
    page_count = len(vision_images) if vision_images else 1

    brief = None
    if page_count > 1 and designer_enabled():
        brief = await plan_manufacturing_brief(
            ocr_text, page_count=page_count, source_name=source_name or image_path.name
        )

    plan = await plan_factory_extraction(
        ocr_text, page_count=page_count, source_name=source_name or image_path.name
    )
    worker = await resolve_worker_backend(plan)

    pipeline_a_confidence = 0.0
    pipeline_a_skipped_vlm = False
    if should_run_pipeline_a():
        pa = await run_pipeline_a(
            image_path,
            ocr_text=ocr_text,
            payload=payload,
            vision_images=vision_images,
        )
        pipeline_a_confidence = pa.confidence
        if pa.skipped_vlm and pa.validation.ir is not None:
            pipeline_a_skipped_vlm = True
            ir_dict = attach_document_context(
                pa.validation.ir.model_dump(), payload, source_path=str(image_path)
            )
            ir_dict.setdefault("metadata", {})
            if isinstance(ir_dict["metadata"], dict):
                ir_dict["metadata"]["fugu"] = {
                    "plan": {
                        "worker": worker,
                        "complexity": plan.complexity,
                        "part_family": plan.part_family,
                        "max_vision_pages": plan.max_vision_pages,
                        "source": plan.source,
                    },
                    "doc_lane": doc_lane or payload.get("metadata", {}).get("doc_markdown_lane"),
                    "pipeline_mode": "pipeline_a",
                    "pipeline_a_confidence": pipeline_a_confidence,
                }
                if doc_markdown_meta:
                    ir_dict["metadata"]["doc_markdown"] = doc_markdown_meta
            parsed_pa = parse_sketch_ir(ir_dict)
            if parsed_pa.ir is not None:
                report = verify_sketch_ir(parsed_pa.ir, ocr_text=ocr_text, vision_degraded=False)
                ir_dict = parsed_pa.ir.model_dump()
                ir_dict.setdefault("metadata", {})
                if isinstance(ir_dict["metadata"], dict):
                    ir_dict["metadata"]["verify_report"] = report.to_dict()
                if report.ok:
                    if qa_enabled():
                        try:
                            qa_items = await qa_reverify(
                                image_path,
                                ir_dict,
                                ocr_text,
                                genius_url=DEFAULT_QA_URL,
                                model=DEFAULT_QA_MODEL,
                            )
                        except Exception:
                            qa_items = []
                        if qa_items:
                            ir_dict = _merge_soft_notes(ir_dict, qa_items)
                            return parse_sketch_ir(ir_dict)
                    return parse_sketch_ir(ir_dict)

    if brief is not None:
        pages = select_geometry_pages(vision_images, brief, max_pages=plan.max_vision_pages)
    else:
        pages = _vision_pages(vision_images, plan, ocr_text=ocr_text)
    vision_input: Path | list[Path] = pages if pages else image_path

    extract_backend = _extraction_backend(worker)
    vision_result = await extract_sketch_ir(vision_input, backend=extract_backend)
    if not vision_result.ok and extract_backend in _EVAL_VLM_BACKENDS:
        gemma_retry = await extract_sketch_ir(vision_input, backend="gemma")
        if gemma_retry.ok or gemma_retry.ir is not None:
            vision_result = gemma_retry
    if not vision_result.ok:
        if vision_result.ir is not None:
            merged = merge_sketch_ir(vision_result.ir.model_dump(), payload)
            merged = stamp_drawing_complexity(merged, ocr_text)
            parsed = parse_sketch_ir(merged)
            if parsed.ir is not None:
                degraded = bool(
                    isinstance(merged.get("metadata"), dict)
                    and merged["metadata"].get("vision_degraded")
                ) or any(e.startswith("vision_") for e in (vision_result.errors or []))
                report = verify_sketch_ir(
                    parsed.ir,
                    ocr_text=ocr_text,
                    vision_degraded=degraded,
                )
                ir_dict = parsed.ir.model_dump()
                ir_dict.setdefault("metadata", {})
                if isinstance(ir_dict["metadata"], dict):
                    ir_dict["metadata"]["verify_report"] = report.to_dict()
                    ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]
                    if degraded:
                        ir_dict["metadata"]["vision_degraded"] = True
                if not report.ok:
                    ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
                return parse_sketch_ir(ir_dict)
            return parsed
        ocr_ir = fallback_ir_from_ocr(payload)
        if ocr_ir is not None:
            parsed = parse_sketch_ir(ocr_ir)
            if parsed.ir is not None:
                report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text, vision_degraded=True)
                ir_dict = parsed.ir.model_dump()
                ir_dict.setdefault("metadata", {})
                if isinstance(ir_dict["metadata"], dict):
                    ir_dict["metadata"]["verify_report"] = report.to_dict()
                    ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]
                if not report.ok:
                    ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
                return parse_sketch_ir(ir_dict)
            return parsed
        stub = fallback_clarify_stub(payload, vision_result.errors)
        if stub is not None:
            return parse_sketch_ir(stub)
        errors = list(vision_result.errors)
        # Ingest is fail-soft — only surface when we have zero OCR text to recover from.
        if ingest_error and not ocr_text.strip():
            errors.insert(0, f"ingest_failed: {ingest_error}")
        return ValidationResult(ok=False, errors=errors)

    assert vision_result.ir is not None
    ir_merged = merge_sketch_ir(vision_result.ir.model_dump(), payload)
    if brief is not None:
        ir_merged = apply_designer_fusion(ir_merged, brief, ocr_text)
    else:
        ir_merged, hole_notes = normalize_holes_in_plate(ir_merged)
        if hole_notes:
            clarify = list(ir_merged.get("clarify") or [])
            clarify.extend(hole_notes)
            ir_merged["clarify"] = clarify
    ir_pre = stamp_drawing_complexity(ir_merged, ocr_text)
    pre_parsed = parse_sketch_ir(ir_pre)
    if pre_parsed.ir is not None:
        vision_result = pre_parsed

    model_clarify = [c.model_dump() for c in (vision_result.ir.clarify or [])] if vision_result.ir else []
    soft_notes = [c for c in model_clarify if is_soft(str(c.get("code") or ""))]

    clarify_codes = [c.code for c in vision_result.ir.clarify] if vision_result.ir else []
    if is_blocking(clarify_codes):
        if vision_result.ir is not None:
            ir_dict = vision_result.ir.model_dump()
            report = verify_sketch_ir(vision_result.ir, ocr_text=ocr_text)
            ir_dict.setdefault("metadata", {})
            if isinstance(ir_dict["metadata"], dict):
                ir_dict["metadata"]["verify_report"] = report.to_dict()
                ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]
            return parse_sketch_ir(ir_dict)
        return vision_result

    ir_dict = attach_document_context(
        vision_result.ir.model_dump(), payload, source_path=str(image_path)
    )
    ir_dict["clarify"] = []
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["fugu"] = {
            "plan": {
                "worker": worker,
                "complexity": plan.complexity,
                "part_family": plan.part_family,
                "max_vision_pages": plan.max_vision_pages,
                "source": plan.source,
            },
            "doc_lane": doc_lane or payload.get("metadata", {}).get("doc_markdown_lane"),
            "pipeline_mode": "pipeline_a" if should_run_pipeline_a() else "fugu_legacy",
            "pipeline_a_confidence": pipeline_a_confidence,
            "pipeline_a_skipped_vlm": pipeline_a_skipped_vlm,
        }
        if doc_markdown_meta:
            ir_dict["metadata"]["doc_markdown"] = doc_markdown_meta
        if brief is not None:
            ir_dict["metadata"]["designer_brief"] = brief.to_metadata()
            ir_dict["metadata"]["designer_hero_page"] = brief.primary_geometry_page

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ok or parsed.ir is None:
        return _merge_notes_result(parsed, soft_notes)

    ir_dict = parsed.ir.model_dump()
    report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text, vision_degraded=False)

    if not report.ok and report.part_family == "shaft":
        shaft_ir = build_shaft_ir_from_ocr(ocr_text, units=ir_dict.get("units") or "mm")
        if shaft_ir:
            shaft_merged = merge_sketch_ir(shaft_ir, payload)
            shaft_parsed = parse_sketch_ir(shaft_merged)
            if shaft_parsed.ok and shaft_parsed.ir:
                shaft_report = verify_sketch_ir(shaft_parsed.ir, ocr_text=ocr_text)
                if shaft_report.ok or shaft_report.score > report.score:
                    parsed = shaft_parsed
                    ir_dict = parsed.ir.model_dump()
                    report = shaft_report

    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report.to_dict()
        ir_dict["metadata"]["ocr_text"] = ocr_text[:4000]

    if not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
        ir_dict = _merge_soft_notes(ir_dict, soft_notes)
        return parse_sketch_ir(ir_dict)

    if ingest_error and isinstance(ir_dict.get("metadata"), dict):
        ir_dict["metadata"]["ingest_degraded"] = ingest_error

    if qa_enabled():
        try:
            qa_items = await qa_reverify(
                vision_input,
                ir_dict,
                ocr_text,
                genius_url=DEFAULT_QA_URL,
                model=DEFAULT_QA_MODEL,
            )
        except Exception:
            qa_items = []
        if qa_items:
            ir_dict = _merge_soft_notes(ir_dict, qa_items)
            if isinstance(ir_dict.get("metadata"), dict):
                ir_dict["metadata"]["qa_reverify"] = {"consistent": False, "count": len(qa_items)}
            return parse_sketch_ir(ir_dict)
        if isinstance(ir_dict.get("metadata"), dict):
            ir_dict["metadata"]["qa_reverify"] = {"consistent": True, "count": 0}

    ir_dict = _merge_soft_notes(ir_dict, soft_notes)
    return parse_sketch_ir(ir_dict)


def _merge_notes_result(result: ValidationResult, notes: list[dict[str, Any]]) -> ValidationResult:
    if not notes or result.ir is None:
        return result
    merged = _merge_soft_notes(result.ir.model_dump(), notes)
    return parse_sketch_ir(merged)
