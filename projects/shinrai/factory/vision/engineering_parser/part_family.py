"""Part-family classification from OCR + line/view hints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from enum import Enum

from factory_kernel.merge import parse_ocr_dimensions


class PartFamily(str, Enum):
    PLATE = "plate"
    DISK = "disk"
    SHAFT = "shaft"
    L_PROFILE = "l_profile"
    SHEET_METAL_BEND = "sheet_metal_bend"
    HOPPER = "hopper"
    TRAY = "tray"
    MULTI_PART_SHEET = "multi_part_sheet"
    UNKNOWN = "unknown"


from factory_kernel.verify import SHAFT_PATTERN as _SHAFT_PATTERN  # noqa: E402 -- one definition

# 軸受 (bearing), 2軸 (2-axis), a fit's "shaft" tolerance and the like are not shafts;
# see `verify.SHAFT_KANJI` / `SHAFT_PATTERN`.
_SHAFT = re.compile(_SHAFT_PATTERN, re.IGNORECASE)
# Circular flange / disk — must win over sheet-metal "flange" bend heuristics.
_DISK = re.compile(
    r"フランジ|円板|円盤|円フランジ|\bflange\b|\bdisk\b|\bdisc\b|"
    r"P\.?\s*C\.?\s*D\.?|ピッチ円|ボルト円",
    re.IGNORECASE,
)
_BEND = re.compile(
    r"曲げ|ベンド|板金|展開|L型|ブラケット|"
    r"\bbend(?:ing)?\b|\bunfold\b|sheet\s*metal|\bbrackets?\b",
    re.IGNORECASE,
)
_L_PROFILE = re.compile(r"L型|L\s*[-－]?ブラケット|angle\s*bracket|L-profile", re.IGNORECASE)
_HOPPER = re.compile(r"ホッパー|hopper|シュート|chute|transition", re.IGNORECASE)
# `pan\b` used to match the TAIL of "Japan". The producer stamp
# "SHRISTYVERSE G.K (JAPAN)" is emitted into every doc-lane markdown, and the customers
# are Japanese companies — (株)パウダリング・ジャパン on this very drawing — so EVERY
# document classified as a formed TRAY. MEASURED 2026-09-11 on 407-260624-1798-HX-CAD-407:
# a flat 1394 x 654 x 4t SUS304 blank, read correctly by the VLM down to the last
# dimension, was then built as a 4 mm L-angle cross-section extruded 259 mm — a sliver
# the operator could not even see in the viewer.
# Bare `tray` had the same shape of defect ("be-tray-al"), as did bare `bracket`.
_TRAY = re.compile(r"トレイ|\btrays?\b|\bpans?\b|受け皿", re.IGNORECASE)
#: A numbered LIST ITEM: a numeral, a separator, and then WORDS. Two guards, both
#: measured. `50.0` at the start of a line is a dimension, not item 50 -- the separator
#: may not be a decimal point (`(?!\d)`). And what follows must carry a letter or a
#: CJK character: `40.  ----` is a ruler in an ASCII table, not a part. MEASURED
#: 2026-09-13 on 590-260625-9253-MH: the doc lane's markdown for a one-part plate
#: matched `50.0`, `40.  -`, `40.  -`, the sheet was classed multi-part, and Pipeline
#: A returned no plate at all. The 4,000-character copy a job stores held only one of
#: the three, which is why the classifier looked right on the record and was not.
_MULTI = re.compile(
    r"(?:^|\n)\s*(?:[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2})\s*[\.\)、](?!\d)\s*"
    r"(?=[^\n]{0,12}[A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff])[^\n]{1,40}",
    re.MULTILINE,
)
_MULTI_MARKDOWN = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]")
_PLATE_WXH = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s*[xX×]\s*\d+(?:\.\d+)?", re.IGNORECASE)


def _looks_like_disk(text: str, diameters: list, linears: list) -> bool:
    """Concentric φ callouts / PCD / flange keywords → circular plate, not shaft/bend."""
    if _DISK.search(text):
        return True
    large = sorted({float(d.value) for d in diameters if float(d.value) > 50.0}, reverse=True)
    holes = [d for d in diameters if 0.8 <= float(d.value) <= 50.0]
    # φ100 / φ62 / φ59 style outlines with bolt holes and no clear W×H plate envelope.
    if len(large) >= 2 and holes and not _PLATE_WXH.search(text):
        return True
    if len(large) >= 2 and re.search(r"\d+\s*[-xX×]\s*[øØΦφ]", text) and not _PLATE_WXH.search(text):
        return True
    # Diameter-dominant drawing with few linears (thickness only) — not a rect plate.
    if len(large) >= 1 and len(diameters) >= 2 and len(linears) <= 2 and not _PLATE_WXH.search(text):
        if re.search(r"[øØΦφ]|直径", text):
            return True
    return False


def classify_part_family(
    ocr_text: str,
    *,
    view_count: int = 1,
) -> PartFamily:
    text = ocr_text or ""
    if len(_MULTI.findall(text)) >= 2 or len(set(_MULTI_MARKDOWN.findall(text))) >= 2:
        # Never guess which labeled item the operator wants. Selection/split is a
        # hard prerequisite; the selected excerpt is classified again afterward.
        return PartFamily.MULTI_PART_SHEET
    dims = parse_ocr_dimensions(text)
    diameters = [d for d in dims if d.kind == "diameter"]
    linears = [d for d in dims if d.kind == "linear"]
    # Disk/flange before shaft: concentric φ drawings used to become shafts or bends.
    if _looks_like_disk(text, diameters, linears) and not _SHAFT.search(text):
        return PartFamily.DISK
    if _SHAFT.search(text):
        return PartFamily.SHAFT
    if _HOPPER.search(text):
        return PartFamily.HOPPER
    if _TRAY.search(text):
        return PartFamily.TRAY
    # Hole/view diameters on plate/panel drawings must not force shaft.
    if len(diameters) >= 3 and len(linears) >= 1 and not (_BEND.search(text) or _L_PROFILE.search(text)):
        if not re.search(r"パネル|平板|プレート|plate|panel|t\s*=\s*[\d.]+", text, re.I):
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
