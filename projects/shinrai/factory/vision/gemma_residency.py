"""Gemma 26B residency policy for Factory.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Qwen9B (Factory VLM) may be COLD and auto-warmed on demand
(``qwen_auto_warm.ensure_qwen9b_warm``). Gemma 26B is different:

  * It is the product genius (Corporate / Education / Factory QA).
  * Cold-starting ~26B mid-upload costs minutes + VRAM and can take the
    product plane down — Factory must NOT trigger that.
  * Platform bring-up keeps it WARM (``ops/shinrai-h200-up.sh``,
    ``ops/ws-llm-switch.sh product``, Spark genius alias).

Policy: Gemma is WARM-REQUIRED. Factory only probes; if cold/unreachable it
fails soft with an honest signal. No ``/warm`` agent call for Gemma.
"""
from __future__ import annotations

import os
from typing import Any, Literal

import httpx

Residency = Literal["warm", "cold", "unreachable", "unconfigured"]

PROBE_TIMEOUT_S = float(os.environ.get("FACTORY_GEMMA_PROBE_TIMEOUT", "5"))
# Explicit opt-in only — default refuses cold-start (see module docstring).
ALLOW_COLD_START = os.environ.get("FACTORY_GEMMA_ALLOW_COLD_START", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)


def gemma_base_url() -> str:
    return (
        os.environ.get("FACTORY_GENIUS_URL")
        or os.environ.get("SHINRAI_GENIUS_URL")
        or "http://127.0.0.1:8003/v1"
    ).rstrip("/")


def residency_policy() -> str:
    """Human/ops label: always ``warm_required`` unless cold-start is forced on."""
    return "cold_start_allowed" if ALLOW_COLD_START else "warm_required"


async def probe_gemma(base_url: str | None = None) -> Residency:
    base = (base_url or gemma_base_url()).rstrip("/")
    if not base:
        return "unconfigured"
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
            if resp.status_code < 400:
                return "warm"
            return "cold"
    except Exception:
        return "unreachable"


def probe_gemma_sync(base_url: str | None = None) -> Residency:
    """Sync probe for FastAPI sync health handlers."""
    base = (base_url or gemma_base_url()).rstrip("/")
    if not base:
        return "unconfigured"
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
            if resp.status_code < 400:
                return "warm"
            return "cold"
    except Exception:
        return "unreachable"


async def ensure_gemma_warm(*, reason: str = "factory_gemma") -> bool:
    """Return True only when Gemma is already reachable.

    Unlike Qwen auto-warm, this never starts the model. Cold Genius must be
    brought up by platform ops — Factory waits or fails soft.
    """
    status = await probe_gemma()
    if status == "warm":
        return True
    print(
        f"[factory] gemma residency={status} policy={residency_policy()} "
        f"reason={reason} — not auto-starting (warm_required)",
        flush=True,
    )
    if ALLOW_COLD_START:
        # Escape hatch for lab boxes only — still no start agent wired; probe again.
        print(
            "[factory] FACTORY_GEMMA_ALLOW_COLD_START=1 but no Gemma warm agent exists; "
            "start genius via ops/shinrai-h200-up.sh or ws-llm-switch.sh product",
            flush=True,
        )
    return False


def residency_health_payload(status: Residency | None = None) -> dict[str, Any]:
    return {
        "gemma_residency_policy": residency_policy(),
        "gemma_url": gemma_base_url(),
        "gemma_residency": status or "unknown",
        "gemma_cold_start_allowed": ALLOW_COLD_START,
        "qwen_residency_policy": "cold_ok_auto_warm",
    }
