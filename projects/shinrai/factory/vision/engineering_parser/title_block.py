"""Title-block field extraction from OCR text.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from factory_kernel.merge import parse_ocr_dimensions


@dataclass
class TitleBlockInfo:
    thickness: float | None
    material: str | None
    part_name: str | None
    units: str


_RE_MATERIAL = re.compile(
    r"(?:材質|材料|MAT(?:ERIAL)?\.?)\s*[:：]?\s*([A-Za-z0-9\-/]+)",
    re.IGNORECASE,
)
_RE_PART = re.compile(
    r"(?:品名|部品名|PART\s*NAME|名称)\s*[:：]?\s*([^\n]{2,40})",
    re.IGNORECASE,
)


def extract_title_block(ocr_text: str) -> TitleBlockInfo:
    """Pull thickness/material/part name from OCR blob (title-block region heuristic)."""
    dims = parse_ocr_dimensions(ocr_text)
    thicknesses = [d.value for d in dims if d.kind == "thickness"]
    thickness = thicknesses[0] if thicknesses else None

    material = None
    m = _RE_MATERIAL.search(ocr_text or "")
    if m:
        material = m.group(1).strip()

    part_name = None
    p = _RE_PART.search(ocr_text or "")
    if p:
        part_name = p.group(1).strip()

    units = "mm"
    unit_dims = [d.unit for d in dims if d.unit]
    if unit_dims and sum(1 for u in unit_dims if u == "in") > sum(1 for u in unit_dims if u == "mm"):
        units = "in"

    return TitleBlockInfo(
        thickness=thickness,
        material=material,
        part_name=part_name,
        units=units,
    )
