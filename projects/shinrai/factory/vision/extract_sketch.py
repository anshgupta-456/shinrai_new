"""Vision adapter — Gemma 4 sketch → SketchIR (json_object, fail-closed).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.ir import ValidationResult, parse_sketch_ir
from factory_model_policy import model_spec, normalize_model_key

DEFAULT_GENIUS_URL = os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")
DEFAULT_MODEL = os.environ.get("FACTORY_VISION_MODEL", "gemma-4-26b")
TIMEOUT_S = float(os.environ.get("FACTORY_VISION_TIMEOUT", "180"))
MAX_VISION_IMAGES = int(os.environ.get("FACTORY_VISION_MAX_IMAGES", "8"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_VISION_MAX_TOKENS", "4096"))


def vision_backend() -> str:
    return normalize_model_key(os.environ.get("FACTORY_VISION_BACKEND", "gemma"))


def resolve_vision_url(override_url: str | None = None) -> str:
    """Pick the VLM endpoint for the configured backend — not always FACTORY_GENIUS_URL."""
    backend = vision_backend()
    if backend in ("genie", "geniesim", "genie-sim"):
        return os.environ.get("FACTORY_GENIE_VL_URL", "http://127.0.0.1:8008/v1").rstrip("/")
    if backend in ("ernie", "ernie-vl", "ernie4.5"):
        return os.environ.get("FACTORY_ERNIE_VL_URL", "http://127.0.0.1:8007/v1").rstrip("/")
    if backend in ("qwen9b", "qwen35", "qwen3.5", "qwen-9b"):
        # Empty when optional sidecar off — caller must fail-soft (no llm-qwen9b DNS).
        return os.environ.get("FACTORY_QWEN9B_VL_URL", "").rstrip("/")
    if backend in ("gemma12b", "supernova7b"):
        spec = model_spec(backend)
        return os.environ.get(spec.url_env, spec.default_url).rstrip("/")
    return (override_url or DEFAULT_GENIUS_URL).rstrip("/")


def resolve_vision_model(override_model: str | None = None) -> str:
    backend = vision_backend()
    if backend in ("genie", "geniesim", "genie-sim"):
        return override_model or os.environ.get(
            "FACTORY_GENIE_VL_MODEL", "/mnt/e/models/genie/InternVL2_5-8B-AWQ"
        )
    if backend in ("ernie", "ernie-vl", "ernie4.5"):
        return override_model or os.environ.get(
            "FACTORY_ERNIE_VL_MODEL", "baidu/ERNIE-4.5-VL-28B-A3B-Thinking"
        )
    if backend in ("qwen9b", "qwen35", "qwen3.5", "qwen-9b"):
        return override_model or os.environ.get("FACTORY_QWEN9B_VL_MODEL", "qwen35-9b-vision")
    if backend in ("gemma12b", "supernova7b"):
        spec = model_spec(backend)
        return override_model or os.environ.get(spec.model_env, spec.default_model)
    return override_model or DEFAULT_MODEL

# The 26B genius emits its chain-of-thought as CONTENT on hard multi-view drawings
# and burns the whole token budget before ever reaching the JSON (finish=length) —
# on this llama.cpp build response_format:json_object is NOT grammar-enforced, so
# the reasoning leaks. Disabling thinking via chat_template_kwargs makes it emit
# clean compact JSON directly (~800 tokens, finish=stop) — measured across the
# customer AIテストデータ corpus. Env-toggle FACTORY_VISION_THINKING=1 to restore
# thinking for a deployment whose genius build ignores/rejects the kwarg.
_THINKING_ON = os.environ.get("FACTORY_VISION_THINKING", "0") == "1"


def _thinking_kwargs() -> dict[str, Any]:
    return {} if _THINKING_ON else {"chat_template_kwargs": {"enable_thinking": False}}


# The shared 26B genius runs with llama.cpp prompt-cache checkpoints (--cache-reuse).
# That checkpoint path is incompatible with Gemma's iSWA (sliding-window) KV and
# crashes the server on restore ("state_seq_set_data: failed to restore kv cache /
# checkpoint size mismatch"), which the client sees as a bare disconnect. Factory
# vision prompts are large multi-image payloads that reliably hit it under batch
# load, degrading every job to the OCR-only/needs_clarify fallback. Opt these
# requests out of the KV cache entirely — correctness over a marginal reuse speedup.
_CACHE_PROMPT = os.environ.get("FACTORY_VISION_CACHE_PROMPT", "0") == "1"


def _stability_kwargs() -> dict[str, Any]:
    return {} if _CACHE_PROMPT else {"cache_prompt": False}

_EMBEDDED_SYSTEM_PROMPT = """You extract structured geometry from hand-drawn dimensioned sketches.
Return ONLY valid JSON matching SketchIR v1:
{
  "units": "mm" | "in",
  "view": "front" | "top" | "side" | "unknown",
  "entities": [rect|circle|polygon|line|arc objects with id],
  "dimensions": [linear|diameter|radius with value and target,
                 or {type:"dimension", dim_type:"angular|thickness|depth|pitch|...", value, target}],
  "features": [ {kind:"hole", id, center, diameter}
              | {kind:"rect_cutout", id, corner, width, height}
              | {kind:"feature", id, feature_type:"chamfer|fillet|counterbore|countersink|slot|obround|keyway|pocket|boss|groove|taper|thread|bolt_circle|pattern|...", center, params:{...}, bbox, confidence} ],
  "relationships": [{id, type:"concentric|symmetric|parallel|...", members:[ids]}],
  "manufacturing": {material, surface_finish, tolerance, thread_specs:[], gdt:[], revision, part_number, general_notes:[]},
  "ops": [extrude | revolve objects],
  "clarify": [{code, message_en, message_ja}]
}
Rules:
- Read labeled dimensions only; do NOT invent missing values.
- Core dimensions use type "linear"|"diameter"|"radius". Engineering dimensions
  (angle, thickness, depth, pitch, chamfer) use {type:"dimension", dim_type:...}.
