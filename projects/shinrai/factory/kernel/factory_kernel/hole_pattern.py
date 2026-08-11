"""Evidence-grounded hole-pattern extraction and placement."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field


@dataclass
class HolePattern:
    diameter: float | None = None
    count: int = 0
    rows: int = 1
    cols: int = 0
    pitch_x: float | None = None
    pitch_y: float | None = None
    offset_x: float | None = None
    offset_y: float | None = None
    centered_x: bool = False
    centered_y: bool = False
    pcd: float | None = None            # bolt-circle pitch-circle diameter (P.C.D)
    start_angle: float = 0.0            # first bolt angle, degrees
    coordinates: list[tuple[float, float]] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


# の = common JA-OCR misread of handwritten φ (e.g. "2×3-の6", "6-の9").
_COUNT_DIA = re.compile(r"(\d+)\s*[-xX×－]\s*[øØΦφの]\s*(\d+(?:\.\d+)?)")
_GRID_DIA = re.compile(r"(\d+)\s*[xX×]\s*(\d+)\s*[-－ ]*\s*[øØΦφの]\s*(\d+(?:\.\d+)?)")
_PITCH_X = re.compile(r"(?:X\s*(?:pitch|ピッチ)|pitch\s*X)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_Y = re.compile(r"(?:Y\s*(?:pitch|ピッチ)|pitch\s*Y)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_PAIR = re.compile(r"(?:pitch|ピッチ|P)\s*[:＝=]?\s*(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)", re.I)
_PITCH_SINGLE = re.compile(r"(?:pitch|ピッチ|P)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_OFFSET_X = re.compile(r"(?:X\s*(?:offset|オフセット|端面距離)|(?:offset|オフセット)\s*X)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_OFFSET_Y = re.compile(r"(?:Y\s*(?:offset|オフセット|端面距離)|(?:offset|オフセット)\s*Y)\s*[:＝=]?\s*(\d+(?:\.\d+)?)", re.I)
_COORD = re.compile(
    r"(?:hole\s*)?X\s*[:＝=]?\s*(\d+(?:\.\d+)?)\s*[,/ ]+\s*Y\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.I,
)
_CENTER_X = re.compile(r"(?:X\s*(?:centered|symmetric)|左右対称|幅中心|centerline\s*X)", re.I)
_CENTER_Y = re.compile(r"(?:Y\s*(?:centered|symmetric)|上下対称|高さ中心|centerline\s*Y|中心線上)", re.I)
# Bolt-circle / pitch-circle diameter: "P.C.D 80", "PCDø80", "ピッチ円 80", "ボルト円 Ø80".
_PCD = re.compile(r"(?:P\.?\s*C\.?\s*D\.?|ピッチ円|ボルト円)\s*[:＝=]?\s*[øØΦφ]?\s*(\d+(?:\.\d+)?)", re.I)
# Equal angular spacing on a bolt circle (e.g. 60° → 6 holes).
_EQUAL_ANGLE = re.compile(r"(?<![\d.])(15|20|30|45|60|72|90|120)\s*[°度]")


def parse_hole_pattern(text: str) -> HolePattern:
    blob = text or ""
    out = HolePattern()
    grid = _GRID_DIA.search(blob)
    if grid:
        out.rows, out.cols = int(grid.group(1)), int(grid.group(2))
        out.count = out.rows * out.cols
        out.diameter = float(grid.group(3))
        out.evidence.append(grid.group(0))
    else:
        callout = _COUNT_DIA.search(blob)
        if callout:
            out.count = int(callout.group(1))
            out.cols = out.count
            out.diameter = float(callout.group(2))
            out.evidence.append(callout.group(0))

    if out.count <= 0:
        ang = _EQUAL_ANGLE.search(blob)
        if ang:
            deg = float(ang.group(1))
            if deg > 0 and abs(360.0 % deg) < 1e-6:
                n = int(round(360.0 / deg))
                if 2 <= n <= 36:
                    out.count = n
                    out.cols = n
                    out.evidence.append(ang.group(0))

    pair = _PITCH_PAIR.search(blob)
    if pair:
        out.pitch_x, out.pitch_y = float(pair.group(1)), float(pair.group(2))
        out.evidence.append(pair.group(0))
    else:
        px, py = _PITCH_X.search(blob), _PITCH_Y.search(blob)
        if px:
            out.pitch_x = float(px.group(1))
            out.evidence.append(px.group(0))
        if py:
            out.pitch_y = float(py.group(1))
            out.evidence.append(py.group(0))
        if not px and not py:
            single = _PITCH_SINGLE.search(blob)
            if single:
                out.pitch_x = float(single.group(1))
                out.evidence.append(single.group(0))

    ox, oy = _OFFSET_X.search(blob), _OFFSET_Y.search(blob)
    if ox:
        out.offset_x = float(ox.group(1))
        out.evidence.append(ox.group(0))
    if oy:
        out.offset_y = float(oy.group(1))
        out.evidence.append(oy.group(0))
    out.centered_x = bool(_CENTER_X.search(blob))
    out.centered_y = bool(_CENTER_Y.search(blob))
    pcd = _PCD.search(blob)
    if pcd:
        out.pcd = float(pcd.group(1))
        out.evidence.append(pcd.group(0))
    out.coordinates = [(float(m.group(1)), float(m.group(2))) for m in _COORD.finditer(blob)]
    if out.coordinates:
        out.count = len(out.coordinates)
        out.evidence.extend(m.group(0) for m in _COORD.finditer(blob))
    return out


def solve_hole_centers(
    pattern: HolePattern,
    *,
    width: float,
    height: float,
) -> tuple[list[tuple[float, float]], list[str]]:
    """Solve only when every axis is evidence-constrained."""
    if pattern.coordinates:
        valid = [(x, y) for x, y in pattern.coordinates if 0 <= x <= width and 0 <= y <= height]
        return valid, ([] if len(valid) == len(pattern.coordinates) else ["hole_coordinate_outside"])
    # Bolt circle (P.C.D): evenly spaced holes on the pitch circle, centred on the plate.
    if pattern.pcd and pattern.count >= 2 and pattern.diameter is not None:
        r = pattern.pcd / 2
        cx, cy = width / 2, height / 2
        start = math.radians(pattern.start_angle or 0.0)
        centers = [
            (cx + r * math.cos(start + 2 * math.pi * i / pattern.count),
             cy + r * math.sin(start + 2 * math.pi * i / pattern.count))
            for i in range(pattern.count)
        ]
        hr = pattern.diameter / 2
        if any(x - hr < 0 or x + hr > width or y - hr < 0 or y + hr > height for x, y in centers):
            return [], ["bolt_circle_outside"]
        return centers, []
    if pattern.count <= 0 or pattern.diameter is None:
        return [], []

    rows = max(1, pattern.rows)
    cols = pattern.cols or pattern.count
    if rows * cols != pattern.count:
        return [], ["hole_grid_count_mismatch"]
    if cols > 1 and pattern.pitch_x is None:
        return [], ["hole_pitch_x_missing"]
    if rows > 1 and pattern.pitch_y is None:
        return [], ["hole_pitch_y_missing"]

    span_x = (cols - 1) * (pattern.pitch_x or 0)
    span_y = (rows - 1) * (pattern.pitch_y or 0)
    if pattern.offset_x is not None:
        start_x = pattern.offset_x
    elif pattern.centered_x:
        start_x = (width - span_x) / 2
    else:
        return [], ["hole_offset_x_missing"]
    if pattern.offset_y is not None:
        start_y = pattern.offset_y
    elif pattern.centered_y:
        start_y = (height - span_y) / 2
    else:
        return [], ["hole_offset_y_missing"]

    centers = [
        (start_x + col * (pattern.pitch_x or 0), start_y + row * (pattern.pitch_y or 0))
        for row in range(rows)
        for col in range(cols)
    ]
    radius = pattern.diameter / 2
    if any(x - radius < 0 or x + radius > width or y - radius < 0 or y + radius > height for x, y in centers):
        return [], ["hole_pattern_outside"]
    return centers, []

