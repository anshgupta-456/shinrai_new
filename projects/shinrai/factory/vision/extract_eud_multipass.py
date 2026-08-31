"""Multi-pass Engineering Understanding extraction (Phase 2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Instead of asking the VLM to emit the whole EUD in one shot, decompose the task into
focused passes — large VLMs reason much better one sub-task at a time:

    Pass 1  views + document type
    Pass 2  geometry / topology (part family, entities, relationships)   [sees pass 1]
    Pass 3  printed dimensions, each attached to an entity/feature        [sees pass 2 + OCR]
    Pass 4  handwritten instructions + annotations + revisions
    Pass 5  ASSEMBLE the EUD  — DETERMINISTIC (no VLM) for TRUST

Each pass is a small structured JSON call; the assembly is plain code (a VLM fuse would
just add a hallucination surface). Every field still obeys the TRUST law: OCR owns
printed numbers, the model owns topology/intent, and a missing value becomes an
ambiguity — never a fabricated number.

Gated by ``FACTORY_EUD_MULTIPASS=1``; falls back to the single-shot ``extract_eud``.
Fail-soft: any pass that errors contributes an empty piece, never a crash.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from eud import EngineeringUnderstandingDocument, parse_eud
from extract_sketch import (
    TIMEOUT_S,
    _as_image_paths,
    _extract_assistant_text,
    _image_to_data_url,
    _parse_json_content,
    _stability_kwargs,
    _thinking_kwargs,
    resolve_vision_model,
    resolve_vision_url,
)

_PASS_MAX_TOKENS = int(os.environ.get("FACTORY_EUD_PASS_MAX_TOKENS", "2048"))
_OCR_MAX = int(os.environ.get("FACTORY_EUD_OCR_MAX_CHARS", "8000"))


def factory_eud_multipass_enabled() -> bool:
    return os.environ.get("FACTORY_EUD_MULTIPASS", "0") == "1"


def assemble_feature_confidence(
    entities: list[Any],
) -> tuple[list[dict[str, Any]], float, str]:
    """Per-feature confidences, the document minimum, and how that minimum was reached.

    Pulled out of the assembly step because it was one inline expression carrying two
    fail-closed bugs and no way to test either:

        min(f["confidence"] for f in fc if f["confidence"])

    ``if f["confidence"]`` is falsy for **0.0**, so a feature the model itself scored
    zero — the strongest statement of doubt it can make — was excluded from the minimum
    it should have set. One unreadable feature beside good ones reported the good number.
    And ``e.get("confidence") or 0.0`` turned an OMITTED score into a claimed 0.0, so the
    trace could not tell "the model said zero" from "the model said nothing".

    Now: absent stays ``None`` (unknown) and floors the document at 0.0 without pretending
    to be a reading; 0.0 counts in the minimum like any other value.
    """
    fc: list[dict[str, Any]] = []
    for e in entities:
        if isinstance(e, dict) and e.get("id"):
            raw = e.get("confidence")
            fc.append({
                "feature": e.get("id"),
                "confidence": float(raw) if isinstance(raw, (int, float)) else None,
            })
    if not fc:
        return fc, 0.0, "no features scored"

    unknown = [f["feature"] for f in fc if f["confidence"] is None]
    known = [f["confidence"] for f in fc if f["confidence"] is not None]
    if unknown:
        return fc, 0.0, f"unknown confidence for {len(unknown)} feature(s): {', '.join(map(str, unknown[:5]))}"
    return fc, min(known), "min per-feature confidence self-reported by the vision model"


def _clip(t: str, n: int) -> str:
    t = (t or "").strip()
    return t if len(t) <= n else t[:n] + "\n…[truncated]"


async def _pass(
    client: httpx.AsyncClient, url: str, model: str, *,
    system: str, context: str, images: list[Path], max_tokens: int = _PASS_MAX_TOKENS,
) -> dict[str, Any]:
    """One focused VLM call → parsed JSON (or {} on any failure)."""
    parts: list[dict[str, Any]] = []
    if context.strip():
        parts.append({"type": "text", "text": context})
    for i, p in enumerate(images, 1):
        parts.append({"type": "text", "text": f"Drawing page {i}"})
        parts.append({"type": "image_url", "image_url": {"url": _image_to_data_url(p)}})
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": parts},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": max_tokens,
        **_thinking_kwargs(),
        **_stability_kwargs(),
    }
    try:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        body = resp.json()
        content = _extract_assistant_text(body["choices"][0].get("message", {}))
        data = _parse_json_content(content)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — fail-soft; the piece is just empty
        return {}


_SYS_VIEWS = (
    "You are a mechanical-drawing engineer. Look at the drawing and identify ONLY the "
    "document type and the engineering views. Do NOT read dimensions yet. Output JSON: "
    '{"document_type": "...", "units": "mm|in|unknown", "views": [{"kind": "front|top|'
    'side|section|detail|isometric|dimension_sheet|unknown", "page": 1, "role": '
    '"primary_profile|auxiliary|dimensions|title_block", "description": "...", '
    '"confidence": 0.0}]}. JSON only.'
)
_SYS_GEOMETRY = (
    "You are a mechanical-drawing engineer. Using the views identified below, describe "
    "the PART FAMILY and the geometry TOPOLOGY only — shapes and how they relate, NOT "
    "measurements. Holes are entities with role 'hole'. Output JSON: {\"part_family\": "
    '"plate|bracket|shaft|disk|flange|sheet_metal_bend|unknown", "geometry": '
    '{"part_family": "...", "primary_view": "front|top|side|unknown", "profile_summary": '
    '"...", "entities": [{"id": "plate", "kind": "rect|circle|polygon|hole", "role": '
    '"profile|hole|cutout|reference", "confidence": 0.0}], "relationships": ["..."]}}. '
    "JSON only."
)
_SYS_DIMS = (
    "You are a mechanical-drawing engineer. Read EVERY printed dimension on the drawing "
    "and ATTACH each to an entity/feature id from the topology below. Use the OCR text as "
    "the authority for the NUMBERS. Mark source printed vs handwritten. Never invent a "
    "number that is not written. Output JSON: {\"dimensions\": [{\"raw\": \"Ø10\", "
    '"kind": "linear|diameter|radius|thickness|angle|chamfer", "value": 10, "target": '
    '"h1", "source": "printed|handwritten", "confidence": 0.0}]}. JSON only.'
)
_SYS_HAND = (
    "You are a mechanical-drawing engineer. Read ONLY the handwritten/pen marks, "
    "annotations, and revisions. Turn each pen instruction into a structured operation "
    "(modify_dimension, mirror, chamfer, drill, bend, deburr, finish, ignore_revision, "
    "note). Keep the raw text. Output JSON: {\"handwritten_notes\": [{\"raw\": \"...\", "
    '"operation": "...", "target": "...", "params": {}, "confidence": 0.0}], '
    '"annotations": [{"raw": "...", "kind": "note|material|finish|qty|tolerance", '
    '"confidence": 0.0}], "revision_notes": [{"raw": "...", "revision": "...", "change": '
    '"...", "confidence": 0.0}]}. JSON only.'
)


async def extract_eud_multipass(
    image_path: Path | list[Path],
    *,
    ocr_markdown: str = "",
    gbrain_context: str = "",
    previous_page_context: str = "",
    title_block: str = "",
    revision_notes: str = "",
    genius_url: str | None = None,
    model: str | None = None,
    backend: str | None = None,
) -> EngineeringUnderstandingDocument:
    url = resolve_vision_url(genius_url) + "/chat/completions"
    model_name = resolve_vision_model(model)
    images = _as_image_paths(image_path)
    ocr = _clip(ocr_markdown, _OCR_MAX)

    ref_ctx = ""
    if gbrain_context.strip():
        ref_ctx = f"\n## Retrieved reference (REFERENCE ONLY — not measurements):\n{_clip(gbrain_context, 3000)}"
    if previous_page_context.strip():
        ref_ctx += f"\n## Previous page understanding:\n{_clip(previous_page_context, 2500)}"

    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        views = await _pass(client, url, model_name, system=_SYS_VIEWS,
                            context=f"Identify views + document type.{ref_ctx}", images=images)
        topo_ctx = (
            f"Views identified: {views.get('views')}\n"
            f"Document type: {views.get('document_type')}{ref_ctx}"
        )
        geometry = await _pass(client, url, model_name, system=_SYS_GEOMETRY,
                              context=f"Describe part family + topology.\n{topo_ctx}", images=images)
        topo = geometry.get("geometry") or {}
        dim_ctx = (
            f"Topology (attach dimensions to these ids): {topo.get('entities')}\n"
            f"## OCR extracted text (authoritative for numbers):\n{ocr}"
        )
        dims = await _pass(client, url, model_name, system=_SYS_DIMS,
                          context=f"Read + attach printed dimensions.\n{dim_ctx}", images=images)
        hand = await _pass(client, url, model_name, system=_SYS_HAND,
                          context="Read handwritten instructions, annotations, revisions.", images=images)

    # Pass 5 — DETERMINISTIC assembly (no VLM; TRUST-safe).
    assembled: dict[str, Any] = {
        "document_type": views.get("document_type") or "unknown",
        "units": views.get("units") or "mm",
        "views": views.get("views") or [],
        "part_family": geometry.get("part_family") or topo.get("part_family") or "unknown",
        "geometry": topo,
        "dimensions": dims.get("dimensions") or [],
        "handwritten_notes": hand.get("handwritten_notes") or [],
        "annotations": hand.get("annotations") or [],
        "revision_notes": hand.get("revision_notes") or [],
    }
    # Per-feature confidence from the entities the geometry pass proposed.
    fc, doc_conf, basis = assemble_feature_confidence(topo.get("entities") or [])
    assembled["feature_confidence"] = fc
    if fc:
        assembled["confidence"] = doc_conf
        assembled["confidence_basis"] = basis
    # If nothing came back at all, record an honest ambiguity.
    if not assembled["views"] and not (topo.get("entities")):
        assembled["ambiguities"] = [{
            "code": "multipass_empty",
            "message_en": "The staged understanding passes returned no structure.",
            "message_ja": "段階的理解パスから構造が返されませんでした。",
        }]

    eud = parse_eud(assembled)
    from eng_annotations import enrich_eud_from_ocr  # deterministic material/tol/intent from OCR
    enrich_eud_from_ocr(eud, ocr_markdown)
    eud.sources_used = {
        "images": len(images), "ocr_chars": len(ocr.strip()),
        "gbrain_chars": len((gbrain_context or "").strip()),
        "backend": (backend or "").strip().lower(), "model": model_name,
        "mode": "multipass", "passes": 4,
    }
    return eud