- dimensions[].target is the entity id the dimension applies to (e.g. "plate", "h1").
- features[]: a plain round hole is {"kind":"hole","id","center":[x,y],"diameter"}.
  RECOGNISE and EMIT engineering features as {"kind":"feature","feature_type":...}
  with params, an approximate page-normalized bbox [x0,y0,x1,y1] and a confidence:
  chamfer (C5), fillet (R), counterbore (ザグリ/座ぐり), countersink (皿), thread
  (M8/タップ), slot/obround (長穴), keyway (キー溝), bolt_circle (P.C.D), pocket, boss.
  Do NOT collapse a counterbore/countersink/tapped hole into a plain hole — emit the
  through-hole AND the feature. Never drop a feature because you are unsure — a human reviews it.
- If unit ambiguous, add clarify item code=units.
- If radius vs diameter unclear, add clarify item code=radius_diameter.
- Prefer rect+circle+hole+linear_extrude for prismatic plates.
- Mechanical drawing PDFs often contain multiple orthographic views, title blocks,
  dates, order numbers, TEL/FAX, and company names. Ignore title-block/business
  numbers. Use only dimensions attached to geometry leader/dimension lines.
- If the image contains multiple views of one part, fuse the views into one
  3D part; do NOT model the whole page or each view as a flat plate.
- If you cannot identify the actual part profile/topology from the drawing
  views, return clarify[] instead of a generic rectangle.
- For shafts / stepped cylinders / hollow shafts (Welle, Hohlwelle): use a polygon half-profile
  in the X=radius, Y=axis plane (points like [[0,0],[r1,0],[r1,h1],[r2,h1],[r2,h2],[0,h2]])
  plus ops: [{"kind":"revolve","profile":"<polygon_id>","angle":360}]. Do NOT use rect+extrude for shafts.
- Use mm unless sketch shows inches.
- entity ids: short alphanumeric (e1, plate, h1).
- Never output OpenSCAD or coordinates you cannot justify from labels.

OUTPUT DISCIPLINE (critical — you have a limited token budget):
- Respond with the JSON object ONLY. Start your reply with "{" and end with "}".
- Do NOT narrate your analysis or think step-by-step in the reply. Decide, then emit JSON.
- Do NOT loop over ambiguous hole coordinates. Use your single best estimate for each
  position and add ONE clarify item {code:"hole_position", ...}; the operator will adjust.
- Every hole callout like "4-ø7" means that many holes — emit one feature per hole
  (best-estimate positions), never collapse a hole pattern into a single circle.
