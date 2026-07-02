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
  "ops": [extrude | revolve objects],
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
- For shafts / stepped cylinders / hollow shafts (Welle, Hohlwelle): use a polygon half-profile
  in the X=radius, Y=axis plane (points like [[0,0],[r1,0],[r1,h1],[r2,h1],[r2,h2],[0,h2]])
  plus ops: [{"kind":"revolve","profile":"<polygon_id>","angle":360}]. Do NOT use rect+extrude for shafts.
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


def _extract_assistant_text(message: dict[str, Any]) -> str:
    """Return model text; Gemma often leaves content empty and emits JSON in reasoning."""
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    text = str(content or "").strip()
    if text:
        return text
    return str(message.get("reasoning_content") or "").strip()


def _parse_json_content(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


# Vision models emit near-SketchIR JSON with loose conventions: entities/ops
# keyed by "type" instead of the "kind" discriminator, extrude as target/depth
# instead of profile/height, dimensions as width/height, holes without a center,
# and holes double-listed as circle entities. Coerce all of it into the strict
# schema (dropping only the unmappable) so a geometrically-correct extraction is
# never silently discarded to the OCR-only fallback.
_DIM_TYPE_ALIASES = {
    "linear": "linear", "length": "linear", "width": "linear", "height": "linear",
    "depth": "linear", "distance": "linear", "size": "linear", "span": "linear",
    "thickness": "linear", "diameter": "diameter", "dia": "diameter",
    "phi": "diameter", "ø": "diameter", "d": "diameter", "radius": "radius",
    "rad": "radius", "r": "radius",
}
_ENTITY_KIND_ALIASES = {
    "rect": "rect", "rectangle": "rect", "square": "rect", "plate": "rect", "box": "rect",
    "circle": "circle", "disk": "circle", "round": "circle", "hole": "circle",
    "polygon": "polygon", "poly": "polygon", "triangle": "polygon",
    "line": "line", "arc": "arc",
}
_EXTRUDE_ALIASES = {"extrude": "extrude", "linear_extrude": "extrude", "extrusion": "extrude"}
_REVOLVE_ALIASES = {"revolve": "revolve", "rotate_extrude": "revolve", "rotation": "revolve"}


def _coerce_kind(obj: dict[str, Any], aliases: dict[str, str]) -> str | None:
    raw = obj.get("kind") or obj.get("type") or ""
    return aliases.get(str(raw).strip().lower())


def _coerce_rect_points(item: dict[str, Any]) -> None:
    """Rects often arrive as a `points` corner list (2 corners or 4 vertices)
    instead of the strict corner/width/height — derive the strict fields so a
    geometrically-correct extraction doesn't fail validation (and silently
    drop the model's hole features with it)."""
    if "width" in item and "height" in item:
        return
    pts = item.get("points")
    if not isinstance(pts, list) or len(pts) < 2:
        return
    try:
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
    except (TypeError, ValueError, IndexError):
        return
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    if width <= 0 or height <= 0:
        return
    item.setdefault("corner", [min(xs), min(ys)])
    item["width"] = width
    item["height"] = height
    item.pop("points", None)


def _normalize_vision_ir(data: Any) -> Any:
    """Coerce a vision model's near-SketchIR JSON into the strict schema."""
    if not isinstance(data, dict):
        return data

    # ── entities ─────────────────────────────────────────────────────────────
    rects: list[dict[str, Any]] = []
    entities_out: list[dict[str, Any]] = []
    for i, e in enumerate(data.get("entities") or []):
        if not isinstance(e, dict):
            continue
        kind = _coerce_kind(e, _ENTITY_KIND_ALIASES)
        if kind is None:
            continue
        item = dict(e)
        item["kind"] = kind
        item["id"] = str(item.get("id") or f"e{i + 1}")
        if kind == "circle" and not isinstance(item.get("center"), list):
            item["center"] = [0.0, 0.0]
        if kind == "rect":
            _coerce_rect_points(item)
            rects.append(item)
        entities_out.append(item)

    # ── dimensions (processed early: entity geometry backfill reads them) ───
    dimensions_out: list[dict[str, Any]] = []
    for i, d in enumerate(data.get("dimensions") or []):
        if not isinstance(d, dict):
            continue
        mapped = _DIM_TYPE_ALIASES.get(str(d.get("type", "")).strip().lower())
        if mapped is None:
            continue
        item = dict(d)
        item["type"] = mapped
        item["id"] = str(item.get("id") or f"d{i + 1}")
        item["target"] = str(item.get("target") or "")
        dimensions_out.append(item)
    data["dimensions"] = dimensions_out

    # backfill entity geometry from the model's own dimension list — the model
    # frequently emits a bare entity ({"id":"plate","kind":"rect"}) and puts every
    # number in dimensions[]. Vision owns topology; dimensions carry the values.
    def _linears_for(target: str) -> list[float]:
        vals = [
            float(d["value"])
            for d in dimensions_out
            if d["type"] == "linear" and d.get("value") is not None
            and (d["target"] == target or d["target"].startswith(f"{target}."))
        ]
        return sorted(set(vals), reverse=True)

    all_linears = sorted(
        {float(d["value"]) for d in dimensions_out if d["type"] == "linear" and d.get("value") is not None},
        reverse=True,
    )
    for e in entities_out:
        if e["kind"] == "rect" and not ("width" in e and "height" in e):
            vals = _linears_for(e["id"]) or all_linears
            if len(vals) >= 2:
                e.setdefault("corner", [0.0, 0.0])
                e["width"], e["height"] = vals[0], vals[1]
        if e["kind"] == "circle" and e.get("diameter") is None:
            dia = next(
                (float(d["value"]) for d in dimensions_out
                 if d["type"] == "diameter" and d["target"] == e["id"] and d.get("value") is not None),
                None,
            )
            if dia is None:
                rad = next(
                    (float(d["value"]) for d in dimensions_out
                     if d["type"] == "radius" and d["target"] == e["id"] and d.get("value") is not None),
                    None,
                )
                dia = rad * 2 if rad is not None else None
            if dia is None:
                dia = next(
                    (float(d["value"]) for d in dimensions_out
                     if d["type"] == "diameter" and d.get("value") is not None),
                    None,
                )
            if dia is not None:
                e["diameter"] = dia

    # default hole position = centre of the first rect profile (single-plate case)
    hole_center: list[float] | None = None
    if rects:
        try:
            r = rects[0]
            cx, cy = (r.get("corner") or [0.0, 0.0])[:2]
            hole_center = [float(cx) + float(r["width"]) / 2, float(cy) + float(r["height"]) / 2]
        except Exception:  # noqa: BLE001
            hole_center = None

    # ── features (holes) ─────────────────────────────────────────────────────
    features_out: list[dict[str, Any]] = []
    unplaced: list[dict[str, Any]] = []  # holes with no meaningful position
    for i, f in enumerate(data.get("features") or []):
        if not isinstance(f, dict):
            continue
        item = dict(f)
        item["kind"] = "hole"
        item["id"] = str(item.get("id") or f"h{i + 1}")
        if not isinstance(item.get("center"), list):
            item["center"] = list(hole_center) if hole_center else [0.0, 0.0]
            unplaced.append(item)
        features_out.append(item)

    # Hand sketches rarely label hole POSITIONS, so the model emits no center or
    # a filler like [0,0] (the plate corner — geometrically impossible). Treat
    # corner-coincident and mutually-overlapping holes as unplaced, distribute
    # them evenly along the plate midline (deterministic, visible), and flag for
    # operator review; never silently drop the topology.
    if rects and features_out:
        try:
            r = rects[0]
            cx, cy = [float(v) for v in (r.get("corner") or [0.0, 0.0])[:2]]
            rw, rh = float(r["width"]), float(r["height"])
            for f in features_out:
                if f in unplaced:
                    continue
                if [float(f["center"][0]), float(f["center"][1])] == [cx, cy]:
                    unplaced.append(f)
            seen_centers: set[tuple[float, float]] = set()
            for f in features_out:
                if f in unplaced:
                    continue
                key = (float(f["center"][0]), float(f["center"][1]))
                if key in seen_centers:
                    unplaced.append(f)
                else:
                    seen_centers.add(key)
            # keep the whole group symmetric: if any hole is unplaced, place ALL
            # of them as one even midline row (a half-guessed layout reads worse)
            if unplaced and len(unplaced) == len(features_out):
                n = len(features_out)
                for j, f in enumerate(features_out):
                    f["center"] = [cx + rw * (j + 1) / (n + 1), cy + rh / 2]
            elif unplaced:
                n = len(unplaced)
                for j, f in enumerate(unplaced):
                    f["center"] = [cx + rw * (j + 1) / (n + 1), cy + rh / 2]
            if unplaced:
                clarify = list(data.get("clarify") or [])
                if not any(isinstance(c, dict) and c.get("code") == "hole_position" for c in clarify):
                    clarify.append({
                        "code": "hole_position",
                        "message_en": "Hole positions were not labeled on the sketch — holes were placed evenly on the plate midline. Review and adjust.",
                        "message_ja": "スケッチに穴位置の記載がないため、中心線上に等間隔で配置しました。確認・修正してください。",
                    })
                data["clarify"] = clarify
        except (KeyError, TypeError, ValueError, IndexError):
            pass

    # drop circle entities that merely duplicate a declared hole feature —
    # matched by id, or (on plate sketches) by equal diameter with no real
    # position of their own: those are the holes' outlines drawn twice.
    hole_ids = {f["id"] for f in features_out}
    hole_diameters = {float(f["diameter"]) for f in features_out if f.get("diameter") is not None}

    def _is_dup_circle(e: dict[str, Any]) -> bool:
        if e["kind"] != "circle":
            return False
        if e["id"] in hole_ids:
            return True
        if not rects or not hole_diameters:
            return False
        try:
            dia = float(e["diameter"]) if e.get("diameter") is not None else None
        except (TypeError, ValueError):
            dia = None
        center = e.get("center")
        degenerate_center = not isinstance(center, list) or [float(center[0]), float(center[1])] == [0.0, 0.0]
        return degenerate_center and (dia is None or dia in hole_diameters)

    entities_out = [e for e in entities_out if not _is_dup_circle(e)]
    data["entities"] = entities_out
    data["features"] = features_out

    # ── ops (extrude / revolve) ──────────────────────────────────────────────
    ops_out: list[dict[str, Any]] = []
    for o in data.get("ops") or []:
        if not isinstance(o, dict):
            continue
        if _coerce_kind(o, _REVOLVE_ALIASES) == "revolve":
            item = dict(o)
            item["kind"] = "revolve"
            item["profile"] = str(item.get("profile") or item.get("target") or item.get("entity") or "")
            item["angle"] = float(item.get("angle", 360))
            if item["profile"]:
                ops_out.append(item)
            continue
        if _coerce_kind(o, _EXTRUDE_ALIASES) != "extrude":
            continue
        item = dict(o)
        item["kind"] = "extrude"
        item["profile"] = str(item.get("profile") or item.get("target") or item.get("entity") or "")
        height = item.get("height", item.get("depth", item.get("thickness")))
        if height is None:
            continue
        item["height"] = height
        ops_out.append(item)
    data["ops"] = ops_out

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
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": 8192,
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_request_failed: {exc}"])

    try:
        content = _extract_assistant_text(body["choices"][0]["message"])
        if not content:
            return ValidationResult(ok=False, errors=["vision_parse_failed: empty model response"])
        data = _normalize_vision_ir(_parse_json_content(content))
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_parse_failed: {exc}"])

    return parse_sketch_ir(data)


REDO_USER_TEMPLATE = """Re-extract SketchIR JSON from this dimensioned sketch image.

Prior extraction (incorrect or incomplete):
{prior_ir}

Verification issues:
{issues}

Critique fixes to apply:
{fixes}

Apply the fixes. Use revolve + polygon half-profile for shafts/hollow shafts (Welle, Hohlwelle).
Return ONLY valid SketchIR JSON."""


async def extract_sketch_ir_redo(
    image_path: Path,
    *,
    prior_ir: dict[str, Any],
    verify_issues: list[dict[str, Any]],
    critique: dict[str, Any] | None = None,
    genius_url: str | None = None,
    model: str | None = None,
) -> ValidationResult:
    """Second-pass vision extract guided by verify report + genius critique."""
    url = (genius_url or DEFAULT_GENIUS_URL).rstrip("/") + "/chat/completions"
    model_name = model or DEFAULT_MODEL
    data_url = _image_to_data_url(image_path)

    fixes = (critique or {}).get("fixes") or []
    if isinstance(fixes, str):
        fixes = [fixes]
    user_text = REDO_USER_TEMPLATE.format(
        prior_ir=json.dumps(prior_ir, indent=2),
        issues=json.dumps(verify_issues, indent=2),
        fixes=json.dumps(fixes, indent=2),
    )

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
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
        "max_tokens": 8192,
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_redo_failed: {exc}"])

    try:
        content = _extract_assistant_text(body["choices"][0]["message"])
        if not content:
            return ValidationResult(ok=False, errors=["vision_redo_failed: empty model response"])
        data = _normalize_vision_ir(_parse_json_content(content))
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_redo_parse_failed: {exc}"])

    data.setdefault("metadata", {})
    if isinstance(data["metadata"], dict):
        data["metadata"]["vision_redo"] = True
    return parse_sketch_ir(data)


def extract_sketch_ir_sync(image_path: Path, **kwargs: Any) -> ValidationResult:
    """Sync wrapper for CLI/tests."""
    import asyncio

    return asyncio.run(extract_sketch_ir(image_path, **kwargs))
