"""Genius critique pass for bounded SketchIR redo.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

from extract_sketch import _extract_assistant_text, _parse_json_content, _stability_kwargs, resolve_vision_model, resolve_vision_url

DEFAULT_CRITIQUE_URL = resolve_vision_url(
    os.environ.get("FACTORY_CRITIQUE_URL") or os.environ.get("FACTORY_GENIUS_URL")
)
DEFAULT_CRITIQUE_MODEL = os.environ.get("FACTORY_CRITIQUE_MODEL") or resolve_vision_model()
TIMEOUT_S = float(os.environ.get("FACTORY_CRITIQUE_TIMEOUT", "120"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_CRITIQUE_MAX_TOKENS", "1024"))

CRITIQUE_SYSTEM = """You critique FACTORY SketchIR extractions against engineering drawings.
Return ONLY JSON:
{
  "issues": [{"code": "...", "detail_en": "...", "detail_ja": "..."}],
  "fixes": ["concrete fix 1", "concrete fix 2"],
  "part_family": "shaft" | "plate" | "disk" | "unknown",
  "recommended_op": "revolve" | "extrude" | "none"
}
Rules:
- Shafts/hollow shafts (Welle, Hohlwelle, multiple Ø) need polygon half-profile + revolve, NOT rect+extrude plate.
- Plates/brackets use rect + extrude (+ holes).
- Do NOT invent dimensions; reference verification issues only.
- Be concise; max 5 fixes.
"""


async def critique_sketch_ir(
    image_path: Path,
    ir_dict: dict[str, Any],
    verify_issues: list[dict[str, Any]],
    *,
    genius_url: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """One 26B critique call — image + prior IR + verify report."""
    url = (genius_url or DEFAULT_CRITIQUE_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_CRITIQUE_MODEL

    from extract_sketch import _image_to_data_url

    data_url = _image_to_data_url(image_path)
    user_text = json.dumps(
        {
            "prior_sketch_ir": ir_dict,
            "verification_issues": verify_issues,
            "task": "Critique the prior SketchIR and recommend topology fixes.",
        },
        indent=2,
    )

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": CRITIQUE_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        **({} if os.environ.get("FACTORY_VISION_THINKING", "0") == "1" else {"chat_template_kwargs": {"enable_thinking": False}}),
        **_stability_kwargs(),
    }

    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        body = resp.json()

    content = _extract_assistant_text(body["choices"][0]["message"])
    if not content:
        return {"issues": [], "fixes": [], "part_family": "unknown", "recommended_op": "none"}
    try:
        return _parse_json_content(content)
    except json.JSONDecodeError:
        return {"issues": [], "fixes": [], "part_family": "unknown", "recommended_op": "none"}
