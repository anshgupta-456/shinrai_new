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
    parse_model_json_recorded,
    _stability_kwargs,
    _thinking_kwargs,
    resolve_vision_model,
    resolve_vision_url,
)

_PASS_MAX_TOKENS = int(os.environ.get("FACTORY_EUD_PASS_MAX_TOKENS", "2048"))
_OCR_MAX = int(os.environ.get("FACTORY_EUD_OCR_MAX_CHARS", "8000"))


def factory_eud_multipass_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_EUD_MULTIPASS", default=False)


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


_SYS_SHARED = (
    "You are a mechanical-drawing engineer reading an engineering drawing. "
    "Answer ONLY the question asked at the end of this message, about the drawing "
    "pages above. Output a single JSON object and nothing else — no prose, no markdown "
    "fence. Never invent a number that is not written on the drawing; when something is "
    "unreadable or absent, say so with a low confidence rather than guessing."
)
"""IDENTICAL for every pass, by design.

The four passes used to carry four different system prompts AND put their varying
instruction BEFORE the images, so the prompt diverged at token 0 and every pass
re-encoded and re-prefilled the same pages: 4x the vision prefill per document with
no prefix-cache reuse available to it at all.

The shared system plus images-first ordering makes the whole expensive prefix —
system + every page image — byte-identical across the four calls, which is the
precondition for llama.cpp `--cache-reuse` to serve passes 2-4 from cache. The part
that differs is the short instruction at the very end, where it costs nothing.
"""


def build_pass_parts(
    image_urls: list[str], instruction: str, labels: list[str] | None = None
) -> list[dict[str, Any]]:
    """User-message parts for one pass: pages FIRST, the pass instruction LAST.

    Split out as a pure function because the property that matters here is not
    visible in any response — it is that the PREFIX of this list is identical from
    one pass to the next. That is exactly the kind of thing a well-meaning edit
    reverts (moving the instruction back to the top reads more natural), so it is
    asserted in tests rather than left to review.

    ``labels`` (one per image, from ``view_crops.image_labels``) lets a per-view crop
    announce itself; absent, every image is a numbered page as before. The labels are
    a function of the image list alone, so the prefix stays identical across passes.
    """
    parts: list[dict[str, Any]] = []
    names = (
        list(labels)
        if labels is not None and len(labels) == len(image_urls)
        else [f"Drawing page {i}" for i in range(1, len(image_urls) + 1)]
    )
    for name, url in zip(names, image_urls):
        parts.append({"type": "text", "text": name})
        parts.append({"type": "image_url", "image_url": {"url": url}})
    parts.append({"type": "text", "text": instruction})
    return parts


async def _pass(
    client: httpx.AsyncClient, url: str, model: str, *,
    instruction: str, image_urls: list[str], max_tokens: int = _PASS_MAX_TOKENS,
    pass_name: str = "",
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """One focused VLM call → parsed JSON (or {} on any failure).

    ``pass_name`` exists so the recorded raw answer can say WHICH of the four passes it
    belongs to — inside this function nothing else does.
    """
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SYS_SHARED},
            {"role": "user", "content": build_pass_parts(image_urls, instruction, labels=labels)},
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
        choice = body["choices"][0]
        content = _extract_assistant_text(choice.get("message", {}))
        data = parse_model_json_recorded(
            content, lane="eud_multipass", model=model, url=url,
            finish_reason=choice.get("finish_reason"), pass_name=pass_name or None,
            pages=len(image_urls),
        )
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — fail-soft; the piece is just empty
        return {}


