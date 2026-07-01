"""Vision adapter — Gemma 4 sketch → SketchIR (json_object, fail-closed).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.ir import ValidationResult, parse_sketch_ir

DEFAULT_GENIUS_URL = os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8090/v1")
DEFAULT_MODEL = os.environ.get("FACTORY_VISION_MODEL", "gemma-4-26b")
TIMEOUT_S = float(os.environ.get("FACTORY_VISION_TIMEOUT", "180"))

SYSTEM_PROMPT = """You extract structured geometry from hand-drawn dimensioned sketches.
Return ONLY valid JSON matching SketchIR v1:
{
  "units": "mm" | "in",
  "view": "front" | "top" | "side" | "unknown",
  "entities": [rect|circle|polygon|line|arc objects with id],
  "dimensions": [linear|diameter|radius with value and target],
  "features": [hole objects],
  "ops": [extrude objects],
  "clarify": [{code, message_en, message_ja}]
}
Rules:
- Read labeled dimensions only; do NOT invent missing values.
- dimensions[].type MUST be exactly one of: "linear" | "diameter" | "radius".
  Use "linear" for widths, heights, lengths, depths and any straight distance.
- dimensions[].target is the entity id the dimension applies to (e.g. "plate", "h1").
- features[] holes: {"kind":"hole","id","center":[x,y],"diameter"}.
- If unit ambiguous, add clarify item code=units.
- If radius vs diameter unclear, add clarify item code=radius_diameter.
- Prefer rect+circle+hole+linear_extrude for prismatic plates.
- Use mm unless sketch shows inches.
- entity ids: short alphanumeric (e1, plate, h1).
- Never output OpenSCAD or coordinates you cannot justify from labels.
"""

USER_PROMPT = "Extract SketchIR JSON from this dimensioned sketch image."


def _image_to_data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".")
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}.get(
        suffix, "image/png"
    )
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _parse_json_content(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


# Vision models label dimensions loosely (width/height/length/…). SketchIR's
# dimension discriminator only accepts linear|diameter|radius, so coerce common
# aliases and DROP anything unmappable rather than fail the whole extraction.
_DIM_TYPE_ALIASES = {
    "linear": "linear", "length": "linear", "width": "linear", "height": "linear",
    "depth": "linear", "distance": "linear", "size": "linear", "span": "linear",
    "thickness": "linear", "diameter": "diameter", "dia": "diameter",
    "phi": "diameter", "ø": "diameter", "d": "diameter", "radius": "radius",
    "rad": "radius", "r": "radius",
}


def _normalize_vision_ir(data: Any) -> Any:
    """Coerce a vision model's near-SketchIR JSON into the strict schema."""
    if not isinstance(data, dict):
        return data

    dims = data.get("dimensions")
    if isinstance(dims, list):
        normalized: list[dict[str, Any]] = []
        for i, d in enumerate(dims):
            if not isinstance(d, dict):
                continue
            mapped = _DIM_TYPE_ALIASES.get(str(d.get("type", "")).strip().lower())
            if mapped is None:
                continue  # unmappable — drop instead of failing validation
            item = dict(d)
            item["type"] = mapped
            item["id"] = str(item.get("id") or f"d{i + 1}")
            item["target"] = str(item.get("target") or "")
            normalized.append(item)
        data["dimensions"] = normalized

    feats = data.get("features")
    if isinstance(feats, list):
        norm_feats: list[dict[str, Any]] = []
        for i, f in enumerate(feats):
            if not isinstance(f, dict):
                continue
            item = dict(f)
            item.setdefault("kind", "hole")
            item["id"] = str(item.get("id") or f"h{i + 1}")
            norm_feats.append(item)
        data["features"] = norm_feats

    return data


async def extract_sketch_ir(image_path: Path, *, genius_url: str | None = None, model: str | None = None) -> ValidationResult:
    """Call on-prem vision model; validate SketchIR fail-closed."""
    url = (genius_url or DEFAULT_GENIUS_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_MODEL
    data_url = _image_to_data_url(image_path)

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": USER_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 4096,
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_request_failed: {exc}"])

    try:
        content = body["choices"][0]["message"]["content"]
        data = _normalize_vision_ir(_parse_json_content(content))
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_parse_failed: {exc}"])

    return parse_sketch_ir(data)


def extract_sketch_ir_sync(image_path: Path, **kwargs: Any) -> ValidationResult:
    """Sync wrapper for CLI/tests."""
    import asyncio

    return asyncio.run(extract_sketch_ir(image_path, **kwargs))
