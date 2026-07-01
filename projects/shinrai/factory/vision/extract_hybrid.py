"""Hybrid sketch extraction — ingest doc processing + Gemma vision → SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir, parse_ocr_dimensions
from factory_kernel.verify import build_shaft_ir_from_ocr, verify_sketch_ir
from extract_sketch import extract_sketch_ir, extract_sketch_ir_redo
from critique_sketch import critique_sketch_ir

DEFAULT_INGEST_URL = os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209")
INGEST_TIMEOUT = float(os.environ.get("FACTORY_INGEST_TIMEOUT", "120"))


async def _ingest_sketch(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    ingest_url: str | None = None,
) -> dict[str, Any]:
    url = (ingest_url or DEFAULT_INGEST_URL).rstrip("/") + "/ingest"
    data = image_path.read_bytes()
    files = {"file": (image_path.name, data, "application/octet-stream")}
    form = {"tenant_id": tenant_id, "product": product}
    async with httpx.AsyncClient(timeout=INGEST_TIMEOUT) as client:
        resp = await client.post(url, data=form, files=files)
        resp.raise_for_status()
        return resp.json()


async def extract_sketch_hybrid(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    genius_url: str | None = None,
    ingest_url: str | None = None,
    model: str | None = None,
    ingest_payload: dict[str, Any] | None = None,
) -> ValidationResult:
    """Run ingest OCR + vision; merge with OCR-trusted dimensions."""
    payload = ingest_payload
    ingest_error: str | None = None
    if payload is None:
        payload = {"chunks": [], "regions": []}
        try:
            payload = await _ingest_sketch(
                image_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
            )
        except Exception as exc:  # noqa: BLE001 — vision-only fallback
            ingest_error = str(exc)
    else:
        payload = dict(payload)

    vision_result = await extract_sketch_ir(image_path, genius_url=genius_url, model=model)
    if not vision_result.ok:
        if vision_result.ir is not None:
            base = vision_result.ir.model_dump()
            merged = merge_sketch_ir(base, payload)
            return parse_sketch_ir(merged)
        fallback = _fallback_ir_from_ocr(payload)
        if fallback is not None:
            parsed = parse_sketch_ir(fallback)
            if parsed.ir is not None:
                return parsed
        clarify_stub = _fallback_clarify_stub(payload, vision_result.errors)
        if clarify_stub is not None:
            return parse_sketch_ir(clarify_stub)
        if ingest_error:
            return ValidationResult(ok=False, errors=[f"ingest_failed: {ingest_error}", *vision_result.errors])
        return vision_result

    base = vision_result.ir.model_dump() if vision_result.ir else {"units": "mm", "entities": [], "clarify": []}
    merged = merge_sketch_ir(base, payload)
    if ingest_error:
        merged.setdefault("metadata", {})
        if isinstance(merged["metadata"], dict):
            merged["metadata"]["ingest_degraded"] = ingest_error

    return parse_sketch_ir(merged)


def _ocr_text_from_ingest(ingest_payload: dict[str, Any]) -> str:
    chunks = ingest_payload.get("chunks") or []
    return "\n".join(str(c.get("content") or "") for c in chunks)


def _attach_verify_metadata(ir_dict: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"]["verify_report"] = report
    return ir_dict


def _clarify_from_verify(ir_dict: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Add clarify items from verify failures so operator can review."""
    issues = report.get("issues") or []
    clarify = list(ir_dict.get("clarify") or [])
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}
    if "verify_failed" not in codes:
        clarify.append(
            {
                "code": "verify_failed",
                "message_en": "Auto-verification found issues with this extraction. Review dimensions and topology.",
                "message_ja": "自動検証で問題が見つかりました。寸法と形状を確認してください。",
            }
        )
    for issue in issues[:5]:
        if not isinstance(issue, dict):
            continue
        code = str(issue.get("code") or "verify_issue")
        if code in codes:
            continue
        clarify.append(
            {
                "code": code,
                "message_en": str(issue.get("message_en") or issue.get("detail_en") or code),
                "message_ja": str(issue.get("message_ja") or issue.get("detail_ja") or ""),
            }
        )
        codes.add(code)
    ir_dict["clarify"] = clarify
    return ir_dict


