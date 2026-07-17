"""Dimension extraction from OCR text (+ optional region bboxes).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from factory_kernel.merge import OcrDimension, parse_ocr_dimensions


@dataclass
class ParsedDimension:
    kind: str
    value: float
    unit: str | None
    source: str
    region_id: str | None = None
    page: int = 1
    bbox: list[float] | None = None
    view_id: str | None = None


def parse_dimensions_from_ocr(
    ocr_text: str,
    regions: list[dict[str, Any]] | None = None,
) -> list[ParsedDimension]:
    """Parse labeled dimensions; optionally attach nearest ingest region id."""
    dims = parse_ocr_dimensions(ocr_text)
    out: list[ParsedDimension] = []
    for d in dims:
        region = _match_region(d, regions or [])
        out.append(
            ParsedDimension(
                kind=d.kind,
                value=d.value,
                unit=d.unit,
                source=d.source,
                region_id=str(region.get("id") or region.get("region_id")) if region else None,
                page=max(1, int(region.get("page") or region.get("page_number") or 1)) if region else 1,
                bbox=list(region.get("bbox")) if region and isinstance(region.get("bbox"), (list, tuple)) else None,
                view_id=str(region.get("view_id")) if region and region.get("view_id") else None,
            )
        )
    return out


def _match_region(dim: OcrDimension, regions: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not regions or not dim.source:
        return None
    needle = dim.source.strip()[:12]
    for reg in regions:
        text = str(reg.get("text") or reg.get("content") or "")
        if needle and needle in text:
            return reg
    return None
