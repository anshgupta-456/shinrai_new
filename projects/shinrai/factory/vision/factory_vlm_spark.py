"""Factory VLM ↔ Spark residency gate (H200 factory-vlm alias).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Spark Phase-3 ``/v1/generate`` is text-only. Multimodal SketchIR still uses the
Spark-*managed* OpenAI chat surface on the resident engine (typically :8083),
selected by ``FACTORY_QWEN9B_VL_URL``. This module:

1. Ensures alias ``factory-vlm`` is READY via Spark gateway auth (Bearer token).
2. Supplies Authorization headers for the OpenAI VLM call when a token is set.
3. Rejects Genius / Gemma model ids so a mis-pointed URL cannot silently "pass".

Does not invent NVML telemetry or bypass Spark identity.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx

SPARK_ALIAS = "factory-vlm"
# Cold promote of factory-vlm can take well over 2 minutes under GPU contention;
# role-bind budgets vision at 900s. The ensure path must outlive a real load.
DEFAULT_ENSURE_TIMEOUT_S = float(os.environ.get("FACTORY_VLM_ENSURE_TIMEOUT", "600"))
APPROVED_MODELS = frozenset(
    {
        "qwen35-9b-vision",
        "factory-vlm",
        "qwen3.5-9b-vision",
    }
)
FORBIDDEN_MODELS = frozenset(
    {
        "shinrai-genius",
        "gemma-4-26b",
        "gemma4",
        "genius",
    }
)


def spark_base_url() -> str:
    return (
        os.environ.get("FACTORY_SPARK_URL")
        or os.environ.get("SHINRAI_SPARK_URL")
        or ""
    ).strip().rstrip("/")


def spark_managed_openai_url(base_url: str | None = None) -> bool:
    """True when the OpenAI VLM URL is the Spark engine port (:8083), not a sidecar."""
    base = (base_url or os.environ.get("FACTORY_QWEN9B_VL_URL", "")).strip().lower()
    return ":8083" in base


def spark_token() -> str:
    return (
        os.environ.get("SHINRAI_SPARK_TOKEN")
        or os.environ.get("FACTORY_SPARK_TOKEN")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("SHINRAI_GENIUS_API_KEY")
        or ""
    ).strip()


def openai_auth_headers() -> dict[str, str]:
    token = spark_token()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def no_genius_fallback() -> bool:
    raw = os.environ.get("FACTORY_VLM_NO_GENIUS_FALLBACK", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def assert_approved_model(model_name: str) -> str | None:
    """Return an error string if model_name is forbidden / not approved."""
    name = (model_name or "").strip()
    low = name.lower()
    if not name:
        return "factory_vlm_model_missing"
    if low in FORBIDDEN_MODELS or "gemma" in low or "genius" in low:
        return f"factory_vlm_refuses_genius_model:{name}"
    if low not in APPROVED_MODELS and "qwen" not in low:
        return f"factory_vlm_unapproved_model:{name}"
    return None


def assert_response_model(body: dict[str, Any], requested: str) -> str | None:
    """Fail closed if the engine reports a Genius/Gemma id."""
    reported = str(body.get("model") or "").strip()
    if not reported:
        return None  # some llama.cpp builds omit model on chat response
    err = assert_approved_model(reported)
    if err:
        return err
    # Also reject if we asked for qwen but got an unrelated id that looks like genius.
    if "genius" in reported.lower() or "gemma" in reported.lower():
        return f"factory_vlm_response_model_mismatch:requested={requested}:got={reported}"
    return None


async def ensure_factory_vlm_ready(*, timeout_s: float | None = None) -> tuple[bool, str]:
    """Promote/verify Spark alias ``factory-vlm`` before OpenAI vision.

    Uses authenticated Spark ``GET /v1/status``. When the alias is bound but not
    ready, issues a short ``POST /v1/generate`` (text) so request-path residency
    runs ``ensure_alias_ready`` — then re-checks status.

    If ``FACTORY_SPARK_URL`` / ``SHINRAI_SPARK_URL`` is unset:
    * legacy non-Spark OpenAI URLs (e.g. :8009) → ``(True, "spark_ensure_skipped")``;
    * Spark engine port :8083 → ``(False, "spark_url_required...")`` — probing :8083
      alone cannot cold-promote an idle alias; that is the gateway's job.
    """
    ensure_timeout = DEFAULT_ENSURE_TIMEOUT_S if timeout_s is None else timeout_s
    base = spark_base_url()
    if not base:
        if spark_managed_openai_url():
            return False, "spark_url_required_for_factory_vlm"
        return True, "spark_ensure_skipped"

    token = spark_token()
    if not token:
        return False, "spark_token_missing"

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=ensure_timeout) as client:
            ready, detail = await _status_alias_ready(client, base, headers)
            if ready:
                return True, detail

            # Trigger request-path residency (ensure_alias_ready) without claiming vision.
            gen = await client.post(
                f"{base}/v1/generate",
                headers=headers,
                json={
                    "model": SPARK_ALIAS,
                    "prompt": "OK",
                    "max_tokens": 4,
                    "stream": True,
                },
            )
            if gen.status_code in (429, 503):
                # GPU/KV full — wait and retry; do not fail the factory job.
                for attempt in range(6):
                    await asyncio.sleep(min(8.0, 0.4 * (2**attempt)))
                    gen = await client.post(
                        f"{base}/v1/generate",
                        headers=headers,
                        json={
                            "model": SPARK_ALIAS,
                            "prompt": "OK",
                            "max_tokens": 4,
                            "stream": True,
                        },
                    )
                    if gen.status_code not in (429, 503):
                        break
            if gen.status_code >= 400:
                return False, f"spark_ensure_http_{gen.status_code}:{gen.text[:240]}"

            # Drain SSE briefly so the request completes and releases inflight.
            try:
                async for _ in gen.aiter_lines():
                    pass
            except Exception:  # noqa: BLE001 — drain best-effort
                pass

            ready2, detail2 = await _status_alias_ready(client, base, headers)
            if ready2:
                return True, detail2
            return False, detail2 or "factory_vlm_not_ready"
    except httpx.HTTPError as exc:
        return False, f"spark_unreachable:{exc}"


async def _status_alias_ready(
    client: httpx.AsyncClient,
    base: str,
    headers: dict[str, str],
) -> tuple[bool, str]:
    resp = await client.get(f"{base}/v1/status", headers=headers)
    if resp.status_code >= 400:
        return False, f"spark_status_http_{resp.status_code}"
    try:
        doc = resp.json()
    except json.JSONDecodeError:
        return False, "spark_status_bad_json"

    aliases = doc.get("aliases") or []
    models = {str(m.get("digest")): m for m in (doc.get("models") or []) if isinstance(m, dict)}
    bound = None
    for row in aliases:
        if not isinstance(row, dict):
            continue
        if str(row.get("alias")) == SPARK_ALIAS:
            bound = row
            break
    if bound is None or not bound.get("bound"):
        return False, "factory_vlm_alias_unbound"

    digest = str(bound.get("digest") or "")
    rec = models.get(digest) or {}
    state = str(rec.get("state") or "").lower()
    ready = bool(rec.get("ready")) or state in {"ready", "serving", "device_ready"}
    if ready:
        return True, f"factory_vlm_ready:{state or 'ready'}"
    return False, f"factory_vlm_state:{state or 'unknown'}"