async def extract_sketch_hybrid_verified(
    image_path: Path,
    *,
    tenant_id: str,
    product: str,
    genius_url: str | None = None,
    ingest_url: str | None = None,
    model: str | None = None,
    critique_url: str | None = None,
    critique_model: str | None = None,
    max_redo: int = 1,
) -> ValidationResult:
    """Hybrid extract → verify → optional OCR shaft builder → critique redo → verify."""
    ingest_payload: dict[str, Any] = {"chunks": [], "regions": []}
    ingest_error: str | None = None
    try:
        ingest_payload = await _ingest_sketch(
            image_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
        )
    except Exception as exc:  # noqa: BLE001
        ingest_error = str(exc)

    ocr_text = _ocr_text_from_ingest(ingest_payload)
    result = await extract_sketch_hybrid(
        image_path,
        tenant_id=tenant_id,
        product=product,
        genius_url=genius_url,
        ingest_url=ingest_url,
        model=model,
        ingest_payload=ingest_payload,
    )

    if not result.ok or result.ir is None:
        return result

    ir_dict = result.ir.model_dump()
    vision_degraded = bool((ir_dict.get("metadata") or {}).get("vision_degraded"))
    report = verify_sketch_ir(result.ir, ocr_text=ocr_text, vision_degraded=vision_degraded)

    if not report.ok and report.part_family == "shaft":
        shaft_ir = build_shaft_ir_from_ocr(ocr_text, units=ir_dict.get("units") or "mm")
        if shaft_ir:
            merged_shaft = merge_sketch_ir(shaft_ir, ingest_payload)
            shaft_result = parse_sketch_ir(merged_shaft)
            if shaft_result.ok and shaft_result.ir:
                shaft_report = verify_sketch_ir(
                    shaft_result.ir, ocr_text=ocr_text, vision_degraded=vision_degraded
                )
                if shaft_report.ok or shaft_report.score > report.score:
                    result = shaft_result
                    ir_dict = result.ir.model_dump()
                    report = shaft_report
                    ir_dict.setdefault("metadata", {})
                    if isinstance(ir_dict["metadata"], dict):
                        ir_dict["metadata"]["shaft_from_ocr"] = True

    redo_count = 0
    while not report.ok and redo_count < max_redo:
        issue_dicts = [
            {
                "code": i.code,
                "message_en": i.message_en,
                "message_ja": i.message_ja,
                "severity": i.severity,
            }
            for i in report.issues
        ]
        critique = await critique_sketch_ir(
            image_path,
            ir_dict,
            issue_dicts,
            genius_url=critique_url or genius_url,
            model=critique_model or model,
        )
        redo = await extract_sketch_ir_redo(
            image_path,
            prior_ir=ir_dict,
            verify_issues=issue_dicts,
            critique=critique,
            genius_url=genius_url,
            model=model,
        )
        redo_count += 1
        if not redo.ok or redo.ir is None:
            break
        merged = merge_sketch_ir(redo.ir.model_dump(), ingest_payload)
        result = parse_sketch_ir(merged)
        if not result.ok or result.ir is None:
            break
        ir_dict = result.ir.model_dump()
        vision_degraded = bool((ir_dict.get("metadata") or {}).get("vision_degraded"))
        report = verify_sketch_ir(result.ir, ocr_text=ocr_text, vision_degraded=vision_degraded)

    ir_dict = _attach_verify_metadata(ir_dict, report.to_dict())
    if not report.ok:
        ir_dict = _clarify_from_verify(ir_dict, report.to_dict())
        parsed = parse_sketch_ir(ir_dict)
        if parsed.ir:
            return ValidationResult(
                ok=False,
                ir=parsed.ir,
                errors=[i.message_en for i in report.issues if i.severity == "error"],
                clarify=parsed.clarify or parsed.ir.clarify,
            )
        return ValidationResult(
            ok=False,
            errors=[i.message_en for i in report.issues if i.severity == "error"],
        )

    if ingest_error:
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict):
            ir_dict["metadata"]["ingest_degraded"] = ingest_error
    return parse_sketch_ir(ir_dict)


