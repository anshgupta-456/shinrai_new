"""Merge vision SketchIR with deterministic OCR dimension readings.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Doctrine (SHINRAI TRUST): ingest/OCR owns labeled *numbers*; vision owns
topology (entities, hole placement, extrude intent). OCR wins on numeric
conflicts when the label is explicit (φ, R, t=, mm, in).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from factory_kernel.ir import ClarifyItem, parse_sketch_ir

# JA + EN dimension label patterns (hand-drawn sketches)
_RE_DIAMETER = re.compile(
    r"(?:φ|Φ|ø|Ø|直径|DIA\.?|D\s*[=:]?\s*|[O0]\s+(?=\d))(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_RADIUS = re.compile(
    r"(?:R\s*[=:]?\s*|半径\s*)(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
# [tłⅠ†] covers common OCR misreads of a handwritten "t" glyph
_RE_THICKNESS = re.compile(
    r"(?:[tłⅠ†]\s*[=:]?\s*|厚\s*[=:]?\s*)(\d+(?:\.\d+)?)\s*(mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_LINEAR = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(mm|in|\"|″)(?![\d.])",
    re.IGNORECASE,
)
_RE_WXH_PLATE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)(?:\s*(?:mm|in|\"|″))?",
    re.IGNORECASE,
)
_RE_BARE_NUMBER = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(?![\d.])")
_BUSINESS_FORM_RE = re.compile(
    r"見積|回答|注文|発注|連絡書|株式会社|有限会社|TEL|FAX|E-?mail|No\.?|依頼|納期|御中",
    re.IGNORECASE,
)


@dataclass
class OcrDimension:
    kind: str  # diameter | radius | linear | thickness
    value: float
    unit: str | None
    source: str


def _norm_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    r = raw.lower().strip()
    if r in {"mm", "millimeter", "millimeters"}:
        return "mm"
    if r in {"in", '"', "″", "inch", "inches"}:
        return "in"
    return None


def parse_ocr_dimensions(text: str) -> list[OcrDimension]:
    """Extract labeled dimensions from ingest OCR text."""
    # European decimal comma → dot for numeric parsing
    normalized = re.sub(r"(\d),(\d)", r"\1.\2", text)
    dims: list[OcrDimension] = []
    seen: set[tuple[str, float]] = set()

    def add(kind: str, value: float, unit: str | None, source: str) -> None:
        key = (kind, round(value, 4))
        if key in seen:
            return
        seen.add(key)
        dims.append(OcrDimension(kind=kind, value=value, unit=unit, source=source))

    for m in _RE_DIAMETER.finditer(normalized):
        add("diameter", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_RADIUS.finditer(normalized):
        add("radius", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_THICKNESS.finditer(normalized):
        add("thickness", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    for m in _RE_LINEAR.finditer(normalized):
        add("linear", float(m.group(1)), _norm_unit(m.group(2)), m.group(0))
    # Plate W×H callouts without explicit unit (e.g. "120 x 80" or "120×80")
    for m in _RE_WXH_PLATE.finditer(normalized):
        add("linear", float(m.group(1)), None, m.group(0))
        add("linear", float(m.group(2)), None, m.group(0))

    if not dims and not _BUSINESS_FORM_RE.search(normalized):
        for m in _RE_BARE_NUMBER.finditer(normalized):
            val = float(m.group(1))
            if 0.5 <= val <= 5000:
                add("linear", val, None, m.group(0))
    return dims


def _ocr_unit_hint(dims: list[OcrDimension]) -> str | None:
    units = [d.unit for d in dims if d.unit]
    if not units:
        return None
    mm_count = sum(1 for u in units if u == "mm")
    in_count = sum(1 for u in units if u == "in")
    if mm_count >= in_count:
        return "mm"
    return "in"


def _apply_ocr_to_ir(data: dict[str, Any], ocr_dims: list[OcrDimension]) -> tuple[dict[str, Any], list[ClarifyItem]]:
    """Merge OCR readings into vision-proposed SketchIR."""
    clarify: list[ClarifyItem] = []
    merged = dict(data)
    entities = list(merged.get("entities") or [])
    features = list(merged.get("features") or [])
    dimensions = list(merged.get("dimensions") or [])
    ops = list(merged.get("ops") or [])

    unit_hint = _ocr_unit_hint(ocr_dims)
    if unit_hint and merged.get("units") not in ("mm", "in"):
        merged["units"] = unit_hint

    diameters = [d for d in ocr_dims if d.kind == "diameter"]
    linears = [d for d in ocr_dims if d.kind == "linear"]
    thicknesses = [d for d in ocr_dims if d.kind == "thickness"]
    radii = [d for d in ocr_dims if d.kind == "radius"]

    # Rect width/height from two largest distinct linears (common plate sketches)
    rects = [e for e in entities if e.get("kind") == "rect"]
    if rects and len(linears) >= 2:
        r = rects[0]
        vals = sorted({d.value for d in linears}, reverse=True)
        if len(vals) >= 2:
            w, h = vals[0], vals[1]
            if float(r.get("width", 0)) != w:
                r["width"] = w
            if float(r.get("height", 0)) != h:
                r["height"] = h
            dimensions.extend(
                [
                    {"type": "linear", "id": "ocr_w", "value": w, "target": f"{r['id']}.w"},
                    {"type": "linear", "id": "ocr_h", "value": h, "target": f"{r['id']}.h"},
                ]
            )

    # Hole / circle diameters from φ labels — OCR owns the number (TRUST); prefer smallest plausible φ.
    if diameters:
        plausible = [d.value for d in diameters if 0.8 <= d.value <= 50.0]
        dval = min(plausible) if plausible else diameters[0].value
        holes = [f for f in features if f.get("kind") == "hole"]
        if holes:
            holes[0]["diameter"] = dval
            dimensions.append(
                {"type": "diameter", "id": "ocr_hole_d", "value": dval, "target": holes[0]["id"]}
            )
        elif rects:
            # Vision missed the hole but OCR found φ — inject centred hole on first plate
            r = rects[0]
            try:
                cx, cy = (r.get("corner") or [0.0, 0.0])[:2]
                center = [float(cx) + float(r["width"]) / 2, float(cy) + float(r["height"]) / 2]
            except (KeyError, TypeError, ValueError):
                center = [0.0, 0.0]
            hid = "h1"
            features.append({"kind": "hole", "id": hid, "center": center, "diameter": dval})
            dimensions.append(
                {"type": "diameter", "id": "ocr_hole_d", "value": dval, "target": hid}
            )
        circles = [e for e in entities if e.get("kind") == "circle"]
        if circles:
            circles[0]["diameter"] = dval

    # Extrude height from t= labels
    if thicknesses and ops:
        for op in ops:
            if op.get("kind") == "extrude":
                op["height"] = thicknesses[0].value

    if radii and not diameters:
        clarify.append(
            ClarifyItem(
                code="radius_diameter",
                message_en="OCR found radius (R) labels — confirm diameter vs radius for holes/circles.",
                message_ja="OCRが半径（R）ラベルを検出しました。直径か半径か確認してください。",
            )
        )

    merged["entities"] = entities
    merged["features"] = features
    merged["dimensions"] = dimensions
    merged["ops"] = ops
    if clarify:
        merged["clarify"] = [*(merged.get("clarify") or []), *[c.model_dump() for c in clarify]]
    return merged, clarify


def merge_sketch_ir(vision_data: dict[str, Any], ingest_payload: dict[str, Any]) -> dict[str, Any]:
    """Combine vision SketchIR with ingest OCR text/regions."""
    chunks = ingest_payload.get("chunks") or []
    text = "\n".join(str(c.get("content") or c.get("text") or "") for c in chunks)
    ocr_dims = parse_ocr_dimensions(text)
    merged, _ = _apply_ocr_to_ir(vision_data, ocr_dims)
    merged.setdefault("metadata", {})
    if isinstance(merged["metadata"], dict):
        merged["metadata"]["ocr_text"] = text[:4000]
        merged["metadata"]["ocr_dim_count"] = len(ocr_dims)
        merged["metadata"]["hybrid"] = True
        ingest_meta = ingest_payload.get("metadata")
        if isinstance(ingest_meta, dict):
            lane = ingest_meta.get("doc_markdown_lane")
            if lane:
                merged["metadata"]["doc_markdown_lane"] = lane
                fugu = merged["metadata"].setdefault("fugu", {})
                if isinstance(fugu, dict):
                    fugu["doc_lane"] = lane
            doc_md = ingest_meta.get("doc_markdown")
            if isinstance(doc_md, dict):
                merged["metadata"]["doc_markdown"] = doc_md
    return merged
