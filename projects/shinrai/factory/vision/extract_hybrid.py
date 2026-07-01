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
from extract_sketch import extract_sketch_ir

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
) -> ValidationResult:
    """Run ingest OCR + vision; merge with OCR-trusted dimensions."""
    ingest_payload: dict[str, Any] = {"chunks": [], "regions": []}
    ingest_error: str | None = None
    try:
        ingest_payload = await _ingest_sketch(
            image_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
        )
    except Exception as exc:  # noqa: BLE001 — vision-only fallback
        ingest_error = str(exc)

    vision_result = await extract_sketch_ir(image_path, genius_url=genius_url, model=model)
    if not vision_result.ok:
        if vision_result.ir is not None:
            base = vision_result.ir.model_dump()
            merged = merge_sketch_ir(base, ingest_payload)
            return parse_sketch_ir(merged)
        fallback = _fallback_ir_from_ocr(ingest_payload)
        if fallback is not None:
            parsed = parse_sketch_ir(fallback)
            if parsed.ir is not None:
                return parsed
        clarify_stub = _fallback_clarify_stub(ingest_payload, vision_result.errors)
        if clarify_stub is not None:
            return parse_sketch_ir(clarify_stub)
        if ingest_error:
            return ValidationResult(ok=False, errors=[f"ingest_failed: {ingest_error}", *vision_result.errors])
        return vision_result

    base = vision_result.ir.model_dump() if vision_result.ir else {"units": "mm", "entities": [], "clarify": []}
    merged = merge_sketch_ir(base, ingest_payload)
    if ingest_error:
        merged.setdefault("metadata", {})
        if isinstance(merged["metadata"], dict):
            merged["metadata"]["ingest_degraded"] = ingest_error

    return parse_sketch_ir(merged)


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
