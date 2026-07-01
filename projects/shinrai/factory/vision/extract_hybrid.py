"""Hybrid sketch extraction — ingest doc processing + Gemma vision → SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir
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
    if not vision_result.ok and vision_result.ir is None:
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
