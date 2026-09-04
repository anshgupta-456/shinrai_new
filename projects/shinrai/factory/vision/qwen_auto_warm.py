"""Ensure Factory Qwen VLM (:8009) is warm via the laptop warm agent.

When Pipeline A misses its confidence gate, Factory needs Qwen. The laptop
agent (ops/shinrai-qwen-warm-agent.ps1 on :8098) SSHes to the H200 and starts
ops/h200-start-qwen9b-8009.sh, then waits for the tunnel.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

DEFAULT_WARM_URL = os.environ.get(
    "FACTORY_QWEN_AUTO_WARM_URL", "http://host.docker.internal:8098"
).rstrip("/")
AUTO_WARM = os.environ.get("FACTORY_QWEN_AUTO_WARM", "1").strip().lower() not in (
    "0",
    "off",
    "false",
    "no",
)
WARM_TIMEOUT_S = float(os.environ.get("FACTORY_QWEN_AUTO_WARM_TIMEOUT", "360"))
PROBE_TIMEOUT_S = float(os.environ.get("FACTORY_QWEN_PROBE_TIMEOUT", "5"))

_warm_lock = asyncio.Lock()
_last_warm: dict[str, Any] | None = None


def auto_warm_enabled() -> bool:
    return AUTO_WARM and bool(DEFAULT_WARM_URL)


def qwen_vl_base() -> str:
    return os.environ.get("FACTORY_QWEN9B_VL_URL", "").rstrip("/")


def spark_managed_vlm_url(base_url: str | None = None) -> bool:
    """True when VLM OpenAI URL is the Spark engine port (:8083).

    Presence of ``SHINRAI_SPARK_URL`` alone is NOT enough — Core always has a
    Spark gateway URL for embed/rerank, and that must not force the Factory VLM
    warm path onto a legacy :8009 sidecar.
    """
    base = (base_url or qwen_vl_base()).lower()
    return ":8083" in base


async def probe_qwen9b(base_url: str | None = None) -> bool:
    base = (base_url or qwen_vl_base()).rstrip("/")
    if not base:
        # Default laptop tunnel path when URL env was left empty intentionally.
        base = "http://host.docker.internal:8009/v1"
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


async def ensure_qwen9b_warm(*, reason: str = "factory_vlm") -> bool:
    """Return True when the Factory VLM is reachable and ready to serve.

    Spark-managed path (:8083 / alias factory-vlm): promote via Spark gateway
    ``ensure_factory_vlm_ready`` — probing :8083 alone cannot cold-start an
    idle-evicted alias. Legacy :8009 path still uses the laptop warm agent.
    """
    global _last_warm
    if spark_managed_vlm_url():
        try:
            from factory_vlm_spark import ensure_factory_vlm_ready

            ready, detail = await ensure_factory_vlm_ready()
            _last_warm = {"ok": ready, "detail": detail, "reason": reason, "path": "spark"}
            print(
                f"[factory] qwen spark-promote reason={reason} ready={ready} detail={detail}",
                flush=True,
            )
            return ready
        except Exception as exc:  # noqa: BLE001 — fail-soft
            _last_warm = {"ok": False, "error": str(exc), "reason": reason, "path": "spark"}
            print(f"[factory] qwen spark-promote failed: {exc}", flush=True)
            return False
    if await probe_qwen9b():
        return True
    if not auto_warm_enabled():
        return False

    async with _warm_lock:
        if await probe_qwen9b():
            return True
        url = f"{DEFAULT_WARM_URL}/warm"
        print(f"[factory] qwen auto-warm start reason={reason} via {url}", flush=True)
        try:
            async with httpx.AsyncClient(timeout=WARM_TIMEOUT_S) as client:
                resp = await client.post(url)
                try:
                    body = resp.json()
                except Exception:
                    body = {"ok": False, "detail": resp.text[:300]}
                _last_warm = {"status": resp.status_code, "body": body, "reason": reason}
                print(
                    f"[factory] qwen auto-warm done status={resp.status_code} "
                    f"body={body}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001 — fail-soft
            _last_warm = {"ok": False, "error": str(exc), "reason": reason}
            print(f"[factory] qwen auto-warm failed: {exc}", flush=True)
            return False

        # Tunnel / gpurun may finish a beat after the agent returns.
        for _ in range(10):
            if await probe_qwen9b():
                return True
            await asyncio.sleep(1.5)
        return await probe_qwen9b()


def last_warm_status() -> dict[str, Any] | None:
    return _last_warm
