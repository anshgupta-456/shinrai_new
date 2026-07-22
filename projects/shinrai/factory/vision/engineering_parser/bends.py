"""Bend / L-profile inference from OCR dimension labels.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from factory_kernel.merge import parse_ocr_dimensions


@dataclass
class BendSpec:
    angle_deg: float
    radius: float
    leg_a: float
    leg_b: float
    thickness: float


_RE_ANGLE = re.compile(
    r"(?:曲げ角|ベンド角|angle)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*°?",
    re.IGNORECASE,
)
_RE_ANGLE_BARE = re.compile(r"(\d{2,3})\s*°")


def infer_bend_spec(ocr_text: str) -> BendSpec | None:
    """Infer L-bracket / sheet-metal bend parameters from OCR."""
    dims = parse_ocr_dimensions(ocr_text)
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)
    thicknesses = [d.value for d in dims if d.kind == "thickness"]
    radii = [d.value for d in dims if d.kind == "radius"]

    if len(linears) < 2:
        return None

    leg_a, leg_b = linears[0], linears[1]
    thickness = thicknesses[0] if thicknesses else (linears[2] if len(linears) >= 3 else 2.0)
    radius = radii[0] if radii else max(thickness, 1.0)

    angle = 90.0
    m = _RE_ANGLE.search(ocr_text or "")
    if m:
        angle = float(m.group(1))
    else:
        m2 = _RE_ANGLE_BARE.search(ocr_text or "")
        if m2:
            val = float(m2.group(1))
            if 30 <= val <= 135:
                angle = val

    if leg_a <= 0 or leg_b <= 0 or thickness <= 0:
        return None
    return BendSpec(
        angle_deg=angle,
        radius=radius,
        leg_a=leg_a,
        leg_b=leg_b,
        thickness=thickness,
    )
