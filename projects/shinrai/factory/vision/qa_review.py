"""Grounded REVERIFY: genius QA self-check for a resolved SketchIR.

This is the final "reverify" step of the think → verify → act → reverify loop.
After the deterministic gates pass, the genius is shown the ORIGINAL drawing, a
compact human-readable spec, and the OCR facts, and asked ONLY to list concrete
mismatches. It can DOWNGRADE a ready extraction to needs_clarify — it never
rewrites geometry (TRUST: deterministic extractors/emitter own the numbers).

Fail-soft by construction: any error / timeout / non-JSON / empty response →
returns no mismatches, so a flaky QA call can never block a good part. Toggle
with FACTORY_QA_REVERIFY (default on) and A/B with FACTORY_SKILLS_DISABLE.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from contextvars import ContextVar

import json
import os
from pathlib import Path
from typing import Any

import httpx

from extract_sketch import (
    _extract_assistant_text,
    _image_to_data_url,
    _parse_json_content,
    parse_model_json_recorded,
    _stability_kwargs,
    _thinking_kwargs,
)
from skill import load_skill

DEFAULT_QA_URL = os.environ.get(
    "FACTORY_QA_URL", os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")
).rstrip("/")
DEFAULT_QA_MODEL = os.environ.get("FACTORY_QA_MODEL", "shinrai-genius")
TIMEOUT_S = float(os.environ.get("FACTORY_QA_TIMEOUT", "90"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_QA_MAX_TOKENS", "1024"))

_EMBEDDED_QA_SYSTEM = """You QA a CAD extraction against the drawing.
Return ONLY JSON: {"consistent": true|false, "mismatches": [{"code","detail_en","detail_ja"}]}.
Flag only concrete, drawing-grounded problems (missing/wrong labeled dimension,
hole-count disagreement, wrong part type, disk standing in for a hole). Do not
invent numbers. Do not flag rounding, review-flagged hole positions, or omitted
chamfer/fillet detail. Start with '{', no prose."""

QA_SYSTEM = load_skill("cad_reverify", _EMBEDDED_QA_SYSTEM)


def qa_enabled() -> bool:
    return os.environ.get("FACTORY_QA_REVERIFY", "1") == "1"


def spec_summary(ir_dict: dict[str, Any]) -> str:
    """Compact, human-readable summary of the resolved spec for the QA prompt."""
    units = ir_dict.get("units") or "mm"
    ents = ir_dict.get("entities") or []
    feats = ir_dict.get("features") or []
    ops = ir_dict.get("ops") or []
    lines = [f"units: {units}"]
    for e in ents:
        k = e.get("kind")
        if k == "rect":
            lines.append(f"rect {e.get('id')}: {e.get('width')} x {e.get('height')}")
        elif k == "circle":
            lines.append(f"circle {e.get('id')}: dia {e.get('diameter')}")
        elif k == "polygon":
            lines.append(f"polygon {e.get('id')}: {len(e.get('points') or [])} pts")
        else:
            lines.append(f"{k} {e.get('id')}")
    for f in feats:
        c = f.get("center") or []
        lines.append(f"hole {f.get('id')}: dia {f.get('diameter')} @ {c}")
    for o in ops:
        if o.get("kind") == "extrude":
            lines.append(f"extrude {o.get('profile')} h={o.get('height')}")
        elif o.get("kind") == "revolve":
            lines.append(f"revolve {o.get('profile')} angle={o.get('angle')}")
    return "\n".join(lines)


def _mismatches_to_clarify(mismatches: list[Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in mismatches:
        if not isinstance(m, dict):
            continue
        code = str(m.get("code") or "qa_mismatch").strip() or "qa_mismatch"
        out.append(
            {
                "code": f"qa_{code}" if not code.startswith("qa_") else code,
                "message_en": str(m.get("detail_en") or m.get("detail") or code),
                "message_ja": str(m.get("detail_ja") or ""),
            }
        )
    return out


#: Whether the last `qa_reverify` in this task heard back from the model. Its return
#: value is `[]` both for "consistent" and for every failure, and the pipeline recorded
#: every `[]` as `consistent: True` -- a QA that never ran read as a pass (audit
#: 2026-09-24, A8). The contract stays (two callers); this says which `[]` it was.
_QA_ANSWERED: ContextVar[bool] = ContextVar("factory_qa_answered", default=False)


def qa_answered() -> bool:
    return _QA_ANSWERED.get()


async def qa_reverify(
    image_path: Path | list[Path],
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    genius_url: str | None = None,
    model: str | None = None,
) -> list[dict[str, str]]:
    """Return clarify items for genuine mismatches; [] on consistent or any error."""
    _QA_ANSWERED.set(False)
    if not qa_enabled():
        return []
    url = (genius_url or DEFAULT_QA_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_QA_MODEL

    try:
        from qwen_auto_warm import spark_managed_vlm_url
        from factory_vlm_spark import ensure_factory_vlm_ready, openai_auth_headers

        base = (genius_url or DEFAULT_QA_URL).rstrip("/")
        if spark_managed_vlm_url(base):
            ready, _detail = await ensure_factory_vlm_ready()
            if not ready:
                return []
        auth_headers = openai_auth_headers() if spark_managed_vlm_url(base) else {}
    except Exception:  # noqa: BLE001 — QA must never break the pipeline
        auth_headers = {}

    images = image_path if isinstance(image_path, list) else [image_path]
    images = [p for p in images if Path(p).exists()][:4]
    if not images:
        return []

    user_parts: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "RESOLVED SPEC:\n"
                + spec_summary(ir_dict)
                + "\n\nOCR FACTS (from the drawing):\n"
                + (ocr_text or "")[:2000]
                + "\n\nCheck the spec against the drawing. Return the QA JSON."
            ),
        }
    ]
    for i, p in enumerate(images, start=1):
        user_parts.append({"type": "text", "text": f"Drawing page {i}"})
        user_parts.append({"type": "image_url", "image_url": {"url": _image_to_data_url(Path(p))}})

    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": QA_SYSTEM},
            {"role": "user", "content": user_parts},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.0,
        "max_tokens": MAX_OUTPUT_TOKENS,
        **_thinking_kwargs(),
        **_stability_kwargs(),
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, headers=auth_headers or None, json=payload)
            resp.raise_for_status()
            body = resp.json()
        choice = body["choices"][0]
        content = _extract_assistant_text(choice["message"])
        if not content:
            return []
        data = parse_model_json_recorded(
            content, lane="qa_reverify", model=model_name, url=url,
            finish_reason=choice.get("finish_reason"), pages=len(images),
        )
    except (httpx.HTTPError, json.JSONDecodeError, KeyError, ValueError):
        return []
    except Exception:  # noqa: BLE001 — QA must never break the pipeline
        return []

    if not isinstance(data, dict):
        return []
    _QA_ANSWERED.set(True)
    if data.get("consistent") is True:
        return []
    mismatches = data.get("mismatches")
    if not isinstance(mismatches, list) or not mismatches:
        return []
    return _mismatches_to_clarify(mismatches)
