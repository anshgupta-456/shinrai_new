"""Fugu Factory pipeline — Worker VLM extract → verify → 26B reverify.

Replaces the legacy hybrid/critique/redo loop. The 26B genius NEVER extracts geometry;
it only runs qa_reverify (Thinker/Verifier). Small VLMs (Genie/ERNIE) are Workers.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from factory_kernel.clarify_policy import is_blocking, is_soft
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.verify import build_shaft_ir_from_ocr, verify_sketch_ir

from extract_sketch import extract_sketch_ir
from factory_conductor import FactoryExtractionPlan, plan_factory_extraction, resolve_worker_backend
from factory_ocr import (
    attach_document_context,
    enrich_payload_with_uocr,
    fallback_clarify_stub,
    fallback_ir_from_ocr,
    ingest_sketch,
    ocr_source_path,
    ocr_text_from_ingest,
    unlimited_ocr_markdown,
)
from qa_review import qa_enabled, qa_reverify

DEFAULT_QA_URL = os.environ.get(
    "FACTORY_QA_URL", os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")
).rstrip("/")
DEFAULT_QA_MODEL = os.environ.get("FACTORY_QA_MODEL", "shinrai-genius")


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


def _vision_pages(vision_images: list[Path] | None, plan: FactoryExtractionPlan) -> list[Path] | Path:
    if not vision_images:
        return []
    return vision_images[: plan.max_vision_pages]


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

    uocr_md = await unlimited_ocr_markdown(ocr_path)
    if uocr_md:
        payload = enrich_payload_with_uocr(payload, uocr_md)

    ocr_text = ocr_text_from_ingest(payload)
    page_count = len(vision_images) if vision_images else 1
    plan = await plan_factory_extraction(
        ocr_text, page_count=page_count, source_name=source_name or image_path.name
    )
    worker = await resolve_worker_backend(plan)
    pages = _vision_pages(vision_images, plan)
    vision_input: Path | list[Path] = pages if pages else image_path

    vision_result = await extract_sketch_ir(vision_input, backend=worker)
    if not vision_result.ok:
        if vision_result.ir is not None:
            merged = merge_sketch_ir(vision_result.ir.model_dump(), payload)
            return parse_sketch_ir(merged)
        ocr_ir = fallback_ir_from_ocr(payload)
        if ocr_ir is not None:
            return parse_sketch_ir(ocr_ir)
        stub = fallback_clarify_stub(payload, vision_result.errors)
        if stub is not None:
            return parse_sketch_ir(stub)
        errors = list(vision_result.errors)
        if ingest_error:
            errors.insert(0, f"ingest_failed: {ingest_error}")
        return ValidationResult(ok=False, errors=errors)

    assert vision_result.ir is not None
    model_clarify = [c.model_dump() for c in (vision_result.ir.clarify or [])]
    soft_notes = [c for c in model_clarify if is_soft(str(c.get("code") or ""))]
    if is_blocking([str(c.get("code") or "") for c in model_clarify]):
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
            }
        }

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