- Keep the JSON compact so it fits well within the token budget.
"""

# The genius CAD skill (drawing-reading playbook) is the system prompt when
# present; the embedded prompt above is the fail-soft fallback if the skill file
# is missing. This is the "skills.md that goes into the model" — structured
# domain knowledge applied in ONE compact pass (no free-form deliberation, which
# was measured to make the genius spiral without ever emitting JSON).
from skill import load_skill  # noqa: E402

SYSTEM_PROMPT = load_skill("cad_extraction", _EMBEDDED_SYSTEM_PROMPT)

USER_PROMPT = "Extract SketchIR JSON from this dimensioned sketch image."


def _as_image_paths(image_path: Path | list[Path]) -> list[Path]:
    if isinstance(image_path, list):
        return image_path[:MAX_VISION_IMAGES]
    return [image_path]


def _vision_content(prompt: str, image_path: Path | list[Path]) -> list[dict[str, Any]]:
    from view_crops import image_labels

    parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    paths = _as_image_paths(image_path)
    # Pages are numbered among themselves; a per-view crop (§5.2) announces itself as a
    # zoomed region of the same sheet, so the model never reads it as a second part.
    for label, path in zip(image_labels(paths), paths):
        parts.append({"type": "text", "text": label})
        parts.append({"type": "image_url", "image_url": {"url": _image_to_data_url(path)}})
    return parts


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


from extraction_record import parse_model_json_recorded  # noqa: E402 — re-exported to the lanes


def _parse_json_content(raw: str) -> dict[str, Any]:
    """Parse the model's answer, repairing SYNTAX (never content) when it has to.

    Measured 2026-09-03: the vision lane scored 0/5 against customer ground-truth STLs
    and not one failure was a reading failure. On one drawing the model emitted
    ``"width": 495, "height": 660 ]`` — the right part (its STL is 495 x 660 x 6) closed
    with the WRONG BRACKET, at the same byte on every retry with every seed.

    The old body found the outermost ``{…}`` span, which cannot help when the damage is
    INSIDE that span — so a correct extraction was discarded over one character, and
    reported to the operator as a vision failure.

    This is the unattributed surface, kept for callers that have no lane identity (the
    eval harnesses, tests). The lanes themselves call ``parse_model_json_recorded`` with
    their lane/model/attempt/seed so the raw bytes are retained per attempt — the second
    half of the same finding: when it came time to show the broken byte, it was gone.
    """
    return parse_model_json_recorded(raw)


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
    "rect": "rect", "rectangle": "rect", "square": "rect", "plate": "rect",
    "circle": "circle", "disk": "circle", "round": "circle", "hole": "circle",
    "polygon": "polygon", "poly": "polygon", "triangle": "polygon",
    "line": "line", "arc": "arc",
    # §4.1 — a profile as an edge loop. Absent from this table the normaliser dropped
    # every path the model emitted, silently, so v2 could be taught and never arrive.
    "path": "path", "profile": "path", "loop": "path", "outline": "path",
}


def _coerce_path(item: dict[str, Any]) -> dict[str, Any] | None:
    """A model-emitted path → the strict ``PathEntity`` shape, or None if no segment
    survives. Segments are coerced, never invented: an arc without a radius is dropped,
    a segment without an endpoint is dropped, and a path with nothing left is not a path."""
    segments: list[dict[str, Any]] = []
    for s in item.get("segments") or []:
        if not isinstance(s, dict):
            continue
        kind = str(s.get("kind") or s.get("type") or "line").strip().lower()
        to = s.get("to") if s.get("to") is not None else (s.get("end") or s.get("point"))
        if not isinstance(to, (list, tuple)) or len(to) < 2:
            continue
        try:
            to_xy = [float(to[0]), float(to[1])]
        except (TypeError, ValueError):
            continue
        if kind == "arc":
            try:
                radius = float(s.get("radius") or s.get("r") or 0)
            except (TypeError, ValueError):
                radius = 0.0
            if radius <= 0:
                continue
            sweep = str(s.get("sweep") or s.get("dir") or "ccw").strip().lower()
            segments.append({
                "kind": "arc", "to": to_xy, "radius": radius,
                "sweep": "cw" if sweep in ("cw", "clockwise") else "ccw",
                "large": bool(s.get("large", False)),
            })
        else:
            segments.append({"kind": "line", "to": to_xy})
    if not segments:
        return None
    start = item.get("start")
    try:
        start_xy = [float(start[0]), float(start[1])] if isinstance(start, (list, tuple)) else [0.0, 0.0]
    except (TypeError, ValueError, IndexError):
        start_xy = [0.0, 0.0]
    out = {k: v for k, v in item.items() if k not in ("segments", "start", "closed", "points")}
    out.update({"kind": "path", "start": start_xy, "closed": bool(item.get("closed", True)), "segments": segments})
    return out
_EXTRUDE_ALIASES = {"extrude": "extrude", "linear_extrude": "extrude", "extrusion": "extrude"}
_REVOLVE_ALIASES = {"revolve": "revolve", "rotate_extrude": "revolve", "rotation": "revolve"}


def _coerce_kind(obj: dict[str, Any], aliases: dict[str, str]) -> str | None:
    raw = obj.get("kind") or obj.get("type") or ""
    return aliases.get(str(raw).strip().lower())


_CUT_WORDS = {"cut", "subtract", "difference", "remove", "pocket", "through"}


def _coerce_op_mode(op: dict[str, Any]) -> str:
    """§4.3 ``op: add|cut``. Anything the model says that means "take material away"
    is a cut; everything else, including silence, is an add — the v1 meaning."""
    raw = str(op.get("op") or op.get("mode") or op.get("boolean") or "add").strip().lower()
    return "cut" if raw in _CUT_WORDS else "add"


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


_PCD_WORDS = ("pcd", "p.c.d", "pitch_circle", "pitch circle", "bolt_circle", "bolt circle", "ピッチ円", "ボルト円")


def _find_pcd(data: dict[str, Any], hole_ids: set[str]) -> float | None:
    """A pitch-circle diameter the model READ, wherever it put it: a dimension whose
    type / dim_type / label / target says PCD, or a bolt-circle feature carrying one."""
    def _val(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f > 0 else None

    def _says_pcd(*texts: Any) -> bool:
        blob = " ".join(str(t or "") for t in texts).lower()
        return any(w in blob for w in _PCD_WORDS)

    for d in data.get("dimensions") or []:
        if not isinstance(d, dict):
            continue
        if _says_pcd(d.get("type"), d.get("dim_type"), d.get("label"), d.get("raw"), d.get("id")):
            v = _val(d.get("value"))
            if v is not None:
                return v
    for f in data.get("features") or []:
        if not isinstance(f, dict):
            continue
        if _says_pcd(f.get("feature_type"), f.get("kind"), f.get("type"), f.get("id")):
            params = f.get("params") if isinstance(f.get("params"), dict) else {}
            for key in ("pcd", "pitch_circle_diameter", "diameter", "d"):
                v = _val(params.get(key) if key in params else f.get(key))
                if v is not None:
                    return v
    for rel in data.get("relationships") or []:
        if isinstance(rel, dict) and _says_pcd(rel.get("type"), rel.get("note")):
            v = _val(rel.get("pcd") or rel.get("value") or rel.get("diameter"))
            if v is not None:
                return v
    return None


def _place_holes_on_circle_profile(
    data: dict[str, Any], entities_out: list[dict[str, Any]], features_out: list[dict[str, Any]],
    *, unplaced_ids: set[int] | None = None,
) -> None:
    """Solve bolt-hole centres on a circle profile with the kernel's pitch-circle solver.

    Mirrors ``ir_from_constraints`` for the VLM path: a read PCD places the ring exactly;
    no PCD infers 0.8 × OD and says so (``pcd_inferred``); a PCD that does not fit the disk
    is refused and the holes are left for the operator (``hole_position``). Never raises.
    """
    from factory_kernel.hole_pattern import HolePattern, solve_hole_centers

    try:
        hole_ids = {str(f.get("id")) for f in features_out}
        profiles = [
            e for e in entities_out
            if e.get("kind") == "circle" and str(e.get("id")) not in hole_ids
            and e.get("diameter") is not None and float(e["diameter"]) > 0
        ]
        if not profiles:
            return
        disk = max(profiles, key=lambda e: float(e["diameter"]))
        od = float(disk["diameter"])
        ccx, ccy = [float(v) for v in (disk.get("center") or [0.0, 0.0])[:2]]

        def _at_centre(f: dict[str, Any]) -> bool:
            c = f.get("center")
            return isinstance(c, list) and len(c) >= 2 and [float(c[0]), float(c[1])] == [ccx, ccy]

        def _unplaced(f: dict[str, Any]) -> bool:
            c = f.get("center")
            return not (isinstance(c, list) and len(c) >= 2) or [float(c[0]), float(c[1])] == [0.0, 0.0]

        # One hole may sit on the disk centre — the largest of those that do (a bore).
        # Only a centre the MODEL wrote: a centreless hole was given the filler [0,0],
        # which is the disk centre whenever the disk sits at the origin, so four equal
        # bolt holes with no centres made the first of them a "bore" and solved three
        # (audit 2026-09-24, E7). And a bore is bigger than the holes around it.
        skip = unplaced_ids or set()
        centred = [f for f in features_out if _at_centre(f) and id(f) not in skip]
        bore = max(centred, key=lambda f: float(f.get("diameter") or 0)) if centred else None
        if bore is not None:
            others = [float(f.get("diameter") or 0) for f in features_out if f is not bore]
            if others and float(bore.get("diameter") or 0) <= max(others):
                bore = None
        ring = [f for f in features_out if f is not bore and (_unplaced(f) or _at_centre(f))]
        seen: set[tuple[float, float]] = set()
        for f in features_out:
            if f in ring or f is bore or _unplaced(f):
                continue
            key = (float(f["center"][0]), float(f["center"][1]))
            if key in seen:
                ring.append(f)
            seen.add(key)
        if not ring:
            return

        clarify = list(data.get("clarify") or [])
        codes = {c.get("code") for c in clarify if isinstance(c, dict)}

        def _add(code: str, en: str, ja: str) -> None:
            if code not in codes:
                clarify.append({"code": code, "message_en": en, "message_ja": ja})
                codes.add(code)

        pcd = _find_pcd(data, hole_ids)
        if pcd is None:
            pcd = round(od * 0.8, 3)
            # The record `standing_notes` re-derives `pcd_inferred` from; the clarify
            # below does not survive the API commit point (audit 2026-09-24, A1).
            if not isinstance(data.get("metadata"), dict):
                data["metadata"] = {}
            data["metadata"]["pcd_inferred"] = {"how": "0.8od", "pcd": pcd}
            _add(
                "pcd_inferred",
                "Bolt-circle diameter was not read — inferred as 0.8 × outer diameter. Confirm the P.C.D.",
                "ボルト円直径を外径から推定しました。P.C.Dを確認してください。",
            )
        dia = min((float(f["diameter"]) for f in ring if f.get("diameter")), default=None)
        pattern = HolePattern(diameter=dia, count=len(ring), pcd=pcd)
        centers, unresolved = solve_hole_centers(pattern, width=od, height=od)
        if unresolved or len(centers) != len(ring):
            _add(
                "hole_position",
                f"{len(ring)} hole(s) on the disk could not be placed from the drawing "
                f"(P.C.D. {pcd:g} does not fit a φ{od:g} disk) — enter their positions.",
                f"円板上の穴{len(ring)}個の位置を図面から決定できません（P.C.D. {pcd:g} が φ{od:g} に収まりません）。位置を入力してください。",
            )
            data["clarify"] = clarify
            return
        for f, (x, y) in zip(ring, centers):
            f["center"] = [ccx - od / 2 + x, ccy - od / 2 + y]
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        meta["bolt_circle"] = {"pcd": pcd, "count": len(ring), "source": "solver"}
        data["metadata"] = meta
        data["clarify"] = clarify
    except (KeyError, TypeError, ValueError, IndexError):
        return


_NAMED_HOLE_ID = re.compile(r"^(?:h|ha|hole)\d+$", re.IGNORECASE)


def _declared_ids(*groups: Any) -> set[str]:
    out: set[str] = set()
    for group in groups:
        for item in group or []:
            if isinstance(item, dict) and item.get("id") is not None:
                out.add(str(item["id"]))
    return out


def _dangling_hole_ids(data: Any) -> list[str]:
    """Hole ids a dimension names that no entity or feature declares.

    Measured 2026-09-13 on Metalman FAX 452-260702: Qwen dimensioned ``h1``..``h9``
    (and ``ha1``..``ha3`` on page 3) and emitted no features. A JSON Schema cannot
    require that a target exist, so this is the repair the grammar cannot do.
    """
    if not isinstance(data, dict):
        return []
    known = _declared_ids(data.get("entities"), data.get("features"))
    seen: list[str] = []
    seen_set: set[str] = set()
    for dim in data.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        root = str(dim.get("target") or "").strip().split(".", 1)[0]
        if not _NAMED_HOLE_ID.match(root) or root in known or root in seen_set:
            continue
        from ir_self_consistency import names_a_group

        if names_a_group(root, set(known)):
            continue                                  # `h2` naming h2_1..h2_4: the pattern, not a new hole
        seen.append(root)
        seen_set.add(root)
    return seen


def _fit_hole_diameter(value: float, rects: list[dict[str, Any]]) -> float | None:
    from factory_kernel.hole_pattern import DRILL_MAX_MM, DRILL_MIN_MM

    if not DRILL_MIN_MM <= value <= DRILL_MAX_MM:
        return None
    if rects:
        try:
            span = min(float(rects[0]["width"]), float(rects[0]["height"]))
        except (KeyError, TypeError, ValueError, IndexError):
            span = None
        if span is not None and value >= span:
            return None
    return value


def _stated_bore_mm(ocr_text: str, rects: list[dict[str, Any]]) -> float | None:
    from factory_kernel.hole_pattern import parse_hole_pattern

    pattern = parse_hole_pattern(ocr_text or "")
    if not pattern.diameter:
        return None
    try:
        dia = float(pattern.diameter)
    except (TypeError, ValueError):
        return None
    return _fit_hole_diameter(dia, rects)


def _diameter_dim_mm(
    data: dict[str, Any], hole_ids: list[str], rects: list[dict[str, Any]]
) -> float | None:
    named = set(hole_ids)
    values: list[float] = []
    for dim in data.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        if str(dim.get("type") or "").strip().lower() != "diameter":
            continue
        root = str(dim.get("target") or "").strip().split(".", 1)[0]
        if root and root not in named:
            continue
        try:
            value = float(dim["value"])
        except (KeyError, TypeError, ValueError):
            continue
        fitted = _fit_hole_diameter(value, rects)
        if fitted is not None:
            values.append(fitted)
    return min(values) if values else None


def _attach_named_holes(data: dict[str, Any], ocr_text: str, rects: list[dict[str, Any]]) -> None:
    """Turn dangling ``h1`` / ``ha1`` targets into hole features once a size is known.

    Count comes from the ids the model named. Diameter comes from a diameter
    dimension or from a stated bore (``穴は 13φ``, ``5φ穴``) — never from the
    pitch/margin linears that targeted those ids.
    """
    missing = _dangling_hole_ids(data)
    if not missing:
        return
    dia = _diameter_dim_mm(data, missing, rects) or _stated_bore_mm(ocr_text, rects)
    if dia is None:
        return
    features = [f for f in (data.get("features") or []) if isinstance(f, dict)]
    have = {str(f.get("id")) for f in features}
    for hid in missing:
        if hid in have:
            continue
        # A hole the model SIZED keeps its size. MEASURED 2026-11-27 on 013-260303-4586-HT (.206): `h1.diameter =
        # 25.4` and `h3.diameter = 5`, and the smallest of them went to every id -- the bore became a Ø5. The shared
        # value stays only for an id the answer never sized.
        own = _own_diameter_mm(data, hid, rects)
        features.append({"kind": "hole", "id": hid, "diameter": own if own is not None else dia})
        have.add(hid)
    data["features"] = features


def _own_diameter_mm(data: dict[str, Any], hid: str, rects: list[dict[str, Any]]) -> float | None:
    """The diameter a dimension gives THIS id (a `diameter` dimension on `hid` or `hid.<anything>`), if it fits."""
    for dim in data.get("dimensions") or []:
        if not isinstance(dim, dict) or str(dim.get("type") or "").strip().lower() != "diameter":
            continue
        if str(dim.get("target") or "").strip().split(".", 1)[0] != hid:
            continue
        try:
            fitted = _fit_hole_diameter(float(dim["value"]), rects)
        except (KeyError, TypeError, ValueError):
            continue
        if fitted is not None:
            return fitted
    return None


def _normalize_vision_ir(data: Any, *, ocr_text: str = "") -> Any:
    """Coerce a vision model's near-SketchIR JSON into the strict schema."""
    if not isinstance(data, dict):
        return data

    # ── entities ─────────────────────────────────────────────────────────────
    rects: list[dict[str, Any]] = []
    entities_out: list[dict[str, Any]] = []
    arc_fillets: list[dict[str, Any]] = []  # corner-radius arcs carried as fillet features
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
        elif kind == "path":
            coerced = _coerce_path(item)
            if coerced is None:
                continue
            item = coerced
        elif kind == "arc":
            # Corner-radius callouts (8-R1, 4-R2) often arrive as bare arcs without
            # sweep angles. Such an arc is not a drawable entity — but it IS a
            # fillet: CARRY it as a semantic fillet feature (preserving the radius)
            # instead of dropping it. A complete arc (with angles) stays an entity.
            try:
                radius = float(item.get("radius"))
            except (TypeError, ValueError):
                continue
            if radius <= 0:
                continue
            if item.get("start_angle") is None or item.get("end_angle") is None:
                center = item.get("center") if isinstance(item.get("center"), list) else None
                arc_fillets.append({
                    "kind": "feature",
                    "feature_type": "fillet",
                    "id": str(item.get("id") or f"fillet{len(arc_fillets) + 1}"),
                    "params": {"radius": radius},
                    "center": center,
                    "bbox": item.get("bbox"),
                    "confidence": item.get("confidence"),
                    "source": "vlm",
                    "status": "proposed",
                })
                continue
            if not isinstance(item.get("center"), list):
                item["center"] = [0.0, 0.0]
            item["radius"] = radius
            item["start_angle"] = float(item["start_angle"])
            item["end_angle"] = float(item["end_angle"])
        entities_out.append(item)

    # ── dimensions (processed early: entity geometry backfill reads them) ───
    dimensions_out: list[dict[str, Any]] = []
    for i, d in enumerate(data.get("dimensions") or []):
        if not isinstance(d, dict):
            continue
        raw_type = str(d.get("type", "")).strip().lower()
        mapped = _DIM_TYPE_ALIASES.get(raw_type)
        item = dict(d)
        if mapped is not None:
            item["type"] = mapped
        else:
            # Carry engineering dimension semantics (angular/pitch/chamfer/center
            # distance/…) instead of dropping them — they survive to review and the
            # manufacturing view. The deterministic resolver uses the core three.
            # Preserve an already-classified dim_type (e.g. from the EUD converter);
            # only fall back to raw_type when the payload used the raw name as type.
            existing = str(d.get("dim_type") or "").strip().lower()
            item["type"] = "dimension"
            item["dim_type"] = existing or (raw_type if raw_type != "dimension" else "linear")
        item["id"] = str(item.get("id") or f"d{i + 1}")
        item["target"] = str(item.get("target") or "")
        if item["type"] in ("linear", "diameter", "radius"):
            # Provenance is stamped HERE, unconditionally, and never taken from the
            # model. A model that wrote `"source": "ocr_callout"` on its own reading
            # would be laundering a guess as evidence — the resolver ranks by this
            # field, so the one thing it must never be is self-reported.
            item["source"] = "vlm"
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
            own = _linears_for(e["id"])
            vals = own or all_linears
            if len(vals) >= 2:
                e.setdefault("corner", [0.0, 0.0])
                e["width"], e["height"] = vals[0], vals[1]
                if not own:
                    # Sized from the two largest numbers anywhere in the answer -- a
                    # guess, and the merge ballots it as one (D5).
                    if not isinstance(data.get("metadata"), dict):
                        data["metadata"] = {}
                    data["metadata"].setdefault("extent_backfilled", []).append(e["id"])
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
                # Not a diameter that belongs to ANOTHER declared feature: `radius 9 -> h1`
                # sized an unrelated circle as h1's bore (audit 2026-09-24, B1).
                feature_ids = {
                    str(x.get("id")) for x in (data.get("features") or [])
                    if isinstance(x, dict) and x.get("id")
                }
                dia = next(
                    (float(d["value"]) for d in dimensions_out
                     if d["type"] == "diameter" and d.get("value") is not None
                     and str(d.get("target") or "").split(".")[0] not in feature_ids - {e["id"]}),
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

    # The model often dimensions holes it never created (h1..h9 with features=[]).
    # Attach those as unplaced holes here so the midline layout below can run.
    _attach_named_holes(data, ocr_text, rects)

    # ── features ─────────────────────────────────────────────────────────────
    # Holes stay holes (placement/dedup logic below). Every OTHER engineering
    # feature the model recognised (chamfer/fillet/counterbore/countersink/slot/
    # obround/keyway/pocket/boss/groove/taper/thread/bolt_circle/pattern/…) is
    # CARRIED as a semantic feature with its type/params/bbox/confidence/links —
    # never flattened to a plain hole (the old ``item["kind"]="hole"`` that erased
    # all feature meaning). Carrying a reading is not fabricating geometry.
    features_out: list[dict[str, Any]] = []   # holes only — drive placement + dedup
    semantic_out: list[dict[str, Any]] = list(arc_fillets)  # carried semantic/rect_cutout
    unplaced: list[dict[str, Any]] = []       # holes with no meaningful position
    for i, f in enumerate(data.get("features") or []):
        if not isinstance(f, dict):
            continue
        item = dict(f)
        # WHERE A CENTRE CAME FROM IS ASSERTED BY THE CODE THAT KNOWS, NEVER BY THE ANSWER.
        # The stamp below only filled an EMPTY `position_source`, so an answer that wrote
        # `read` itself -- possible whenever the server does not enforce the grammar --
        # shipped a guess as a reading (audit 2026-09-24, B1). Same rule the dimension
        # `source` has always followed here.
        item.pop("position_source", None)
        raw = str(
            item.get("feature_type") or item.get("kind") or item.get("type") or "hole"
        ).strip().lower()
        item["id"] = str(item.get("id") or f"h{i + 1}")
        if raw in ("hole", "circle", "round", "drill", "through_hole", ""):
            item["kind"] = "hole"
            item.pop("feature_type", None)
            item.pop("type", None)
            if not isinstance(item.get("center"), list):
                item["center"] = list(hole_center) if hole_center else [0.0, 0.0]
                unplaced.append(item)
            features_out.append(item)
        elif raw == "rect_cutout":
            item["kind"] = "rect_cutout"
            item.pop("feature_type", None)
            item.pop("type", None)
            # A window the model placed is placed where the MODEL put it (B3).
            item["position_source"] = "vlm_proposed"
            semantic_out.append(item)
        else:
            item["kind"] = "feature"
            item["feature_type"] = raw
            # Forced, not defaulted: nothing downstream reads `status`, so a non-grammar
            # answer that said `verified` about its own guess was believed. And a slot the
            # model centred is cut where the model put it, which `standing_notes` could
            # not see without a label (audit 2026-09-24, B3).
            item["status"] = "proposed"
            item["source"] = "vlm"
            if isinstance(item.get("center"), list):
                item["position_source"] = "vlm_proposed"
            item.pop("type", None)
            semantic_out.append(item)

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
                    f["position_source"] = "midline_default"
            elif unplaced:
                n = len(unplaced)
                for j, f in enumerate(unplaced):
                    f["center"] = [cx + rw * (j + 1) / (n + 1), cy + rh / 2]
                    f["position_source"] = "midline_default"
            if unplaced:
                clarify = list(data.get("clarify") or [])
                if not any(isinstance(c, dict) and c.get("code") == "hole_position" for c in clarify):
                    # Say the NUMBER and say it is a placeholder. "Hole positions
                    # estimated - review" reads as a small correction; measured on this
                    # corpus a placed centre misses by about a quarter of the part.
                    n_placed = len(features_out) if len(unplaced) == len(features_out) else len(unplaced)
                    clarify.append({
                        "code": "hole_position",
                        "message_en": (
                            f"{n_placed} hole(s) are called for but the drawing does not "
                            "locate them. They are spaced along the plate midline as "
                            "PLACEHOLDERS, not readings — move every one before quoting."
                        ),
                        "message_ja": (
                            f"{n_placed}個の穴が指示されていますが、図面から位置を特定できません。"
                            "板の中心線上に仮配置しています（読み取り値ではありません）— "
                            "見積前に必ず全ての穴位置を修正してください。"
                        ),
                    })
                data["clarify"] = clarify
        except (KeyError, TypeError, ValueError, IndexError):
            pass

    # A CIRCLE profile (disk / flange) got none of the placement above — `if rects`
    # — so every unlabelled bolt hole kept the model's filler [0,0] and the flange's
    # `4-φ10 on P.C.D. 90` never reached the solver that already lays out a pitch
    # circle (3d_4, 2026-09-07). The disk centre is the one place a hole MAY legitimately
    # sit (a centre bore), so exactly one, the largest, keeps it; the rest are solved.
    if not rects and features_out:
        _place_holes_on_circle_profile(
            data, entities_out, features_out, unplaced_ids={id(f) for f in unplaced}
        )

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
    # Holes (placed) + carried semantic/rect_cutout/fillet features.
    data["features"] = features_out + semantic_out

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
            item["op"] = _coerce_op_mode(item)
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
        item["op"] = _coerce_op_mode(item)
        ops_out.append(item)
    data["ops"] = ops_out

    data = _promote_inner_rects_to_cutouts(data)

    # A centre the MODEL supplied is a proposal, not a reading. `position_source`
    # defaults to `read`, which is right for a centre the kernel derived from printed
    # numbers (an expanded bolt circle, a solved pattern) and wrong for one that arrived
    # in the model's answer — measured 2026-09-07, the Qwen3.5-9B places 1 hole of 17
    # within 2 % on complex_drawing_1, and on normaldrawing_1 it returned a single hole
    # at (575, 275), which is that plate's exact centre. Those were reaching the IR, the
    # STEP and the FE labelled `read`, indistinguishable from the four holes the bolt
    # circle genuinely derives from the sheet's own P.C.D.
    #
    # Stamped here, in the one normalizer every vision lane shares, rather than in each.
    for f in data.get("features") or []:
        if isinstance(f, dict) and str(f.get("kind")) == "hole" and not f.get("position_source"):
            f["position_source"] = "vlm_proposed"

    return data


def _rect_area(r: dict[str, Any]) -> float:
    try:
        return float(r["width"]) * float(r["height"])
    except (KeyError, TypeError, ValueError):
        return 0.0


def _rect_inside(inner: dict[str, Any], outer: dict[str, Any], *, margin: float = 1.0) -> bool:
    try:
        ix, iy = float(inner["corner"][0]), float(inner["corner"][1])
        iw, ih = float(inner["width"]), float(inner["height"])
        ox, oy = float(outer["corner"][0]), float(outer["corner"][1])
        ow, oh = float(outer["width"]), float(outer["height"])
    except (KeyError, TypeError, ValueError, IndexError):
        return False
    return (
        ix >= ox - margin
        and iy >= oy - margin
        and ix + iw <= ox + ow + margin
        and iy + ih <= oy + oh + margin
        and _rect_area(inner) < _rect_area(outer) * 0.95
    )


def _promote_inner_rects_to_cutouts(data: dict[str, Any]) -> dict[str, Any]:
    """Multiple rects on one plate → largest is profile, inners become rect_cutout features."""
    rects = [e for e in (data.get("entities") or []) if isinstance(e, dict) and e.get("kind") == "rect"]
    if len(rects) < 2:
        return data
    rects_sorted = sorted(rects, key=_rect_area, reverse=True)
    plate = rects_sorted[0]
    inners = [r for r in rects_sorted[1:] if _rect_inside(r, plate)]
    if not inners:
        return data
    features = list(data.get("features") or [])
    kept_entities = [e for e in (data.get("entities") or []) if e not in inners]
    for i, r in enumerate(inners):
        features.append(
            {
                "kind": "rect_cutout",
                "id": str(r.get("id") or f"cut{i + 1}"),
                "corner": list(r.get("corner") or [0.0, 0.0]),
                "width": float(r["width"]),
                "height": float(r["height"]),
                # The model drew this rectangle where it chose to (B3).
                "position_source": "vlm_proposed",
            }
        )
    data["entities"] = kept_entities
    data["features"] = features
    for op in data.get("ops") or []:
        if isinstance(op, dict) and op.get("kind") == "extrude" and not op.get("profile"):
            op["profile"] = plate.get("id", "plate")
    return data


async def extract_sketch_ir(
    image_path: Path | list[Path],
    *,
    genius_url: str | None = None,
    model: str | None = None,
    backend: str | None = None,
    seed_offset: int = 0,
) -> ValidationResult:
    """Call on-prem vision Worker VLM; validate SketchIR fail-closed.

    ``seed_offset`` (best-of-N) moves the sampling seeds so a second proposal is a
    genuinely different draw; 0 is the greedy first proposal, byte-for-byte as before.
    """
    backend = (backend or vision_backend()).strip().lower()
    if backend in ("ernie", "ernie-vl", "ernie4.5"):
        from extract_sketch_ernie import extract_sketch_ir_ernie

        return await extract_sketch_ir_ernie(
            image_path,
            ernie_url=resolve_vision_url(genius_url),
            model=resolve_vision_model(model),
        )
    if backend in ("genie", "geniesim", "genie-sim"):
        from extract_sketch_genie import extract_sketch_ir_genie

        return await extract_sketch_ir_genie(
            image_path,
            genie_url=resolve_vision_url(genius_url),
            model=resolve_vision_model(model),
        )
    if backend in ("qwen9b", "qwen35", "qwen3.5", "qwen-9b"):
        from extract_sketch_qwen9b import extract_sketch_ir_qwen9b

        return await extract_sketch_ir_qwen9b(
            image_path,
            qwen9b_url=resolve_vision_url(genius_url),
            model=resolve_vision_model(model),
            seed_offset=seed_offset,
        )
    if backend in ("gemma12b", "12b", "vision12b"):
        from gemma12b_auto_warm import ensure_gemma12b_warm

        await ensure_gemma12b_warm(reason="extract_sketch_gemma12b")

    url = resolve_vision_url(genius_url) + "/chat/completions"
    model_name = resolve_vision_model(model)

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _vision_content(USER_PROMPT, image_path),
            },
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        **_thinking_kwargs(),
        **_stability_kwargs(),
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPStatusError as exc:
        paths = _as_image_paths(image_path)
        if len(paths) > 1:
            first_page = await extract_sketch_ir(paths[0], genius_url=genius_url, model=model)
            if first_page.errors:
                first_page.errors.insert(0, f"vision_multi_page_failed: {exc.response.status_code}")
            return first_page
        detail = exc.response.text[:500] if exc.response is not None else str(exc)
        return ValidationResult(ok=False, errors=[f"vision_request_failed: {exc.response.status_code} {detail}"])
    except Exception as exc:  # noqa: BLE001
        paths = _as_image_paths(image_path)
        if len(paths) > 1:
            first_page = await extract_sketch_ir(paths[0], genius_url=genius_url, model=model, backend=backend)
            if first_page.ok or first_page.ir is not None:
                if first_page.errors:
                    first_page.errors.insert(0, f"vision_multi_page_failed: {exc}")
                return first_page
        return ValidationResult(ok=False, errors=[f"vision_request_failed: {exc}"])

    choice = body["choices"][0]
    finish_reason = choice.get("finish_reason")
    message = choice.get("message", {})
    content = _extract_assistant_text(message)

    # The 26B genius deliberates on hard multi-view drawings and can burn the whole
    # token budget on reasoning without ever emitting the JSON (finish_reason=length,
    # content = chain-of-thought). Treat that as an explicit vision failure so the
    # pipeline routes to operator clarify — NOT the OCR-only disk fallback that
    # silently produced a wrong part. Still try to parse in case JSON did land.
    try:
        if not content:
            return ValidationResult(ok=False, errors=["vision_parse_failed: empty model response"])
        from view_crops import count_view_crops

        _paths = _as_image_paths(image_path)
        _crops = count_view_crops(_paths)
        data = _normalize_vision_ir(
            parse_model_json_recorded(
                content, lane="one_shot_vlm", model=model_name, url=url,
                finish_reason=finish_reason, pages=len(_paths) - _crops, crops=_crops,
            )
        )
    except Exception as exc:  # noqa: BLE001
        if finish_reason == "length":
            return ValidationResult(
                ok=False,
                errors=["vision_truncated: model exceeded token budget before emitting JSON"],
            )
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
    image_path: Path | list[Path],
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
                "content": _vision_content(user_text, image_path),
            },
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        **_thinking_kwargs(),
        **_stability_kwargs(),
    }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPStatusError as exc:
        paths = _as_image_paths(image_path)
        if len(paths) > 1:
            first_page = await extract_sketch_ir_redo(
                paths[0],
                prior_ir=prior_ir,
                verify_issues=verify_issues,
                critique=critique,
                genius_url=genius_url,
                model=model,
            )
            if first_page.errors:
                first_page.errors.insert(0, f"vision_redo_multi_page_failed: {exc.response.status_code}")
            return first_page
        detail = exc.response.text[:500] if exc.response is not None else str(exc)
        return ValidationResult(ok=False, errors=[f"vision_redo_failed: {exc.response.status_code} {detail}"])
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_redo_failed: {exc}"])

    try:
        choice = body["choices"][0]
        content = _extract_assistant_text(choice["message"])
        if not content:
            return ValidationResult(ok=False, errors=["vision_redo_failed: empty model response"])
        data = _normalize_vision_ir(
            parse_model_json_recorded(
                content, lane="vlm_redo", model=model_name, url=url,
                finish_reason=choice.get("finish_reason"),
                pages=len(_as_image_paths(image_path)),
            )
        )
    except Exception as exc:  # noqa: BLE001
        return ValidationResult(ok=False, errors=[f"vision_redo_parse_failed: {exc}"])

    data.setdefault("metadata", {})
    if isinstance(data["metadata"], dict):
        data["metadata"]["vision_redo"] = True
    return parse_sketch_ir(data)


def extract_sketch_ir_sync(image_path: Path | list[Path], **kwargs: Any) -> ValidationResult:
    """Sync wrapper for CLI/tests."""
    import asyncio

    return asyncio.run(extract_sketch_ir(image_path, **kwargs))