def _fallback_ir_from_ocr(ingest_payload: dict[str, Any]) -> dict[str, Any] | None:
    """Best-effort OCR-only fallback when the vision endpoint is text-only.

    It keeps uploads useful on appliance configurations where the genius mmproj
    is not currently mounted. OCR still owns numeric labels; topology is marked
    degraded and intentionally limited to common plates/disks.
    """
    chunks = ingest_payload.get("chunks") or []
    text = "\n".join(str(c.get("content") or "") for c in chunks)
    dims = parse_ocr_dimensions(text)
    if not dims:
        return None

    units = "in" if sum(1 for d in dims if d.unit == "in") > sum(1 for d in dims if d.unit == "mm") else "mm"
    diameters = [d.value for d in dims if d.kind == "diameter"]
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    thicknesses = [d.value for d in dims if d.kind == "thickness"]

    if len(linears) >= 2:
        width, height = linears[0], linears[1]
        ir: dict[str, Any] = {
            "units": units,
            "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
            "dimensions": [
                {"type": "linear", "id": "ocr_w", "value": width, "target": "plate.w"},
                {"type": "linear", "id": "ocr_h", "value": height, "target": "plate.h"},
            ],
            "features": [],
            "ops": [],
            "metadata": {"ocr_text": text[:4000], "hybrid": True, "vision_degraded": True},
        }
        if diameters:
            ir["features"].append(
                {"kind": "hole", "id": "h1", "center": [width / 2, height / 2], "diameter": diameters[0]}
            )
            ir["dimensions"].append({"type": "diameter", "id": "ocr_hole_d", "value": diameters[0], "target": "h1"})
        if thicknesses:
            ir["ops"].append({"kind": "extrude", "profile": "plate", "height": thicknesses[0]})
        return ir

    if diameters:
        diameter = diameters[0]
        ir = {
            "units": units,
            "view": "top",
            "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": diameter}],
            "dimensions": [{"type": "diameter", "id": "ocr_d", "value": diameter, "target": "disk"}],
            "ops": [],
            "metadata": {"ocr_text": text[:4000], "hybrid": True, "vision_degraded": True},
        }
        if thicknesses:
            ir["ops"].append({"kind": "extrude", "profile": "disk", "height": thicknesses[0]})
        return ir

    if linears:
        width = linears[0]
        height = max(width / 2, 1.0)
        return {
            "units": units,
            "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
            "dimensions": [{"type": "linear", "id": "ocr_w", "value": width, "target": "plate.w"}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": thicknesses[0]}] if thicknesses else [],
            "metadata": {"ocr_text": text[:4000], "hybrid": True, "vision_degraded": True},
        }
    return None


def _fallback_clarify_stub(
    ingest_payload: dict[str, Any], vision_errors: list[str]
) -> dict[str, Any] | None:
    """Last-resort operator review IR when vision fails and OCR cannot infer topology."""
    chunks = ingest_payload.get("chunks") or []
    text = "\n".join(str(c.get("content") or "") for c in chunks)
    if not text.strip() and not vision_errors:
        return None

    dims = parse_ocr_dimensions(text)
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    diameters = [d.value for d in dims if d.kind == "diameter"]
    thicknesses = [d.value for d in dims if d.kind == "thickness"]
    units = "in" if sum(1 for d in dims if d.unit == "in") > sum(1 for d in dims if d.unit == "mm") else "mm"
    width = linears[0] if linears else 100.0
    height = linears[1] if len(linears) > 1 else max(width / 2, 1.0)

    ir: dict[str, Any] = {
        "units": units,
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
        "dimensions": [
            {"type": "linear", "id": "review_w", "value": width, "target": "plate.w"},
            {"type": "linear", "id": "review_h", "value": height, "target": "plate.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": thicknesses[0]}] if thicknesses else [],
        "clarify": [
            {
                "code": "complex_drawing",
                "message_en": "This drawing could not be fully auto-read. Review and edit dimensions, then generate.",
                "message_ja": "図面を完全に自動読取できませんでした。寸法を確認・修正してから生成してください。",
            }
        ],
        "metadata": {
            "ocr_text": text[:4000],
            "hybrid": True,
            "vision_degraded": True,
            "vision_errors": vision_errors[:3],
        },
    }
    if diameters:
        ir["features"].append(
            {"kind": "hole", "id": "h1", "center": [width / 2, height / 2], "diameter": diameters[0]}
        )
        ir["dimensions"].append(
            {"type": "diameter", "id": "review_hole_d", "value": diameters[0], "target": "h1"}
        )
    return ir
