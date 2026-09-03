"""ERNIE 4.5 VL vision adapter — SketchIR via OpenAI-compatible vLLM (eval window).

Use when FACTORY_VISION_BACKEND=ernie and vLLM serves
baidu/ERNIE-4.5-VL-28B-A3B-Thinking on a spare port (default :8007).
Mutually exclusive with llm-genius on 48GB — start via ops/ws-gpu-ernie-window.sh.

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

DEFAULT_ERNIE_URL = os.environ.get("FACTORY_ERNIE_VL_URL", "http://127.0.0.1:8007/v1")
DEFAULT_ERNIE_MODEL = os.environ.get("FACTORY_ERNIE_VL_MODEL", "baidu/ERNIE-4.5-VL-28B-A3B-Thinking")
TIMEOUT_S = float(os.environ.get("FACTORY_ERNIE_VL_TIMEOUT", "300"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_ERNIE_VL_MAX_TOKENS", "8192"))
# Thinking model: keep reasoning ON for hard JA dimension reads; JSON still required in content.
_THINKING_ON = os.environ.get("FACTORY_ERNIE_VL_THINKING", "1") == "1"


async def extract_sketch_ir_ernie(
    image_path: Path | list[Path],
    *,
    ernie_url: str | None = None,
    model: str | None = None,
) -> ValidationResult:
    """Call on-prem ERNIE 4.5 VL (vLLM) for SketchIR JSON."""
    url = (ernie_url or DEFAULT_ERNIE_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_ERNIE_MODEL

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
    if _THINKING_ON:
        payload["chat_template_kwargs"] = {"enable_thinking": True}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500] if exc.response is not None else str(exc)
        return ValidationResult(ok=False, errors=[f"ernie_vision_failed: {exc.response.status_code} {detail}"])
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"ernie_vision_failed: {exc}"])

    choice = body["choices"][0]
    finish_reason = choice.get("finish_reason")
    content = _extract_assistant_text(choice.get("message", {}))

    try:
        if not content:
            return ValidationResult(ok=False, errors=["ernie_vision_parse_failed: empty model response"])
        data = _normalize_vision_ir(
            parse_model_json_recorded(
                content, lane="ernie", model=model_name, url=url, finish_reason=finish_reason,
            )
        )
    except Exception as exc:  # noqa: BLE001
        if finish_reason == "length":
            return ValidationResult(
                ok=False,
                errors=["ernie_vision_truncated: model exceeded token budget before emitting JSON"],
            )
        return ValidationResult(ok=False, errors=[f"ernie_vision_parse_failed: {exc}"])

    parsed = parse_sketch_ir(data)
    if parsed.ir is not None:
        meta = parsed.ir.metadata or {}
        if isinstance(meta, dict):
            meta["vision_backend"] = "ernie-4.5-vl-thinking"
        parsed.ir.metadata = meta  # type: ignore[assignment]
    return parsed
