"""Part-family classification from OCR + line/view hints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from enum import Enum

from factory_kernel.merge import parse_ocr_dimensions


class PartFamily(str, Enum):
    PLATE = "plate"
    SHAFT = "shaft"
    L_PROFILE = "l_profile"
    SHEET_METAL_BEND = "sheet_metal_bend"
    MULTI_PART_SHEET = "multi_part_sheet"
    UNKNOWN = "unknown"


_SHAFT = re.compile(
    r"hohlwelle|hollow\s*shaft|\bwelle\b|\bshaft\b|stepped\s*shaft|軸|空心",
    re.IGNORECASE,
)
_BEND = re.compile(
    r"曲げ|ベンド|板金|展開|L型|ブラケット|"
    r"\bbend(?:ing)?\b|\bunfold\b|sheet\s*metal|bracket|flange",
    re.IGNORECASE,
)
_L_PROFILE = re.compile(r"L型|L\s*[-－]?ブラケット|angle\s*bracket|L-profile", re.IGNORECASE)
_MULTI = re.compile(
    r"(?:^|\n)\s*(?:[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2})\s*[\.\)、]\s*[^\n]{1,40}",
    re.MULTILINE,
)


def classify_part_family(
    ocr_text: str,
    *,
    view_count: int = 1,
) -> PartFamily:
    text = ocr_text or ""
    if len(_MULTI.findall(text)) >= 2:
        return PartFamily.MULTI_PART_SHEET
    if _SHAFT.search(text):
        return PartFamily.SHAFT
    dims = parse_ocr_dimensions(text)
    diameters = [d for d in dims if d.kind == "diameter"]
    linears = [d for d in dims if d.kind == "linear"]
    if len(diameters) >= 3 and len(linears) >= 1:
        return PartFamily.SHAFT
    if _BEND.search(text) or _L_PROFILE.search(text):
        if _L_PROFILE.search(text):
            return PartFamily.L_PROFILE
        return PartFamily.SHEET_METAL_BEND
    holes = len([d for d in diameters if 0.8 <= d.value <= 50])
    if holes >= 1 or len(linears) >= 2 or re.search(r"[xX×]", text):
        return PartFamily.PLATE
    if view_count >= 2 and len(linears) >= 2:
        return PartFamily.PLATE
    return PartFamily.UNKNOWN
