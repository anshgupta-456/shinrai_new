"""Ensure Factory Gemma 12B vision (:8005) is warm — COLD-OK auto-start.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unlike Gemma 26B (warm_required — never cold-started from Factory), the doc's
12B Factory vision model is an **optional** fast visual reader:

  * Default = COLD (saves VRAM next to the always-warm 26B genius).
  * When ``FACTORY_VISION_BACKEND=gemma12b`` (or model-pool first turn),
    Factory POSTs the laptop warm agent ``/warm-12b`` which starts the
    H200/WS sidecar on :8005 — same pattern as Qwen :8009.

Do NOT flip Spark ``warm12`` when ``max_llm_residents=1`` — that demotes genius.
This path uses a dedicated llama-server sidecar (see
``ops/h200-start-gemma12b-8005.sh`` / ``ops/ws-factory-vision-12b.sh``).
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

DEFAULT_WARM_URL = os.environ.get(
    "FACTORY_12B_AUTO_WARM_URL",
    os.environ.get("FACTORY_QWEN_AUTO_WARM_URL", "http://host.docker.internal:8098"),
).rstrip("/")
AUTO_WARM = os.environ.get("FACTORY_12B_AUTO_WARM", "1").strip().lower() not in (
    "0",
    "off",
    "false",
    "no",
)
WARM_TIMEOUT_S = float(os.environ.get("FACTORY_12B_AUTO_WARM_TIMEOUT", "360"))
PROBE_TIMEOUT_S = float(os.environ.get("FACTORY_12B_PROBE_TIMEOUT", "5"))
WARM_PATH = os.environ.get("FACTORY_12B_WARM_PATH", "/warm-12b").rstrip("/") or "/warm-12b"

_warm_lock = asyncio.Lock()
_last_warm: dict[str, Any] | None = None


def auto_warm_enabled() -> bool:
    return AUTO_WARM and bool(DEFAULT_WARM_URL)


def gemma12b_base() -> str:
    return (
        os.environ.get("FACTORY_12B_VISION_URL")
        or "http://host.docker.internal:8005/v1"
    ).rstrip("/")


def residency_policy() -> str:
    return "cold_ok_auto_warm"


async def probe_gemma12b(base_url: str | None = None) -> bool:
    base = (base_url or gemma12b_base()).rstrip("/")
    if not base:
        return False
    headers: dict[str, str] = {}
    token = (
        os.environ.get("SHINRAI_SPARK_TOKEN")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_S) as client:
            resp = await client.get(f"{base}/models", headers=headers or None)
            return resp.status_code < 400
    except Exception:
        return False


def probe_gemma12b_sync(base_url: str | None = None) -> bool:
    base = (base_url or gemma12b_base()).rstrip("/")
    if not base:
        return False
    headers: dict[str, str] = {}
    token = (
        os.environ.get("SHINRAI_SPARK_TOKEN")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=PROBE_TIMEOUT_S) as client:
            resp = client.get(f"{base}/models", headers=headers or None)
            return resp.status_code < 400
    except Exception:
        return False


async def ensure_gemma12b_warm(*, reason: str = "factory_12b_vlm") -> bool:
    """Return True when Gemma 12B :8005 is reachable (auto-warm if cold)."""
    global _last_warm
    if await probe_gemma12b():
        return True
    if not auto_warm_enabled():
        print(
            f"[factory] gemma12b cold and auto-warm disabled reason={reason}",
            flush=True,
        )
        return False

    async with _warm_lock:
        if await probe_gemma12b():
            return True
        url = f"{DEFAULT_WARM_URL}{WARM_PATH if WARM_PATH.startswith('/') else '/' + WARM_PATH}"
        print(f"[factory] gemma12b auto-warm start reason={reason} via {url}", flush=True)
        try:
            async with httpx.AsyncClient(timeout=WARM_TIMEOUT_S) as client:
                resp = await client.post(url)
                try:
                    body = resp.json()
                except Exception:
                    body = {"ok": False, "detail": resp.text[:300]}
                _last_warm = {"status": resp.status_code, "body": body, "reason": reason}
                print(
                    f"[factory] gemma12b auto-warm done status={resp.status_code} "
                    f"body={body}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001 — fail-soft
            _last_warm = {"ok": False, "error": str(exc), "reason": reason}
            print(f"[factory] gemma12b auto-warm failed: {exc}", flush=True)
            return False

        for _ in range(10):
            if await probe_gemma12b():
                return True
            await asyncio.sleep(1.5)
        return await probe_gemma12b()


def last_warm_status() -> dict[str, Any] | None:
    return _last_warm


def residency_health_payload(*, warm: bool | None = None) -> dict[str, Any]:
    return {
        "gemma12b_residency_policy": residency_policy(),
        "gemma12b_url": gemma12b_base(),
        "gemma12b_residency": (
            "warm" if warm is True else ("cold" if warm is False else "unknown")
        ),
        "gemma12b_auto_warm": AUTO_WARM,
    }
