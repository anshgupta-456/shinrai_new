"""Multi-source Engineering Understanding extraction — Gemma 4 E4B Vision → EUD.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unlike ``extract_sketch`` (image → SketchIR in one shot), this stage feeds the VLM
EVERYTHING known about the drawing and asks it to first UNDERSTAND, producing an
Engineering Understanding Document (``eud.py``). The EUD is later converted to
SketchIR at the trust boundary — this module never emits geometry or CAD.

Sources fused into the prompt:
  - the original drawing image(s) / page renders
  - OCR markdown (printed text — the authority for printed numbers)
  - retrieved engineering context from GBrain (REFERENCE ONLY, untrusted)
  - previous-page understanding (multi-page fusion)
  - title-block text already parsed
  - revision-note text already parsed

Gated by the caller behind FACTORY_EUD=1; the existing extract_sketch path is
untouched and remains the default/fallback.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from factory_kernel.ir import ValidationResult

from eud import EngineeringUnderstandingDocument, parse_eud
from skill import load_skill

# Reuse the battle-tested helpers from the sketch adapter — same backends, same
# llama.cpp stability workarounds, same JSON salvage. No behavior forked.
from extract_sketch import (
    TIMEOUT_S,
    _as_image_paths,
    _extract_assistant_text,
    _image_to_data_url,
    _parse_json_content,
    parse_model_json_recorded,
    _stability_kwargs,
    _thinking_kwargs,
    resolve_vision_url,
    resolve_vision_model,
    vision_backend,
)

# EUD is richer than SketchIR → allow a larger budget, still env-tunable.
MAX_EUD_TOKENS = int(os.environ.get("FACTORY_EUD_MAX_TOKENS", "6144"))

# Context caps so a huge OCR dump can't blow the token budget before the images.
_OCR_MAX_CHARS = int(os.environ.get("FACTORY_EUD_OCR_MAX_CHARS", "8000"))
_GBRAIN_MAX_CHARS = int(os.environ.get("FACTORY_EUD_GBRAIN_MAX_CHARS", "4000"))
_PREV_MAX_CHARS = int(os.environ.get("FACTORY_EUD_PREV_MAX_CHARS", "3000"))
_TITLE_MAX_CHARS = int(os.environ.get("FACTORY_EUD_TITLE_MAX_CHARS", "1500"))
_REV_MAX_CHARS = int(os.environ.get("FACTORY_EUD_REV_MAX_CHARS", "1500"))

_EMBEDDED_SYSTEM_PROMPT = (
    "You are a mechanical-drawing engineer. Read the drawing and its supporting "
    "context and emit ONE Engineering Understanding Document (EUD) JSON object "
    "describing document type, views, part family, dimensions (marking printed vs "
    "handwritten), structured handwritten instructions, annotations, revision "
    "notes, manufacturing notes, title block, material, per-feature confidence, "
    "and ambiguities. Never invent numbers; never emit CAD or coordinates. "
    "Respond with the JSON object only."
)

SYSTEM_PROMPT = load_skill("engineering_understanding", _EMBEDDED_SYSTEM_PROMPT)

USER_TASK = (
    "Understand this engineering drawing using the drawing image(s) and the "
    "supporting context below, then produce the Engineering Understanding "
    "Document JSON."
)


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "\n…[truncated]"


def _context_blocks(
    *,
    ocr_markdown: str,
    gbrain_context: str,
    previous_page_context: str,
    title_block: str,
    revision_notes: str,
) -> list[dict[str, Any]]:
    """Assemble the text context parts, each clearly labelled and trust-scoped."""
    blocks: list[dict[str, Any]] = [{"type": "text", "text": USER_TASK}]

    def add(label: str, body: str, limit: int) -> None:
        body = _clip(body, limit)
        if body:
            blocks.append({"type": "text", "text": f"## {label}\n{body}"})

    # Printed text — the AUTHORITY for printed numbers. Say so explicitly.
    add(
        "OCR extracted text (printed — authoritative for printed numbers)",
        ocr_markdown,
        _OCR_MAX_CHARS,
    )
    # Retrieved reference — UNTRUSTED context, must not override the drawing.
    add(
        "Retrieved engineering reference context (REFERENCE ONLY — do not treat as "
        "measurements from this drawing)",
        gbrain_context,
        _GBRAIN_MAX_CHARS,
    )
    add("Previous page understanding (fuse into one part)", previous_page_context, _PREV_MAX_CHARS)
    add("Title block (already parsed)", title_block, _TITLE_MAX_CHARS)
    add("Revision notes (already parsed)", revision_notes, _REV_MAX_CHARS)
    return blocks


def _vision_content(
    image_path: Path | list[Path],
    *,
    ocr_markdown: str,
    gbrain_context: str,
    previous_page_context: str,
    title_block: str,
    revision_notes: str,
) -> list[dict[str, Any]]:
    parts = _context_blocks(
        ocr_markdown=ocr_markdown,
        gbrain_context=gbrain_context,
        previous_page_context=previous_page_context,
        title_block=title_block,
        revision_notes=revision_notes,
    )
    from view_crops import image_labels

    paths = _as_image_paths(image_path)
    for label, path in zip(image_labels(paths), paths):
        parts.append({"type": "text", "text": label})
        parts.append({"type": "image_url", "image_url": {"url": _image_to_data_url(path)}})
    parts.append({
        "type": "text",
        "text": "Produce the Engineering Understanding Document JSON now.",
    })
    return parts


async def extract_eud(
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
    """Call the on-prem VLM with multi-source context; return a parsed EUD.

    Fail-soft: any request/parse failure returns a zero-confidence EUD carrying an
    ambiguity, so the caller routes to clarify instead of crashing. This never
    raises and never returns geometry.
    """
    backend = (backend or vision_backend()).strip().lower()
    url = resolve_vision_url(genius_url) + "/chat/completions"
    model_name = resolve_vision_model(model)

    sources_used = {
        "images": len(_as_image_paths(image_path)),
        "ocr_chars": len((ocr_markdown or "").strip()),
        "gbrain_chars": len((gbrain_context or "").strip()),
        "previous_page_chars": len((previous_page_context or "").strip()),
        "title_block_chars": len((title_block or "").strip()),
        "revision_chars": len((revision_notes or "").strip()),
        "backend": backend,
        "model": model_name,
    }

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _vision_content(
                    image_path,
                    ocr_markdown=ocr_markdown,
                    gbrain_context=gbrain_context,
                    previous_page_context=previous_page_context,
                    title_block=title_block,
                    revision_notes=revision_notes,
                ),
            },
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_EUD_TOKENS,
        **_thinking_kwargs(),
        **_stability_kwargs(),
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:  # noqa: BLE001 — network/HTTP/JSON all one fate
        eud = parse_eud({
            "confidence": 0.0,
            "ambiguities": [{
                "code": "vision_request_failed",
                "message_en": f"Vision understanding call failed: {exc}",
                "message_ja": "ビジョン理解の呼び出しに失敗しました。",
            }],
        })
        eud.sources_used = sources_used
        return eud

    try:
        choice = body["choices"][0]
        finish_reason = choice.get("finish_reason")
        content = _extract_assistant_text(choice.get("message", {}))
        if not content:
            eud = parse_eud({
                "confidence": 0.0,
                "ambiguities": [{
                    "code": "vision_empty",
                    "message_en": "The model returned no understanding document.",
                    "message_ja": "理解ドキュメントが返されませんでした。",
                }],
            })
            eud.sources_used = {**sources_used, "finish_reason": finish_reason}
            return eud
        data = parse_model_json_recorded(
            content, lane="eud", model=model_name, url=url, finish_reason=finish_reason,
            pages=len(_as_image_paths(image_path)),
        )
    except Exception as exc:  # noqa: BLE001
        eud = parse_eud({
            "confidence": 0.0,
            "ambiguities": [{
                "code": "vision_parse_failed",
                "message_en": f"Could not parse the understanding document: {exc}",
                "message_ja": "理解ドキュメントを解析できませんでした。",
            }],
        })
        eud.sources_used = sources_used
        return eud

    eud = parse_eud(data)
    from eng_annotations import enrich_eud_from_ocr  # deterministic material/tol/intent from OCR
    enrich_eud_from_ocr(eud, ocr_markdown)
    eud.sources_used = sources_used
    return eud


def extract_eud_sync(image_path: Path | list[Path], **kwargs: Any) -> EngineeringUnderstandingDocument:
    """Sync wrapper for CLI / tests."""
    import asyncio

    return asyncio.run(extract_eud(image_path, **kwargs))


def factory_eud_enabled() -> bool:
    """Gate: route the vision stage through the EUD understand-first path.

    Default OFF — the proven ``extract_sketch_ir`` one-shot path stays the default
    until the EUD front-end is measured on the tier corpus.
    """
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_EUD", default=False)


async def extract_sketch_ir_via_eud(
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
) -> "ValidationResult":
    """EUD front-end to the deterministic pipeline: understand → EUD → SketchIR.

    Returns the SAME ``ValidationResult`` shape as ``extract_sketch_ir`` so the
    pipeline consumes it identically. Fail-soft by construction: a failed
    understanding becomes a zero-confidence EUD that converts to a needs-clarify
    SketchIR — never a crash and never fabricated geometry. The EUD never crosses
    the trust boundary as-is; ``eud_to_sketchir_dict`` is the boundary and
    ``parse_sketch_ir``/``verify.py`` downstream remain the authority.
    """
    # Lazy imports keep this module usable standalone (CLI) without the kernel.
    from factory_kernel.ir import parse_sketch_ir
    from eud_to_sketchir import eud_to_sketchir_dict
    from extract_eud_multipass import extract_eud_multipass, factory_eud_multipass_enabled

    understand = extract_eud_multipass if factory_eud_multipass_enabled() else extract_eud
    eud = await understand(
        image_path,
        ocr_markdown=ocr_markdown,
        gbrain_context=gbrain_context,
        previous_page_context=previous_page_context,
        title_block=title_block,
        revision_notes=revision_notes,
        genius_url=genius_url,
        model=model,
        backend=backend,
    )
    return parse_sketch_ir(eud_to_sketchir_dict(eud, ocr_markdown))


def _read_optional(path: str | None) -> str:
    if not path:
        return ""
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.is_file() else ""


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Extract an Engineering Understanding Document from a drawing.")
    ap.add_argument("image", nargs="+", help="drawing image path(s) / page renders")
    ap.add_argument("--ocr", help="path to OCR markdown text file")
    ap.add_argument("--gbrain", help="path to retrieved engineering context file")
    ap.add_argument("--prev", help="path to previous-page understanding file")
    ap.add_argument("--title", help="path to parsed title-block text file")
    ap.add_argument("--revision", help="path to parsed revision-notes text file")
    ap.add_argument("--backend", help="override FACTORY_VISION_BACKEND")
    ap.add_argument("--url", help="override FACTORY_GENIUS_URL")
    ap.add_argument("--model", help="override vision model name")
    args = ap.parse_args()

    result = extract_eud_sync(
        [Path(p) for p in args.image],
        ocr_markdown=_read_optional(args.ocr),
        gbrain_context=_read_optional(args.gbrain),
        previous_page_context=_read_optional(args.prev),
        title_block=_read_optional(args.title),
        revision_notes=_read_optional(args.revision),
        backend=args.backend,
        genius_url=args.url,
        model=args.model,
    )
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
