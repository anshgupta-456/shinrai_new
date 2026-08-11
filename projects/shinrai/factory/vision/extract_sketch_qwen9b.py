"""Qwen3.5-9B vision fast tier — SketchIR via on-prem llama-server (:8009).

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
    _stability_kwargs,
    _vision_content,
)
from factory_kernel.ir import ValidationResult, parse_sketch_ir

DEFAULT_QWEN9B_URL = os.environ.get("FACTORY_QWEN9B_VL_URL", "")
DEFAULT_QWEN9B_MODEL = os.environ.get("FACTORY_QWEN9B_VL_MODEL", "qwen35-9b-vision")
TIMEOUT_S = float(os.environ.get("FACTORY_QWEN9B_VL_TIMEOUT", "240"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_QWEN9B_VL_MAX_TOKENS", "4096"))


async def extract_sketch_ir_qwen9b(
    image_path: Path | list[Path],
    *,
    qwen9b_url: str | None = None,
    model: str | None = None,
) -> ValidationResult:
    """Call Spark-managed Qwen3.5-9B vision (factory-vlm) for SketchIR JSON."""
    from factory_vlm_spark import (
        assert_approved_model,
        assert_response_model,
        ensure_factory_vlm_ready,
        openai_auth_headers,
    )

    base = (qwen9b_url or DEFAULT_QWEN9B_URL).rstrip("/")
    if not base:
        # Legacy auto-warm (:8009) only when Spark-managed URL is unset.
        try:
            from qwen_auto_warm import ensure_qwen9b_warm

            if await ensure_qwen9b_warm(reason="extract_sketch_qwen9b_empty_url"):
                base = "http://host.docker.internal:8009/v1"
        except Exception:  # noqa: BLE001
            base = ""
    if not base:
        return ValidationResult(
            ok=False,
            errors=["qwen9b_vision_unavailable: FACTORY_QWEN9B_VL_URL unset (optional sidecar off)"],
        )

    model_name = model or DEFAULT_QWEN9B_MODEL
    model_err = assert_approved_model(model_name)
    if model_err:
        return ValidationResult(ok=False, errors=[model_err])

    # Spark residency gate (alias factory-vlm) — controlled error if Spark down.
    ready, ready_detail = await ensure_factory_vlm_ready()
    if not ready:
        return ValidationResult(
            ok=False,
            errors=[f"factory_vlm_spark_unavailable: {ready_detail}"],
        )

    try:
        from qwen_auto_warm import ensure_qwen9b_warm, probe_qwen9b, spark_managed_vlm_url

        if not spark_managed_vlm_url(base) and not await probe_qwen9b(base):
            await ensure_qwen9b_warm(reason="extract_sketch_qwen9b")
    except Exception:  # noqa: BLE001 — never block extract on warm-agent errors
        pass
    url = base + "/chat/completions"

    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _vision_content(USER_PROMPT, image_path)},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
        **_stability_kwargs(),
    }

    headers = openai_auth_headers()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, headers=headers or None, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPStatusError as exc:
        paths = _as_image_paths(image_path)
        if len(paths) > 1:
            return await extract_sketch_ir_qwen9b(paths[0], qwen9b_url=qwen9b_url, model=model)
        detail = exc.response.text[:500] if exc.response is not None else str(exc)
        return ValidationResult(ok=False, errors=[f"qwen9b_vision_failed: {exc.response.status_code} {detail}"])
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"qwen9b_vision_failed: {exc}"])

    identity_err = assert_response_model(body if isinstance(body, dict) else {}, model_name)
    if identity_err:
        return ValidationResult(ok=False, errors=[identity_err])

    choice = body["choices"][0]
    finish_reason = choice.get("finish_reason")
    content = _extract_assistant_text(choice.get("message", {}))

    try:
        if not content:
            return ValidationResult(ok=False, errors=["qwen9b_vision_parse_failed: empty model response"])
        data = _normalize_vision_ir(_parse_json_content(content))
    except Exception as exc:  # noqa: BLE001
        if finish_reason == "length":
            return ValidationResult(
                ok=False,
                errors=["qwen9b_vision_truncated: token budget exhausted before JSON"],
            )
        return ValidationResult(ok=False, errors=[f"qwen9b_vision_parse_failed: {exc}"])

    return parse_sketch_ir(data)
