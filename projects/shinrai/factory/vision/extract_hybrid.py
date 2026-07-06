"""Hybrid sketch extraction — ingest doc processing + Gemma vision → SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.document_context import parse_document_context
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_kernel.merge import merge_sketch_ir, parse_ocr_dimensions
from factory_kernel.verify import (
    _expected_feature_count,
    build_shaft_ir_from_ocr,
    verify_sketch_ir,
)
from factory_kernel.clarify_policy import is_blocking, is_soft
from qa_review import qa_enabled, qa_reverify
from extract_sketch import extract_sketch_ir, extract_sketch_ir_redo
from critique_sketch import critique_sketch_ir


def _merge_notes(ir_dict: dict[str, Any], notes: list[dict[str, Any]]) -> dict[str, Any]:
    """Append advisory (soft) clarify notes to an IR dict, de-duped by code."""
    if not notes:
        return ir_dict
    clarify = list(ir_dict.get("clarify") or [])
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}
    for n in notes:
        if isinstance(n, dict) and n.get("code") not in codes:
            clarify.append(n)
            codes.add(n.get("code"))
    ir_dict["clarify"] = clarify
    return ir_dict


def _with_notes(result: ValidationResult, notes: list[dict[str, Any]]) -> ValidationResult:
    """Re-attach soft notes to a ValidationResult (parsing through the IR)."""
    if not notes or result.ir is None:
        return result
    merged = _merge_notes(result.ir.model_dump(), notes)
    return parse_sketch_ir(merged)

DEFAULT_INGEST_URL = os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209")
INGEST_TIMEOUT = float(os.environ.get("FACTORY_INGEST_TIMEOUT", "120"))
UNLIMITED_OCR_URL = os.environ.get("FACTORY_UNLIMITED_OCR_URL", os.environ.get("SHINRAI_UNLIMITED_OCR_URL", "")).strip().rstrip("/")
UNLIMITED_OCR_TIMEOUT = float(os.environ.get("FACTORY_UNLIMITED_OCR_TIMEOUT", "180"))


def _ocr_source_path(image_path: Path, vision_images: list[Path] | None) -> Path:
    """OCR/Unlimited-OCR on rendered PNG pages when a PDF was rasterized for vision."""
    if vision_images:
        return vision_images[0]
    return image_path


async def _unlimited_ocr_markdown(image_path: Path) -> str | None:
    """Fetch structured markdown from SHINRAI Unlimited-OCR (all-products doc lane). Fail-soft."""
    if not UNLIMITED_OCR_URL:
        return None
    data = image_path.read_bytes()
    files = {"file": (image_path.name, data, "application/octet-stream")}
    try:
        async with httpx.AsyncClient(timeout=UNLIMITED_OCR_TIMEOUT) as client:
            resp = await client.post(
                f"{UNLIMITED_OCR_URL}/v1/parse",
                params={"filename": image_path.name},
                files=files,
            )
            if resp.status_code >= 400:
                return None
            body = resp.json()
            md = str(body.get("markdown") or "").strip()
            return md or None
    except Exception:  # noqa: BLE001
        return None


def _enrich_payload_with_uocr(payload: dict[str, Any], markdown: str) -> dict[str, Any]:
    """Merge Unlimited-OCR markdown into ingest chunks for OCR dimension merge."""
    out = dict(payload)
    chunks = list(out.get("chunks") or [])
    uocr_chunk = {
        "text": markdown,
        "page_start": 1,
        "page_end": max(1, markdown.count("<PAGE>") + 1),
        "source": "unlimited-ocr",
    }
    chunks.insert(0, uocr_chunk)
    out["chunks"] = chunks
    out.setdefault("metadata", {})
    if isinstance(out["metadata"], dict):
        out["metadata"]["unlimited_ocr"] = True
        out["metadata"]["unlimited_ocr_chars"] = len(markdown)
    return out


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
    vision_images: list[Path] | None = None,
) -> ValidationResult:
    """Run ingest OCR + vision; merge with OCR-trusted dimensions."""
    ocr_path = _ocr_source_path(image_path, vision_images)
    payload = ingest_payload
    ingest_error: str | None = None
    if payload is None:
        payload = {"chunks": [], "regions": []}
        try:
            payload = await _ingest_sketch(
                ocr_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
            )
        except Exception as exc:  # noqa: BLE001 — vision-only fallback
            ingest_error = str(exc)
    else:
        payload = dict(payload)

    # Unlimited-OCR (baidu/Unlimited-OCR) — shared doc lane for all 3 products.
    # Richer JA dimension text than PaddleOCR alone on dense quote-form PDFs.
    uocr_md = await _unlimited_ocr_markdown(ocr_path)
    if uocr_md:
        payload = _enrich_payload_with_uocr(payload, uocr_md)

    vision_result = await extract_sketch_ir(vision_images or image_path, genius_url=genius_url, model=model)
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
    merged = _attach_document_context(merged, payload, source_path=str(image_path))
    if ingest_error:
        merged.setdefault("metadata", {})
        if isinstance(merged["metadata"], dict):
            merged["metadata"]["ingest_degraded"] = ingest_error

    return parse_sketch_ir(merged)


def _ocr_text_from_ingest(ingest_payload: dict[str, Any]) -> str:
    chunks = ingest_payload.get("chunks") or []
    return "\n".join(str(c.get("content") or "") for c in chunks)


def _attach_document_context(
    ir_dict: dict[str, Any],
    ingest_payload: dict[str, Any],
    *,
    source_path: str = "",
) -> dict[str, Any]:
    """Enrich IR metadata with quote-form / title-block fields from OCR."""
    ocr_text = _ocr_text_from_ingest(ingest_payload)
    if not ocr_text.strip():
        return ir_dict
    ctx = parse_document_context(ocr_text, source_path=source_path)
    ir_dict.setdefault("metadata", {})
    if isinstance(ir_dict["metadata"], dict):
        ir_dict["metadata"].update(ctx.to_metadata())
        spec = ctx.spec_context()
        if spec:
            ir_dict["metadata"]["document_context_text"] = spec
    return ir_dict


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
    vision_images: list[Path] | None = None,
) -> ValidationResult:
    """Hybrid extract → verify → optional OCR shaft builder → critique redo → verify."""
    ocr_path = _ocr_source_path(image_path, vision_images)
    ingest_payload: dict[str, Any] = {"chunks": [], "regions": []}
    ingest_error: str | None = None
    try:
        ingest_payload = await _ingest_sketch(
            ocr_path, tenant_id=tenant_id, product=product, ingest_url=ingest_url
        )
    except Exception as exc:  # noqa: BLE001
        ingest_error = str(exc)

    uocr_md = await _unlimited_ocr_markdown(ocr_path)
    if uocr_md:
        ingest_payload = _enrich_payload_with_uocr(ingest_payload, uocr_md)

    ocr_text = _ocr_text_from_ingest(ingest_payload)
    result = await extract_sketch_hybrid(
        image_path,
        tenant_id=tenant_id,
        product=product,
        genius_url=genius_url,
        ingest_url=ingest_url,
        model=model,
        ingest_payload=ingest_payload,
        vision_images=vision_images,
    )

    if result.ir is None:
        return result

    # The model may attach its own clarifies. HARD ones (bend, wrong part type,
    # ambiguous units, multi-part) short-circuit to review. SOFT ones (hole
    # positions, finish/material notes, corner radius) must NOT skip the
    # deterministic verify + grounded QA — carry them and re-merge at the end so a
    # best-estimate solid still gets fully checked.
    model_clarify = [c.model_dump() for c in (result.ir.clarify or [])]
    soft_notes = [c for c in model_clarify if is_soft(str(c.get("code") or ""))]
    if not result.ok and is_blocking([str(c.get("code") or "") for c in model_clarify]):
        return result

    ir_dict = _attach_document_context(
        result.ir.model_dump(), ingest_payload, source_path=str(image_path)
    )
    ir_dict["clarify"] = []  # verify/QA run on the geometry; soft notes re-merged below
    result = parse_sketch_ir(ir_dict)
    if not result.ok or result.ir is None:
        # geometry itself is incomplete (e.g. no ops) — return with any soft notes
        return _with_notes(result, soft_notes)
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
        critique_image = (vision_images or [image_path])[0]
        try:
            critique = await critique_sketch_ir(
                critique_image,
                ir_dict,
                issue_dicts,
                genius_url=critique_url or genius_url,
                model=critique_model or model,
            )
            redo = await extract_sketch_ir_redo(
                vision_images or image_path,
                prior_ir=ir_dict,
                verify_issues=issue_dicts,
                critique=critique,
                genius_url=genius_url,
                model=model,
            )
        except Exception as exc:  # noqa: BLE001 — missing VLM downgrades to operator review
            ir_dict.setdefault("metadata", {})
            if isinstance(ir_dict["metadata"], dict):
                ir_dict["metadata"]["redo_degraded"] = str(exc)[:300]
            break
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
        ir_dict = _merge_notes(ir_dict, soft_notes)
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

    # REVERIFY (grounded genius QA): deterministic gates passed — now cross-check
    # the resolved spec against the drawing + OCR facts. Flag-only: real mismatches
    # DOWNGRADE ready → needs_clarify; it never rewrites geometry. Fail-soft (any
    # error → no mismatches → the extraction stays ready).
    if qa_enabled() and not bool((ir_dict.get("metadata") or {}).get("vision_degraded")):
        try:
            qa_items = await qa_reverify(
                vision_images or image_path,
                ir_dict,
                ocr_text,
                genius_url=genius_url,
                model=model,
            )
        except Exception:  # noqa: BLE001 — QA never breaks the pipeline
            qa_items = []
        if qa_items:
            ir_dict = _merge_notes(ir_dict, qa_items)
            ir_dict.setdefault("metadata", {})
            if isinstance(ir_dict["metadata"], dict):
                ir_dict["metadata"]["qa_reverify"] = {"consistent": False, "count": len(qa_items)}
            return parse_sketch_ir(ir_dict)  # non-empty clarify → ok=False
        ir_dict.setdefault("metadata", {})
        if isinstance(ir_dict["metadata"], dict):
            ir_dict["metadata"]["qa_reverify"] = {"consistent": True, "count": 0}

    ir_dict = _merge_notes(ir_dict, soft_notes)
    return parse_sketch_ir(ir_dict)


import re as _re

# Bare dimension numbers on JA technical drawings frequently carry no "mm" suffix
# (e.g. "272", "200"). The strict OCR parser ignores these unless there are no
# other dims; harvest them here (fallback only) so a complex plate reads as a
# plate outline, not a lone hole-diameter disk. Excludes date/phone/qty context.
_BARE_NUM = _re.compile(r"(?<![\d.\-])(\d{2,4}(?:\.\d+)?)(?![\d.])")
_NOISE_LINE = _re.compile(
    r"(年|月|日|時|分|TEL|FAX|No\.?|〒|\d{3}-\d{4}|数量|個|枚|見積|注文|株式会社|有限会社)",
    _re.IGNORECASE,
)


def _harvest_plate_dims(text: str) -> list[float]:
    """Two largest plausible outline dimensions from bare numbers on the drawing."""
    vals: set[float] = set()
    for line in (text or "").splitlines():
        if _NOISE_LINE.search(line):
            continue
        for m in _BARE_NUM.finditer(line):
            try:
                v = float(m.group(1))
            except ValueError:
                continue
            if 10.0 <= v <= 3000.0:
                vals.add(v)
    return sorted(vals, reverse=True)


def _stamp_complexity_clarify(ir: dict[str, Any], text: str) -> dict[str, Any]:
    """When OCR shows more holes/features than the simple fallback can represent,
    force operator review instead of shipping an under-modeled part.
    """
    expected = _expected_feature_count(text)
    produced = len(ir.get("features") or []) + sum(
        1 for e in ir.get("entities") or [] if e.get("kind") == "circle"
    )
    if expected >= 2 and produced + 1 < expected:
        clarify = list(ir.get("clarify") or [])
        if not any(isinstance(c, dict) and c.get("code") == "complex_drawing" for c in clarify):
            clarify.append(
                {
                    "code": "complex_drawing",
                    "message_en": (
                        f"Drawing calls out ~{expected} holes/features but automatic reading "
                        f"produced only {produced}. Review and complete the geometry before generating."
                    ),
                    "message_ja": (
                        f"図面には約{expected}個の穴/特徴の指示がありますが、自動読取では{produced}個"
                        "のみでした。生成前に形状を確認・補完してください。"
                    ),
                }
            )
        ir["clarify"] = clarify
    return ir


def _fallback_ir_from_ocr(ingest_payload: dict[str, Any]) -> dict[str, Any] | None:
    """Best-effort OCR-only fallback when the vision endpoint is text-only.

    It keeps uploads useful on appliance configurations where the genius mmproj
    is not currently mounted. OCR still owns numeric labels; topology is marked
    degraded and intentionally limited to common plates/disks. Complex drawings
    (multi-hole callouts beyond what the fallback can model) are stamped with a
    clarify item so the pipeline routes to operator review, never ships wrong CAD.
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

    # If OCR only found diameters (common when a plate's outline dims are printed
    # as bare numbers), harvest the outline from bare numbers so we build a plate
    # with holes for review — not a disk mistaken for the whole part.
    if len(linears) < 2 and diameters:
        harvested = [v for v in _harvest_plate_dims(text) if v not in thicknesses]
        for v in harvested:
            if v not in linears:
                linears.append(v)
        linears = sorted(set(linears), reverse=True)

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
        return _stamp_complexity_clarify(ir, text)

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
        return _stamp_complexity_clarify(ir, text)

    if linears:
        width = linears[0]
        height = max(width / 2, 1.0)
        ir = {
            "units": units,
            "view": "front",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
            "dimensions": [{"type": "linear", "id": "ocr_w", "value": width, "target": "plate.w"}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": thicknesses[0]}] if thicknesses else [],
            "metadata": {"ocr_text": text[:4000], "hybrid": True, "vision_degraded": True},
        }
        return _stamp_complexity_clarify(ir, text)
    return None


def _fallback_clarify_stub(
    ingest_payload: dict[str, Any], vision_errors: list[str]
) -> dict[str, Any] | None:
    """Last-resort operator review IR when vision fails and OCR cannot infer topology."""
    chunks = ingest_payload.get("chunks") or []
    text = "\n".join(str(c.get("content") or "") for c in chunks)
    if not text.strip():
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
