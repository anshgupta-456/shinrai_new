"""AgiBot Genie Sim eval vision adapter — SketchIR via OpenAI-compatible VLM.

Genie Sim (https://github.com/AgibotTech/genie_sim) is AgiBot's embodied-AI sim +
benchmark platform (spatial understanding, VLM auto-eval). It does not ship a single
blueprint→CAD model; the C-lane eval uses the same VLM family as AgiBot GO-1
(InternVL 2.5) served on-prem for spatial/manufacturing sketch reads.

Use when FACTORY_VISION_BACKEND=genie and vLLM serves the VLM on :8008 (default).
Mutually exclusive with llm-genius on 48GB — start via ops/ws-gpu-genie-window.sh.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from extract_sketch import (
    SYSTEM_PROMPT,
    USER_PROMPT,
    _as_image_paths,
    _extract_assistant_text,
    _normalize_vision_ir,
    _parse_json_content,
    parse_model_json_recorded,
    _stability_kwargs,
    _vision_content,
)
from factory_kernel.ir import ValidationResult, parse_sketch_ir

DEFAULT_GENIE_URL = os.environ.get("FACTORY_GENIE_VL_URL", "http://127.0.0.1:8008/v1")
DEFAULT_GENIE_MODEL = os.environ.get(
    "FACTORY_GENIE_VL_MODEL", "/mnt/e/models/genie/InternVL2_5-8B-AWQ"
)
TIMEOUT_S = float(os.environ.get("FACTORY_GENIE_VL_TIMEOUT", "240"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_GENIE_VL_MAX_TOKENS", "4096"))


def _context_length_error(exc: httpx.HTTPStatusError) -> bool:
    if exc.response is None:
        return False
    body = exc.response.text or ""
    return exc.response.status_code == 400 and "maximum context length" in body


async def extract_sketch_ir_genie(
    image_path: Path | list[Path],
    *,
    genie_url: str | None = None,
    model: str | None = None,
) -> ValidationResult:
    """Call on-prem Genie-lane VLM (InternVL2.5-class) for SketchIR JSON."""
    paths = _as_image_paths(image_path)
    url = (genie_url or DEFAULT_GENIE_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_GENIE_MODEL

    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _vision_content(USER_PROMPT, image_path)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        **_stability_kwargs(),
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPStatusError as exc:
        if len(paths) > 1 and _context_length_error(exc):
            # Multi-page quote forms: cover letter is page 1, geometry is usually later.
            for candidate in reversed(paths):
                retry = await extract_sketch_ir_genie(
                    candidate, genie_url=genie_url, model=model
                )
                if retry.ok or not any("maximum context length" in e for e in retry.errors):
                    if not retry.ok:
                        retry.errors.insert(
                            0,
                            "genie_vision_multi_page_fallback: retried single drawing page",
                        )
                    return retry
        detail = exc.response.text[:500] if exc.response is not None else str(exc)
        return ValidationResult(
            ok=False,
            errors=[f"genie_vision_failed: {exc.response.status_code} {detail}"],
        )
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"genie_vision_failed: {exc}"])

    choice = body["choices"][0]
    finish_reason = choice.get("finish_reason")
    content = _extract_assistant_text(choice.get("message", {}))

    try:
        if not content:
            return ValidationResult(ok=False, errors=["genie_vision_parse_failed: empty model response"])
        data = _normalize_vision_ir(
            parse_model_json_recorded(
                content, lane="genie", model=model_name, url=url,
                finish_reason=finish_reason, pages=len(paths),
            )
        )
    except Exception as exc:  # noqa: BLE001
        if finish_reason == "length":
            paths = _as_image_paths(image_path)
            if len(paths) > 1:
                for candidate in reversed(paths):
                    retry = await extract_sketch_ir_genie(
                        candidate, genie_url=genie_url, model=model
                    )
                    if retry.ok or not any("truncated" in e for e in retry.errors):
                        if not retry.ok:
                            retry.errors.insert(
                                0,
                                "genie_vision_single_page_fallback: retried one drawing page",
                            )
                        return retry
            return ValidationResult(
                ok=False,
                errors=["genie_vision_truncated: model exceeded token budget before emitting JSON"],
            )
        return ValidationResult(ok=False, errors=[f"genie_vision_parse_failed: {exc}"])

    parsed = parse_sketch_ir(data)
    if parsed.ir is not None:
        meta = parsed.ir.metadata or {}
        if isinstance(meta, dict):
            meta["vision_backend"] = "genie-sim-internvl2.5"
        parsed.ir.metadata = meta  # type: ignore[assignment]
    return parsed
