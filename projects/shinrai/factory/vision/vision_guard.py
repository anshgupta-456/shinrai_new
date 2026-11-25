"""The Factory does not build a part from a guess: no vision model, no job.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Every drawing is read by the vision model; the deterministic candidate (OCR + ink) is only the
other half of a comparison. With the model down, the pipeline used to log "VLM may fail-soft" and ship
the candidate alone -- a plausible 3D part (a wrong plate with stray holes, on a sheet it misread) that
nothing in the viewer marked as unread. A solid that looks right and is not is worse than no solid, so
a job that cannot reach the model is REFUSED, at upload (HTTP 503, so the operator is told at once)
and again inside the pipeline (the model can go away between the two).

``FACTORY_REQUIRE_VISION=0`` restores the old fail-soft behaviour for offline experiments.
"""
from __future__ import annotations

import os

import httpx

PROBE_TIMEOUT_S = float(os.environ.get("FACTORY_VISION_GUARD_TIMEOUT", "6"))


class VisionModelDown(RuntimeError):
    """The vision model the Factory reads drawings with did not answer."""


def vision_required() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_REQUIRE_VISION", default=True)


async def vision_down_reason() -> str | None:
    """Why the configured vision model cannot be used, or ``None`` when it answers (or is not required)."""
    if not vision_required():
        return None
    from extract_sketch import resolve_vision_url, vision_backend

    backend = vision_backend()
    base = (resolve_vision_url() or "").rstrip("/")
    if not base:
        return f"no endpoint is configured for the '{backend}' vision model"
    headers: dict[str, str] = {}
    try:
        from factory_vlm_spark import openai_auth_headers

        headers = openai_auth_headers() or {}
    except Exception:  # noqa: BLE001 -- no auth helper: probe without
        headers = {}
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_S) as client:
            resp = await client.get(f"{base}/models", headers=headers)
    except Exception as exc:  # noqa: BLE001
        return f"the '{backend}' vision model at {base} did not answer ({type(exc).__name__})"
    if resp.status_code >= 400:
        return f"the '{backend}' vision model at {base} answered HTTP {resp.status_code}"
    return None


async def require_vision() -> None:
    """Raise `VisionModelDown` unless the vision model answers."""
    reason = await vision_down_reason()
    if reason:
        raise VisionModelDown(f"vision_model_down: {reason}. No part is built without it; start the model and upload again.")
