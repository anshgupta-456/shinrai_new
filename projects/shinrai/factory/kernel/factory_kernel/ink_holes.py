"""Holes from the ink, at the scale the dimension lines established — ink lane, slice three.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Pipeline A places holes only from text — a count, a pitch, an offset, a P.C.D — and
on most real sheets the positions are DRAWN, not tabulated, so the plate came out with
`hole_pattern_unresolved` and no holes. `ink_faces` finds each hole as a circular face
inside the part's face; `dimension_binding` now knows millimetres per pixel. Together
they say where each hole is and how big, in the plate's own frame, from the drawing.

WHAT. Pixel circles → millimetre holes: centres relative to the outline's centreline
box, y flipped to the kernel's y-up frame, diameters corrected from the stroke's inner
edge to its centreline. A printed callout (``4-φ9``) is the authority on the diameter
when the ink agrees with it within a band (invariant #2: OCR owns numbers); the count is
compared and a mismatch is a note the operator sees, never a silent pick.

WHAT IT IS NOT. Not a detector (that is ``ink_faces``), not a scale (that is
``dimension_binding``), and not a substitute for a solvable pattern: when the sheet's
text places the holes exactly, that wins and the ink is only compared. Positions carry
``source: cv`` — measured from pixels — and rank below a printed number.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from factory_kernel.hole_pattern import parse_hole_pattern

#: The ink's diameter agrees with a printed φ within this relative band.
DIAMETER_MATCH_REL = 0.15
#: Below this the "hole" is a glyph counter or a dot; above, a bore that is the part.
MIN_DIAMETER_MM = 1.0
#: An inner radius under this many pixels is not a drawn circle at any DPI we render;
#: judged BEFORE the stroke correction, which would inflate a dot into a hole.
MIN_RADIUS_PX = 2.0


@dataclass(frozen=True)
class InkHolePx:
    """What ``ink_faces`` reports: page-normalised centre, pixel radius of the inner edge."""

    center_norm: tuple[float, float]
    radius_px: float
    circularity: float


@dataclass
class InkHoles:
    features: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    px_per_mm: float | None = None
    callout_count: int = 0
    callout_diameter: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": len(self.features),
            "px_per_mm": round(self.px_per_mm, 5) if self.px_per_mm else None,
            "callout_count": self.callout_count,
            "callout_diameter": self.callout_diameter,
            "notes": list(self.notes),
            # Each hole's size and where the size came from, kept on the record because a
            # hole feature has no field for it (standing_notes K5 reads this).
            "measured": [
                {"id": f.get("id"), "diameter": f.get("diameter"),
                 "diameter_source": f.get("diameter_source")}
                for f in self.features if isinstance(f, dict)
            ],
        }


def holes_from_ink(
    holes_px: Iterable[InkHolePx],
    *,
    frame_px: tuple[float, float, float, float],
    page_px: tuple[float, float],
    px_per_mm: float | None,
    stroke_px: float = 0.0,
    ocr_text: str = "",
) -> InkHoles:
    """Pixel circles inside ``frame_px`` (the outline's CENTRELINE box) → hole features
    in the plate's mm frame. Never raises; no scale means no holes and a note."""
    out = InkHoles(px_per_mm=px_per_mm)
    pattern = parse_hole_pattern(ocr_text or "")
    out.callout_count = int(pattern.count or 0)
    out.callout_diameter = float(pattern.diameter) if pattern.diameter else None

    holes = list(holes_px)
    if not holes:
        out.notes.append("no_ink_holes")
        return out
    if not px_per_mm or px_per_mm <= 0:
        out.notes.append("no_scale")
        return out
    x0, y0, x1, y1 = frame_px
    pw, ph = page_px
    if x1 <= x0 or y1 <= y0 or pw <= 0 or ph <= 0:
        out.notes.append("bad_frame")
        return out

    snapped = 0
    for i, h in enumerate(sorted(holes, key=lambda c: (c.center_norm[1], c.center_norm[0])), start=1):
        cx_px, cy_px = h.center_norm[0] * pw, h.center_norm[1] * ph
        if not (x0 <= cx_px <= x1 and y0 <= cy_px <= y1):
            out.notes.append(f"h{i}:outside_frame")
            continue
        # The face is the stroke's inner edge; the drawn circle is one stroke wider.
        dia_mm = (2.0 * h.radius_px + stroke_px) / px_per_mm
        if h.radius_px < MIN_RADIUS_PX or dia_mm < MIN_DIAMETER_MM:
            out.notes.append(f"h{i}:too_small")
            continue
        source_d = "cv"
        if out.callout_diameter and abs(dia_mm - out.callout_diameter) <= DIAMETER_MATCH_REL * out.callout_diameter:
            dia_mm, source_d, snapped = out.callout_diameter, "ocr_callout", snapped + 1
        cx_mm = (cx_px - x0) / px_per_mm
        cy_mm = (y1 - cy_px) / px_per_mm  # image y grows down; the kernel's frame is y-up
        out.features.append({
            "kind": "hole",
            "id": f"ink{i}",
            "center": [round(cx_mm, 2), round(cy_mm, 2)],
            "diameter": round(float(dia_mm), 2),
            "source": "cv",
            "diameter_source": source_d,
            "circularity": round(float(h.circularity), 3),
        })
    if snapped:
        out.notes.append(f"diameter_snapped_to_callout={snapped}")
    if out.callout_count and out.features:
        if out.callout_count == len(out.features):
            out.notes.append("count_matches_callout")
        else:
            out.notes.append(f"count_mismatch:ink={len(out.features)}_callout={out.callout_count}")
    return out
