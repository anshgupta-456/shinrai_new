"""Doc/PDF → structured markdown via Qwen3.5-9B vision (fast tier).

Used by Factory OCR merge and (via BE lib) corporate/education ingest.
Fail-soft: returns None on any error.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

import httpx

# Empty when unset — optional sidecar; callers fail-soft (no llm-qwen9b DNS spam).
# Era A / product compose still injects FACTORY_QWEN9B_DOC_URL when the sidecar is warm.
DEFAULT_DOC_URL = os.environ.get(
    "FACTORY_QWEN9B_DOC_URL",
    os.environ.get("SHINRAI_QWEN9B_DOC_URL", ""),
).rstrip("/")
DEFAULT_MODEL = os.environ.get("FACTORY_QWEN9B_DOC_MODEL", "qwen35-9b-vision")
TIMEOUT_S = float(os.environ.get("FACTORY_QWEN9B_DOC_TIMEOUT", "300"))
MAX_TOKENS = int(os.environ.get("FACTORY_QWEN9B_DOC_MAX_TOKENS", "8192"))

_DOC_SYSTEM = """You are a manufacturing document parser. Extract ALL readable content from the image(s)
as clean Markdown. Preserve:
- dimension callouts (φ, R, t=, mm, in), hole patterns (e.g. 4-ø7), part numbers
- tables (use GitHub-flavored markdown tables)
- title blocks, notes, material specs
Do NOT invent text not visible. If a region is illegible, write [illegible].
Separate pages with a line containing only <PAGE> (one marker between each page)."""

_DOC_USER = "Convert this document page to structured Markdown for a CAD/RFQ pipeline."


def _mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    if ext == ".png":
        return "image/png"
    if ext == ".pdf":
        return "application/pdf"
    return "application/octet-stream"


def _vision_user_content(paths: list[Path], prompt: str) -> list[dict]:
    parts: list[dict] = [{"type": "text", "text": prompt}]
    for p in paths:
        data = base64.b64encode(p.read_bytes()).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{_mime(p)};base64,{data}"},
            }
        )
    return parts


async def doc_to_markdown(
    source: Path | list[Path],
    *,
    doc_url: str | None = None,
    model: str | None = None,
) -> str | None:
    """Return markdown with <PAGE> markers, or None if the lane is down."""
    base = (doc_url or DEFAULT_DOC_URL).rstrip("/")
    if not base:
        return None
    paths = [source] if isinstance(source, Path) else list(source)
    if not paths:
        return None

    payload = {
        "model": model or DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": _DOC_SYSTEM},
            {"role": "user", "content": _vision_user_content(paths, _DOC_USER)},
        ],
        # GREEDY. A drawing read twice must read the same twice: this is an
        # extraction, not a generation, and there is no value in sampling among
        # phrasings of a dimension. MEASURED 2026-09-11 on ONE sheet across nine
        # runs at t=0.05/0.1 — the same page came back as a bullet list and as a
        # markdown table, at 1,129 and at 44,059 characters, and the deterministic
        # readers downstream resolved 1394 x 654 on some runs and 740 x 654 on
        # others. Every phrasing fixed below this line was chasing that variance.
        "temperature": float(os.environ.get("FACTORY_DOC_TEMPERATURE", "0")),
        "max_tokens": MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(f"{base}/chat/completions", json=payload)
            if resp.status_code >= 400:
                return None
            body = resp.json()
            choice = body.get("choices") or [{}]
            msg = (choice[0] or {}).get("message") or {}
            text = str(msg.get("content") or "").strip()
            if not text and msg.get("reasoning_content"):
                text = str(msg["reasoning_content"]).strip()
            return text or None
    except Exception:
        return None
