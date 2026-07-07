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


def parse_dimensions_from_ocr(
    ocr_text: str,
    regions: list[dict[str, Any]] | None = None,
) -> list[ParsedDimension]:
    """Parse labeled dimensions; optionally attach nearest ingest region id."""
    dims = parse_ocr_dimensions(ocr_text)
    out: list[ParsedDimension] = []
    for d in dims:
        region_id = _match_region(d, regions or [])
        out.append(
            ParsedDimension(
                kind=d.kind,
                value=d.value,
                unit=d.unit,
                source=d.source,
                region_id=region_id,
            )
        )
    return out


def _match_region(dim: OcrDimension, regions: list[dict[str, Any]]) -> str | None:
    if not regions or not dim.source:
        return None
    needle = dim.source.strip()[:12]
    for reg in regions:
        text = str(reg.get("text") or reg.get("content") or "")
        if needle and needle in text:
            rid = reg.get("id") or reg.get("region_id")
            return str(rid) if rid else None
    return None
