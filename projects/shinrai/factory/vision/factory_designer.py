"""Factory Designer Agent — multi-page PDF → ManufacturingBrief → fused SketchIR.

Reads ALL pages via OCR, plans which geometry page to model, merges document
requirements (material, qty, thickness, hole pattern) into SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from factory_kernel.document_context import parse_document_context, score_page_for_drawing
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.merge import parse_ocr_dimensions

DEFAULT_DESIGNER_URL = os.environ.get(
    "FACTORY_DESIGNER_URL",
    os.environ.get("FACTORY_QA_URL", os.environ.get("FACTORY_GENIUS_URL", "http://127.0.0.1:8003/v1")),
).rstrip("/")
DEFAULT_DESIGNER_MODEL = os.environ.get(
    "FACTORY_DESIGNER_MODEL", os.environ.get("FACTORY_QA_MODEL", "shinrai-genius")
)
DESIGNER_TIMEOUT = float(os.environ.get("FACTORY_DESIGNER_TIMEOUT", "45"))

_HOLE_COUNT = re.compile(
    r"(\d+)\s*[-×xX*]\s*(?:φ|Ø|Φ|ø|直径|DIA\.?)|(?:φ|Ø)\s*(\d+(?:\.\d+)?)\s*(?:×|x|X)\s*(\d+)",
    re.IGNORECASE,
)
_HOLE_DIA = re.compile(r"(?:φ|Ø|Φ|ø|直径)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


@dataclass
class PageCatalogEntry:
    page: int
    score: float
    excerpt: str


@dataclass
class ManufacturingBrief:
    primary_geometry_page: int = 1
    target_part_description: str = ""
    material: str = ""
    quantity: int | None = None
    thickness_mm: float | None = None
    plate_width_mm: float | None = None
    plate_height_mm: float | None = None
    hole_count: int | None = None
    hole_diameter_mm: float | None = None
    hole_pattern: str = "unknown"
    summary_en: str = ""
    summary_ja: str = ""
    confidence: float = 0.0
    source: str = "heuristic"
    page_catalog: list[PageCatalogEntry] = field(default_factory=list)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "primary_geometry_page": self.primary_geometry_page,
            "target_part_description": self.target_part_description,
            "material": self.material,
            "quantity": self.quantity,
            "thickness_mm": self.thickness_mm,
            "plate_width_mm": self.plate_width_mm,
            "plate_height_mm": self.plate_height_mm,
            "hole_count": self.hole_count,
            "hole_diameter_mm": self.hole_diameter_mm,
            "hole_pattern": self.hole_pattern,
            "summary_en": self.summary_en,
            "summary_ja": self.summary_ja,
            "confidence": self.confidence,
            "source": self.source,
            "page_scores": [
                {"page": e.page, "score": round(e.score, 2), "excerpt": e.excerpt[:200]}
                for e in self.page_catalog
            ],
        }


def designer_enabled() -> bool:
    return os.environ.get("FACTORY_DESIGNER", "1") != "0"


def build_page_catalog(ocr_text: str, page_count: int) -> list[PageCatalogEntry]:
    import re as _re

    parts = _re.split(r"<PAGE>\s*", ocr_text or "", flags=_re.IGNORECASE)
    if len(parts) < page_count:
        parts = [ocr_text or ""] * page_count
    catalog: list[PageCatalogEntry] = []
    for i in range(page_count):
        text = parts[i].strip() if i < len(parts) else ""
        catalog.append(
            PageCatalogEntry(
                page=i + 1,
                score=score_page_for_drawing(text),
                excerpt=text[:1200],
            )
        )
    catalog.sort(key=lambda e: (e.score, -e.page), reverse=True)
    return catalog


def _heuristic_brief(
    ocr_text: str,
    page_count: int,
    *,
    source_name: str = "",
) -> ManufacturingBrief:
    catalog = build_page_catalog(ocr_text, page_count)
    best = catalog[0] if catalog else PageCatalogEntry(page=1, score=0.0, excerpt="")
    ctx = parse_document_context(ocr_text, source_path=source_name)
    dims = parse_ocr_dimensions(ocr_text)
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    thicknesses = [d.value for d in dims if d.kind == "thickness"]
    diameters = [d.value for d in dims if d.kind == "diameter"]

    hole_count: int | None = None
    for m in _HOLE_COUNT.finditer(ocr_text or ""):
        try:
            hole_count = int(m.group(1) or m.group(3) or 0) or hole_count
        except (TypeError, ValueError):
            pass
    if hole_count is None:
        hole_count = len(_HOLE_DIA.findall(ocr_text or "")) or None
        if hole_count is not None and hole_count < 2:
            hole_count = None

    hole_dia = diameters[0] if diameters else None
    if hole_dia is None:
        dm = _HOLE_DIA.search(ocr_text or "")
        if dm:
            hole_dia = float(dm.group(1))

    pw = linears[0] if len(linears) >= 1 else None
    ph = linears[1] if len(linears) >= 2 else None

    return ManufacturingBrief(
        primary_geometry_page=best.page,
        target_part_description=ctx.part_name or Path(source_name).stem,
        material=ctx.material,
        quantity=ctx.quantity,
        thickness_mm=ctx.thickness_mm or (thicknesses[0] if thicknesses else None),
        plate_width_mm=pw,
        plate_height_mm=ph,
        hole_count=hole_count,
        hole_diameter_mm=hole_dia,
        hole_pattern="linear" if hole_count and hole_count >= 2 else "unknown",
        summary_en=ctx.spec_context()[:500],
        summary_ja=ctx.spec_context()[:500],
        confidence=0.55 if page_count > 1 else 0.75,
        source="heuristic",
        page_catalog=catalog,
    )


_DESIGNER_SYSTEM = """You are the SHINRAI Factory Designer. A multi-page manufacturing PDF was OCR'd.
Return ONLY compact JSON:
{"primary_geometry_page":1,"target_part_description":"","material":"","quantity":null,
"thickness_mm":null,"plate_width_mm":null,"plate_height_mm":null,"hole_count":null,
"hole_diameter_mm":null,"hole_pattern":"linear"|"grid"|"unknown",
"summary_en":"","summary_ja":"","confidence":0.0-1.0}
Rules:
- primary_geometry_page = 1-based index of the MAIN machinable part drawing (not cover letter).
- Read material/qty/thickness from forms on ANY page.
- hole_count from patterns like 6-φ7 or hole callouts on the drawing page.
- JSON only."""


async def plan_manufacturing_brief(
    ocr_text: str,
    *,
    page_count: int,
    source_name: str = "",
) -> ManufacturingBrief:
    """Genius Designer plan with deterministic heuristic fallback."""
    fallback = _heuristic_brief(ocr_text, page_count, source_name=source_name)
    if page_count <= 1 or not designer_enabled():
        return fallback

    catalog = fallback.page_catalog
    page_lines = "\n".join(
        f"page {e.page} score={e.score:.1f}: {e.excerpt[:400]}" for e in catalog[:8]
    )
    user = (
        f"filename: {source_name or 'unknown'}\n"
        f"page_count: {page_count}\n"
        f"page_index:\n{page_lines}\n\n"
        f"full_ocr_excerpt:\n{(ocr_text or '')[:6000]}"
    )
    payload: dict[str, Any] = {
        "model": DEFAULT_DESIGNER_MODEL,
        "messages": [
            {"role": "system", "content": _DESIGNER_SYSTEM},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 512,
        "reasoning_effort": "none",
    }
    try:
        async with httpx.AsyncClient(timeout=DESIGNER_TIMEOUT) as client:
            resp = await client.post(f"{DEFAULT_DESIGNER_URL}/chat/completions", json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"].get("content") or "{}"
        parsed = json.loads(content)
        page = int(parsed.get("primary_geometry_page") or fallback.primary_geometry_page)
        page = max(1, min(page, page_count))
        return ManufacturingBrief(
            primary_geometry_page=page,
            target_part_description=str(
                parsed.get("target_part_description") or fallback.target_part_description
            ),
            material=str(parsed.get("material") or fallback.material),
            quantity=parsed.get("quantity") if parsed.get("quantity") is not None else fallback.quantity,
            thickness_mm=_f(parsed.get("thickness_mm")) or fallback.thickness_mm,
            plate_width_mm=_f(parsed.get("plate_width_mm")) or fallback.plate_width_mm,
            plate_height_mm=_f(parsed.get("plate_height_mm")) or fallback.plate_height_mm,
            hole_count=int(parsed["hole_count"]) if parsed.get("hole_count") is not None else fallback.hole_count,
            hole_diameter_mm=_f(parsed.get("hole_diameter_mm")) or fallback.hole_diameter_mm,
            hole_pattern=str(parsed.get("hole_pattern") or fallback.hole_pattern),
            summary_en=str(parsed.get("summary_en") or fallback.summary_en),
            summary_ja=str(parsed.get("summary_ja") or fallback.summary_ja),
            confidence=float(parsed.get("confidence") or 0.7),
            source="designer",
            page_catalog=catalog,
        )
    except Exception:
        return fallback


def _f(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def select_geometry_pages(
    vision_images: list[Path] | None,
    brief: ManufacturingBrief,
    *,
    max_pages: int = 1,
) -> list[Path]:
    if not vision_images:
        return []
    idx = brief.primary_geometry_page - 1
    if 0 <= idx < len(vision_images):
        primary = vision_images[idx]
        if max_pages <= 1:
            return [primary]
        rest = [p for i, p in enumerate(vision_images) if i != idx]
        return [primary, *rest[: max_pages - 1]]
    return vision_images[:max_pages]


def apply_designer_fusion(
    ir: dict[str, Any],
    brief: ManufacturingBrief,
    ocr_text: str = "",
) -> dict[str, Any]:
    """Merge ManufacturingBrief requirements into SketchIR before normalize/verify."""
    out = dict(ir)
    entities = list(out.get("entities") or [])
    features = list(out.get("features") or [])
    ops = list(out.get("ops") or [])
    dims = list(out.get("dimensions") or [])

    rects = [e for e in entities if isinstance(e, dict) and e.get("kind") == "rect"]
    if not rects and brief.plate_width_mm and brief.plate_height_mm:
        entities.append(
            {
                "kind": "rect",
                "id": "plate",
                "corner": [0.0, 0.0],
                "width": brief.plate_width_mm,
                "height": brief.plate_height_mm,
            }
        )
        rects = entities[-1:]
    elif rects:
        r = rects[0]
        if brief.plate_width_mm:
            r["width"] = brief.plate_width_mm
        if brief.plate_height_mm:
            r["height"] = brief.plate_height_mm

    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    target_n = brief.hole_count
    dia = brief.hole_diameter_mm
    if target_n and target_n > 0:
        while len(holes) < target_n:
            hid = f"h{len(holes) + 1}"
            holes.append({"kind": "hole", "id": hid, "center": [0.0, 0.0], "diameter": dia or 7.0})
        holes = holes[:target_n]
        if dia:
            for h in holes:
                h["diameter"] = dia
        features = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
        features.extend(holes)

    if brief.thickness_mm:
        found = False
        for op in ops:
            if isinstance(op, dict) and op.get("kind") == "extrude":
                op["height"] = brief.thickness_mm
                if not op.get("profile") and rects:
                    op["profile"] = rects[0].get("id", "plate")
                found = True
        if not found and rects:
            ops.append(
                {
                    "kind": "extrude",
                    "profile": rects[0].get("id", "plate"),
                    "height": brief.thickness_mm,
                }
            )

    out["entities"] = entities
    out["features"] = features
    out["ops"] = ops
    out["dimensions"] = dims
    out.setdefault("metadata", {})
    if isinstance(out["metadata"], dict):
        out["metadata"]["designer_brief"] = brief.to_metadata()
        if brief.summary_en:
            out["metadata"]["designer_summary_en"] = brief.summary_en
        if brief.summary_ja:
            out["metadata"]["designer_summary_ja"] = brief.summary_ja
    out, notes = normalize_holes_in_plate(out)
    if notes:
        clarify = list(out.get("clarify") or [])
        clarify.extend(notes)
        out["clarify"] = clarify
    return out
