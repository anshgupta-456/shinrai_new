"""Fugu-style Factory Conductor — E4B Worker plans, small VLM extracts, 26B verifies.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

import httpx

WORKER_BACKENDS = ("qwen9b", "genie", "ernie")

DEFAULT_CONDUCTOR_URL = os.environ.get(
    "FACTORY_CONDUCTOR_URL", "http://127.0.0.1:8004/v1"
).rstrip("/")
DEFAULT_CONDUCTOR_MODEL = os.environ.get("FACTORY_CONDUCTOR_MODEL", "shinrai-fast")
CONDUCTOR_TIMEOUT = float(os.environ.get("FACTORY_CONDUCTOR_TIMEOUT", "12"))
# InternVL2.5-8B-AWQ is capped at 8192 by vLLM regardless of --max-model-len.
GENIE_CTX_BUDGET = int(os.environ.get("FACTORY_GENIE_MAX_LEN", "8192"))
QWEN9B_CTX_BUDGET = int(os.environ.get("FACTORY_QWEN9B_MAX_LEN", "65536"))


def _worker_ctx_budget(worker: str) -> int:
    if worker.strip().lower() == "qwen9b":
        return QWEN9B_CTX_BUDGET
    return GENIE_CTX_BUDGET


def _cap_vision_pages(max_pages: int, page_count: int, ctx_budget: int | None = None) -> int:
    """Keep VLM page fan-in inside the served context window."""
    budget = ctx_budget if ctx_budget is not None else GENIE_CTX_BUDGET
    if budget <= 8192:
        return min(max_pages, 1)
    if budget <= 16384:
        return min(max_pages, 2)
    if budget <= 32768:
        return min(max_pages, 3)
    return min(max_pages, page_count or 1, 4)


@dataclass(frozen=True)
class FactoryExtractionPlan:
    worker: str  # qwen9b | genie | ernie
    complexity: str  # simple | complex
    part_family: str  # plate | shaft | bracket | unknown
    max_vision_pages: int
    source: str  # conductor | heuristic


def conductor_enabled() -> bool:
    return os.environ.get("FACTORY_CONDUCTOR", "1") != "0"


def _heuristic_plan(ocr_text: str, page_count: int, source_name: str) -> FactoryExtractionPlan:
    text = (ocr_text or "").lower()
    name = (source_name or "").lower()
    complex_hints = (
        "bend",
        "曲げ",
        "bracket",
        "ブラケット",
        "sheet",
        "板金",
        "l型",
        "complex",
    )
    is_complex = page_count > 1 or any(h in text or h in name for h in complex_hints)
    from factory_kernel.verify import SHAFT_PATTERN

    if re.search(SHAFT_PATTERN, text, re.IGNORECASE):
        family = "shaft"
    elif "ブラケット" in text or "bracket" in text or "曲げ" in text:
        family = "bracket"
    elif "板" in text or "plate" in text or "t=" in text or "厚" in text:
        family = "plate"
    else:
        family = "unknown"
    max_pages = _cap_vision_pages(4 if is_complex else 2, page_count, _worker_ctx_budget("qwen9b"))
    worker_default = os.environ.get("FACTORY_WORKER_DEFAULT", "qwen9b")
    return FactoryExtractionPlan(
        worker=worker_default,
        complexity="complex" if is_complex else "simple",
        part_family=family,
        max_vision_pages=max(1, max_pages),
        source="heuristic",
    )


_PLAN_SYSTEM = """You are the SHINRAI Factory Conductor (Fugu-style). Classify ONE sketch upload.
Reply with ONLY compact JSON:
{"worker":"qwen9b"|"genie"|"ernie","complexity":"simple"|"complex","part_family":"plate"|"shaft"|"bracket"|"unknown","max_vision_pages":1-4}
- worker=qwen9b for typical JA manufacturing drawings (default fast tier on :8009).
- worker=genie for dense multi-view sheets when qwen9b is unavailable.
- worker=ernie only when the OCR hints at extremely dense title blocks.
- complexity=complex for multi-page, sheet metal, bends, many holes.
- max_vision_pages: 1 for simple single-view; up to 4 for complex (32K ctx budget).
Judge OCR + page count only. JSON only."""


async def plan_factory_extraction(
    ocr_text: str,
    *,
    page_count: int,
    source_name: str = "",
) -> FactoryExtractionPlan:
    """E4B Worker plan with deterministic heuristic fallback."""
    fallback = _heuristic_plan(ocr_text, page_count, source_name)
    if not conductor_enabled():
        return fallback

    snippet = (ocr_text or "")[:3500]
    user = (
        f"source_filename: {source_name or 'unknown'}\n"
        f"page_count: {page_count}\n"
        f"ocr_excerpt:\n{snippet}"
    )
    url = f"{DEFAULT_CONDUCTOR_URL}/chat/completions"
    payload: dict[str, Any] = {
        "model": DEFAULT_CONDUCTOR_MODEL,
        "messages": [
            {"role": "system", "content": _PLAN_SYSTEM},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 160,
    }
    try:
        from qwen_auto_warm import spark_managed_vlm_url
        from factory_vlm_spark import ensure_factory_vlm_ready, openai_auth_headers

        auth_headers: dict[str, str] = {}
        if spark_managed_vlm_url(DEFAULT_CONDUCTOR_URL):
            ready, _detail = await ensure_factory_vlm_ready()
            if not ready:
                return fallback
            auth_headers = openai_auth_headers()
        async with httpx.AsyncClient(timeout=CONDUCTOR_TIMEOUT) as client:
            resp = await client.post(url, headers=auth_headers or None, json=payload)
            resp.raise_for_status()
            body = resp.json()
        content = body["choices"][0]["message"].get("content") or "{}"
        parsed = json.loads(content)
        worker = str(parsed.get("worker") or fallback.worker).lower()
        if worker not in WORKER_BACKENDS:
            worker = fallback.worker
        complexity = "complex" if parsed.get("complexity") == "complex" else "simple"
        family = str(parsed.get("part_family") or fallback.part_family)
        if family not in ("plate", "shaft", "bracket", "unknown"):
            family = fallback.part_family
        max_pages = int(parsed.get("max_vision_pages") or fallback.max_vision_pages)
        max_pages = max(1, _cap_vision_pages(max_pages, page_count or 1, _worker_ctx_budget(worker)))
        return FactoryExtractionPlan(
            worker=worker,
            complexity=complexity,
            part_family=family,
            max_vision_pages=max_pages,
            source="conductor",
        )
    except Exception:
        return fallback


async def probe_worker_backend(backend: str) -> bool:
    """Health-check a VLM worker endpoint (fail-soft)."""
    b = backend.strip().lower()
    if b == "qwen9b":
        base = os.environ.get("FACTORY_QWEN9B_VL_URL", "").rstrip("/")
        if not base:
            base = "http://host.docker.internal:8009/v1"
    elif b == "genie":
        base = os.environ.get("FACTORY_GENIE_VL_URL", "http://127.0.0.1:8008/v1").rstrip("/")
    elif b == "ernie":
        base = os.environ.get("FACTORY_ERNIE_VL_URL", "http://127.0.0.1:8007/v1").rstrip("/")
    else:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{base}/models")
            return resp.status_code < 400
    except Exception:
        return False


async def resolve_worker_backend(plan: FactoryExtractionPlan) -> str:
    """Pick a live worker backend; prefer plan.worker then alternate.

    Does NOT auto-warm Qwen here — warming runs only when Feature Recognition
    actually needs the VLM (Pipeline A miss). Cold Qwen still wins the plan
    so the later warm + extract path can fire.
    """
    order = [plan.worker, "qwen9b", "genie", "ernie"]
    seen: set[str] = set()
    for b in order:
        if b in seen or b not in WORKER_BACKENDS:
            continue
        seen.add(b)
        if await probe_worker_backend(b):
            return b
    # Prefer planned/default worker even when cold (auto-warm happens later).
    return plan.worker
