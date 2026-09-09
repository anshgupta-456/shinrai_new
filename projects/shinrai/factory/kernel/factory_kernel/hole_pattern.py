"""Evidence-grounded hole-pattern extraction and placement."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from factory_kernel.ocr_alphabet import PHI_CLASS_ANCHORED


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
# `O` and `$` are how OCR spells φ on a bad fax. merge.py's _RE_DIAMETER carries the same
# two, and both readers have to know the same alphabet or a callout is a diameter in one
# place and a bare number in the other. The class is case-sensitive, so a lowercase o is
# never a hole. Measured 2026-09-10 on normaldrawing_1, whose 4-φ13 prints as "$13".
_COUNT_DIA = re.compile(r"(\d+)\s*[-xX×－ー‐–—]\s*" + PHI_CLASS_ANCHORED + r"\s*(\d+(?:\.\d+)?)")
_GRID_DIA = re.compile(r"(\d+)\s*[xX×]\s*(\d+)\s*[-－ー‐–— ]*\s*" + PHI_CLASS_ANCHORED + r"\s*(\d+(?:\.\d+)?)")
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



# ── §4.2 patterns as patterns: a model-emitted bolt_circle / hole_array → holes ──────
#
# The prompt asks the model to state a repeated hole set as ONE feature with what the
# sheet prints (count + P.C.D, or rows/cols + pitch), instead of enumerating N holes —
# which is where the 152-hole runaway came from. Something has to turn that feature back
# into holes, deterministically, from the numbers the model read and nothing else. This
# does, with the same refusals ``solve_hole_centers`` already makes: a grid without a
# pitch, a circle that does not fit the outline, are notes, not inventions.
#
# It expands only when the model did NOT also enumerate the holes (fewer holes than the
# pattern's count): a model that emitted both the pattern and its holes has already
# said where they are, and adding a second set on top would be the duplicate the label
# on the pattern forbids.

PATTERN_FEATURE_TYPES = frozenset({"bolt_circle", "hole_array", "pattern"})


def _num(v: object) -> float | None:
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _profile_frame(ir: dict) -> tuple[str, float, float, float, float] | None:
    """``(kind, x0, y0, w, h)`` of the BASE profile (the first add-op's entity, else the
    first entity): the frame a pattern is placed in. A path/polygon uses its bbox."""
    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    if not entities:
        return None
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    base_id = next((str(o.get("profile")) for o in ops if str(o.get("op") or "add") == "add"), None)
    base = next((e for e in entities if str(e.get("id")) == base_id), entities[0])
    kind = str(base.get("kind") or "")
    if kind == "rect":
        w, h = _num(base.get("width")), _num(base.get("height"))
        c = base.get("corner") or [0.0, 0.0]
        if w and h and w > 0 and h > 0:
            return "rect", float(c[0]), float(c[1]), w, h
        return None
    if kind == "circle":
        d = _num(base.get("diameter"))
        c = base.get("center") or [0.0, 0.0]
        if d and d > 0:
            return "circle", float(c[0]) - d / 2, float(c[1]) - d / 2, d, d
        return None
    pts: list[tuple[float, float]] = []
    if kind == "path":
        s = base.get("start") or [0.0, 0.0]
        pts.append((float(s[0]), float(s[1])))
        for seg in base.get("segments") or []:
            to = seg.get("to") if isinstance(seg, dict) else None
            if isinstance(to, (list, tuple)) and len(to) >= 2:
                pts.append((float(to[0]), float(to[1])))
    elif kind == "polygon":
        for p in base.get("points") or []:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                pts.append((float(p[0]), float(p[1])))
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return kind, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


#: How close a pattern's span must be to a printed number to count as that number.
SPAN_MATCH_TOL = 0.01


def _span_matches_a_dimension(centers: list[tuple[float, float]], ir: dict) -> float | None:
    """The printed dimension a candidate ring's own span reproduces, or ``None``.

    A drawing dimensions where the holes ARE -- the distance across the pattern -- far
    more often than the angle it was rotated to. So a ring whose x- or y-span equals a
    number on the sheet is corroborated BY the sheet; one whose span matches nothing is
    a rotation we chose, and this returns None so the caller refuses it.
    """
    if len(centers) < 2:
        return None
    xs = [c[0] for c in centers]
    ys = [c[1] for c in centers]
    spans = [max(xs) - min(xs), max(ys) - min(ys)]
    for d in (ir.get("dimensions") or []):
        if not isinstance(d, dict):
            continue
        val = _num(d.get("value"))
        if not val or val <= 0:
            continue
        for sp in spans:
            if sp > 0 and abs(sp - val) / val <= SPAN_MATCH_TOL:
                return val
    return None


def expand_pattern_features(ir: dict) -> tuple[dict, list[str]]:
    """Return ``(ir, notes)``; the SAME ``ir`` object when nothing expanded."""
    feats = [f for f in (ir.get("features") or []) if isinstance(f, dict)]
    patterns = [
        f for f in feats
        if str(f.get("kind")) == "feature"
        and str(f.get("feature_type") or "").lower() in PATTERN_FEATURE_TYPES
    ]
    if not patterns:
        return ir, []
    holes = [f for f in feats if str(f.get("kind")) == "hole"]
    frame = _profile_frame(ir)
    notes: list[str] = []
    added: list[dict] = []
    for p in patterns:
        pid = str(p.get("id") or "pattern")
        params = p.get("params") if isinstance(p.get("params"), dict) else {}
        count = int(_num(params.get("count") or params.get("pattern_count")) or 0)
        dia = _num(params.get("hole_dia") or params.get("diameter") or params.get("hole_diameter"))
        rows = int(_num(params.get("rows")) or 1)
        cols = int(_num(params.get("cols")) or 0)
        if count <= 0 and rows * cols > 0:
            count = rows * cols
        if count < 2 or not dia or dia <= 0:
            notes.append(f"{pid}:missing_count_or_diameter")
            continue
        if len(holes) + len(added) >= count:
            notes.append(f"{pid}:already_enumerated")
            continue
        if frame is None:
            notes.append(f"{pid}:no_profile_frame")
            continue
        kind, x0, y0, w, h = frame
        pcd = _num(params.get("pcd") or params.get("pattern_pcd") or params.get("bolt_circle_diameter"))
        centers: list[tuple[float, float]]
        if pcd and pcd > 0:
            c = p.get("center") if isinstance(p.get("center"), (list, tuple)) and len(p.get("center")) >= 2 else None
            cx, cy = (float(c[0]), float(c[1])) if c else (x0 + w / 2, y0 + h / 2)
            stated = _num(params.get("start_angle")) or 0.0
            r = pcd / 2
            hr = dia / 2

            def _ring(angle_deg: float) -> list[tuple[float, float]]:
                a = math.radians(angle_deg)
                return [
                    (cx + r * math.cos(a + 2 * math.pi * i / count),
                     cy + r * math.sin(a + 2 * math.pi * i / count))
                    for i in range(count)
                ]

            def _fits(ring: list[tuple[float, float]]) -> bool:
                if kind == "circle":
                    return r + hr <= w / 2 + 1e-6
                return all(
                    x0 <= x - hr and x + hr <= x0 + w and y0 <= y - hr and y + hr <= y0 + h
                    for x, y in ring
                )

            centers = _ring(stated)
            if not _fits(centers):
                # The P.C.D is a READING off the sheet; the start angle usually is not --
                # it is rarely dimensioned, and the model supplies 0 by default. A
                # symmetric pattern is drawn in one of two orientations, so the only
                # other candidate is half a pitch round. Take it ONLY if it fits AND the
                # sheet dimensions the span it produces, which is the drawing telling us
                # the angle in the way drawings actually do.
                #
                # MEASURED 2026-09-07, easy_drawing_1 sheet 1/6: "4-M8 P.C.D85" on an
                # 80 x 80 flange. At the stated 0 deg the holes land at x = +/-42.5, off a
                # plate 40 wide, and the whole pattern was refused; at 45 deg they land at
                # +/-30.05 and the sheet prints 60.1 twice. Four correct tapped holes
                # instead of none, and not one number invented.
                alt_deg = stated + 180.0 / count
                alt = _ring(alt_deg)
                span = _span_matches_a_dimension(alt, ir)
                if _fits(alt) and span is not None:
                    centers = alt
                    notes.append(f"{pid}:start_angle={alt_deg:g}_from_span_{span:g}")
                else:
                    notes.append(f"{pid}:bolt_circle_outside")
                    continue
        else:
            pat = HolePattern(
                diameter=dia, count=count, rows=max(1, rows), cols=cols or count,
                pitch_x=_num(params.get("pitch_x") or params.get("pitch")),
                pitch_y=_num(params.get("pitch_y")),
                offset_x=_num(params.get("offset_x")), offset_y=_num(params.get("offset_y")),
                centered_x=bool(params.get("centered_x")), centered_y=bool(params.get("centered_y")),
            )
            local, unresolved = solve_hole_centers(pat, width=w, height=h)
            if unresolved or not local:
                notes.append(f"{pid}:{unresolved[0] if unresolved else 'unplaceable'}")
                continue
            centers = [(x0 + x, y0 + y) for x, y in local]
        for i, (x, y) in enumerate(centers, start=1):
            added.append({"kind": "hole", "id": f"{pid}_h{i}", "center": [round(x, 3), round(y, 3)], "diameter": dia})
        notes.append(f"{pid}:expanded={len(centers)}")
    if not added:
        return ir, notes
    out = dict(ir)
    out["features"] = [*feats, *added]
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["pattern_expansion"] = {"added": len(added), "notes": notes}
    out["metadata"] = meta
    return out, notes