# The four pass instructions. They are appended AFTER the images (see
# build_pass_parts), so the role sentence each used to open with now lives once in
# _SYS_SHARED instead of four times in four diverging system prompts.
_ASK_VIEWS = (
    "Identify ONLY the "
    "document type and the engineering views. Do NOT read dimensions yet. Output JSON: "
    '{"document_type": "...", "units": "mm|in|unknown", "views": [{"kind": "front|top|'
    'side|section|detail|isometric|dimension_sheet|unknown", "page": 1, "role": '
    '"primary_profile|auxiliary|dimensions|title_block", "description": "...", '
    '"confidence": 0.0}]}. JSON only.'
)
_ASK_GEOMETRY = (
    "Using the views identified below, describe "
    "the PART FAMILY and the geometry TOPOLOGY only — shapes and how they relate, NOT "
    "measurements. Holes are entities with role 'hole'. Output JSON: {\"part_family\": "
    '"plate|bracket|shaft|disk|flange|sheet_metal_bend|unknown", "geometry": '
    '{"part_family": "...", "primary_view": "front|top|side|unknown", "profile_summary": '
    '"...", "entities": [{"id": "plate", "kind": "rect|circle|polygon|hole", "role": '
    '"profile|hole|cutout|reference", "confidence": 0.0}], "relationships": ["..."]}}. '
    "JSON only."
)
_ASK_DIMS = (
    "Read EVERY printed dimension on the drawing "
    "and ATTACH each to an entity/feature id from the topology below. Use the OCR text as "
    "the authority for the NUMBERS. Mark source printed vs handwritten. Never invent a "
    "number that is not written. Output JSON: {\"dimensions\": [{\"raw\": \"Ø10\", "
    '"kind": "linear|diameter|radius|thickness|angle|chamfer", "value": 10, "target": '
    '"h1", "source": "printed|handwritten", "confidence": 0.0}]}. JSON only.'
)
_ASK_HAND = (
    "Read ONLY the handwritten/pen marks, "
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

    # Encode each page ONCE for the whole document. This happened inside every pass,
    # so a 4-page drawing was read off disk and base64-encoded sixteen times.
    image_urls = [_image_to_data_url(pth) for pth in images]
    # §5.2: only when a per-view crop is among the images does a label list travel with
    # the passes; plain pages keep the numbered default, byte-identical to before.
    from view_crops import count_view_crops, image_labels

    pass_kw: dict[str, Any] = (
        {"labels": image_labels(images)} if count_view_crops(images) else {}
    )

    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        views = await _pass(client, url, model_name, image_urls=image_urls, **pass_kw,
                            instruction=f"{_ASK_VIEWS}{ref_ctx}", pass_name="views")
        topo_ctx = (
            f"Views identified: {views.get('views')}\n"
            f"Document type: {views.get('document_type')}{ref_ctx}"
        )
        geometry = await _pass(client, url, model_name, image_urls=image_urls, **pass_kw,
                               instruction=f"{_ASK_GEOMETRY}\n{topo_ctx}", pass_name="geometry")
        topo = geometry.get("geometry") or {}
        entity_ids = [
            str(e.get("id"))
            for e in (topo.get("entities") or [])
            if isinstance(e, dict) and e.get("id")
        ]
        dim_ctx = (
            f"Topology (attach dimensions to these ids): {topo.get('entities')}\n"
            f"## OCR extracted text (authoritative for numbers):\n{ocr}"
        )
        dims = await _pass(client, url, model_name, image_urls=image_urls, **pass_kw,
                           instruction=f"{_ASK_DIMS}\n{dim_ctx}", pass_name="dimensions")
        # Pass 4 ran BLIND: no OCR text and no topology, while being asked to separate
        # pen from print. "Printed vs handwritten" is a CONTRAST and it was handed only
        # one side of it — the OCR IS the list of what is printed, so anything on the
        # page absent from it is the pen. Withholding that made the hardest pass the
        # least informed one.
        hand_ctx = (
            f"Entity ids from the topology (use as `target` when a pen mark refers to "
            f"one): {entity_ids}\n"
            f"## PRINTED text already extracted by OCR — anything on the page that is "
            f"NOT here is handwritten. Do not repeat these as handwritten notes:\n{ocr}"
        )
        hand = await _pass(client, url, model_name, image_urls=image_urls, **pass_kw,
                           instruction=f"{_ASK_HAND}\n{hand_ctx}", pass_name="handwriting")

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
