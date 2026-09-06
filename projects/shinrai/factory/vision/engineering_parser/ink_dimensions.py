"""Dimension lines from the thin ink — the raster ink lane, slice two.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A number on a drawing is not evidence about an edge until something ties it to the
span it measures. ``dimension_binding`` ties it by POSITION (the band above or beside the
outline) and still has to pick by magnitude inside a band. A dimension line ties it by
CONSTRUCTION: the thin line between two extension lines, with the number written on it,
IS the span — in pixels. One such binding gives millimetres per pixel; every other span
becomes a cross-check; and the line whose ends coincide with the outline's edges names
the width or the height however large or small its number.

WHAT. From the ink that the weight filter classed as THIN (``ink_faces.thick_ink`` keeps
the thick), an opening with a long horizontal kernel leaves the horizontal thin runs and a
long vertical kernel the vertical ones. A horizontal run is a dimension line when a
vertical thin run crosses or touches EACH of its ends — the extension lines; a vertical
run, symmetrically. Text, arrowheads and hatching are shorter than the kernel or not
axis-aligned; centre lines cross each other in the middle, not at their ends; a leader
has one end free. The result is a list of measured spans in page pixels, normalised.

WHAT IT IS NOT. It reads no numbers: binding a text region to a span, and the scale that
follows, live in ``factory_kernel.dimension_binding`` where the ranking is. Diagonal and
angular dimensions, broken-line (ANSI) styles and dimensions shorter than the kernel are
not found — that is a recall limit, stated, never a wrong span.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from engineering_parser.ink_faces import DEFAULT_DPI, thick_ink, thick_kernel_px

CV_IMPORT_ERROR = ""
try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: A dimension line shorter than this is below what the sheet can carry legibly.
MIN_LINE_MM = _frac("FACTORY_INK_DIM_MIN_MM", 4.0)
#: An extension line must pass within this of the dimension line's end.
END_TOL_MM = _frac("FACTORY_INK_DIM_END_TOL_MM", 1.2)
#: Below this many dimension lines from the THIN ink, look again at all of it.
#:
#: The thin mask is `ink - thick_ink`, and on a fax with no line-weight hierarchy there is
#: nothing left in it. Measured 2026-09-06 on the customer pairs: normaldrawing_1's thin
#: mask is **0.00 %** of the page and complex_drawing_1's is 0.19 %, so this lane was handed
#: an empty image and correctly found nothing in it. The same logic on the full ink finds
#: 31-47 candidate lines per sheet. Two is the floor because bounding a rectangle needs one
#: line per axis.
MIN_THIN_LINES = int(_frac("FACTORY_INK_DIM_MIN_THIN", 2))


def ink_dimensions_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_INK_DIMENSIONS", default=True)


@dataclass(frozen=True)
class DimLine:
    axis: str                       # "x": measures a horizontal distance; "y": vertical
    #: `ink_span` from the thin mask; `ink_span_full` from the full-ink fallback.
    start: tuple[float, float]      # normalised, top-left — one end of the measured span
    end: tuple[float, float]
    span_px: float
    px: tuple[float, float, float, float]  # x0, y0, x1, y1 of the line in pixels
    source: str = "ink_span"

    @property
    def pos(self) -> float:
        """The line's own coordinate on the other axis (normalised)."""
        return self.start[1] if self.axis == "x" else self.start[0]


def _runs(mask: "np.ndarray", *, horizontal: bool, min_len: int) -> list[tuple[int, int, int, int]]:
    """Axis-aligned thin runs as (x0, y0, x1, y1) pixel boxes, from an opening."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, 1) if horizontal else (1, min_len))
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    n, _labels, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    out: list[tuple[int, int, int, int]] = []
    for label in range(1, n):
        x, y, w, h, _area = (int(v) for v in stats[label][:5])
        if (w if horizontal else h) < min_len:
            continue
        # Inclusive ends: a line drawn from 300 to 600 covers 301 pixels and measures a
        # span of 300 — centre of the first pixel to centre of the last.
        out.append((x, y, x + w - 1, y + h - 1))
    return out


def _touches(runs: list[tuple[int, int, int, int]], *, at: float, along: float, tol: float, horizontal_line: bool) -> bool:
    """Is there a perpendicular run within ``tol`` of the point (``at`` on the line's axis,
    ``along`` on the other) whose extent covers the line's position?"""
    for x0, y0, x1, y1 in runs:
        if horizontal_line:
            # candidate extension lines are VERTICAL runs: x near `at`, y-range covers `along`
            if abs((x0 + x1) / 2.0 - at) <= tol and y0 - tol <= along <= y1 + tol:
                return True
        else:
            if abs((y0 + y1) / 2.0 - at) <= tol and x0 - tol <= along <= x1 + tol:
                return True
    return False



def _crosses(
    runs: list[tuple[int, int, int, int]], *, at: float, along: float, tol: float,
    horizontal_line: bool, margin: float,
) -> bool:
    """Like ``_touches``, but the perpendicular run must CROSS the line, not stop at it.

    This is what separates a dimension from a part edge when weight cannot, and it is the
    drafting convention rather than a heuristic: an extension line runs from the feature
    PAST the dimension line, so the dimension line sits INSIDE its span. A rectangle's
    corner is a termination — its sides reach the top edge and stop.

    On the reference sheet: the width dimension sits at y=640 with extension lines
    spanning 610-660, so it is crossed; the part's top edge at y=200 has sides spanning
    200-600, which reach it and go only one way.
    """
    for x0, y0, x1, y1 in runs:
        if horizontal_line:
            if (abs((x0 + x1) / 2.0 - at) <= tol
                    and y0 <= along - margin and y1 >= along + margin):
                return True
        else:
            if (abs((y0 + y1) / 2.0 - at) <= tol
                    and x0 <= along - margin and x1 >= along + margin):
                return True
    return False


def detect_dimension_lines(
    image_path: Path | None, *, dpi: float | None = None
) -> tuple[list[DimLine], list[str]]:
    """Every axis-aligned thin line with an extension line at both ends. Never raises."""
    if cv2 is None or np is None:
        return [], [f"cv_unavailable:{CV_IMPORT_ERROR}"]
    if image_path is None or not Path(image_path).is_file():
        return [], ["no_image"]
    try:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return [], ["unreadable_image"]
        height, width = img.shape[:2]
        d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI
        min_len = max(8, int(round(MIN_LINE_MM * d / 25.4)))
        tol = max(3.0, END_TOL_MM * d / 25.4)

        _, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        thick = thick_ink(img, thick_kernel_px(d))
        thin = cv2.bitwise_and(ink, cv2.bitwise_not(thick))

        # On the full-ink pass the weight filter can no longer say which lines are the
        # part, so the CROSSING test does instead — see `_crosses`. The thin pass keeps
        # `_touches` exactly as it was, so a drawing whose weights do separate behaves
        # identically to before.
        margin = max(2.0, tol * 0.5)

        def _find(mask: "np.ndarray", *, require_crossing: bool = False):
            horiz = _runs(mask, horizontal=True, min_len=min_len)
            vert = _runs(mask, horizontal=False, min_len=min_len)
            found: list[DimLine] = []
            end_test = (
                (lambda runs, at, along, hz: _crosses(
                    runs, at=at, along=along, tol=tol, horizontal_line=hz, margin=margin))
                if require_crossing else
                (lambda runs, at, along, hz: _touches(
                    runs, at=at, along=along, tol=tol, horizontal_line=hz))
            )
            for x0, y0, x1, y1 in horiz:
                ym = (y0 + y1) / 2.0
                if end_test(vert, x0, ym, True) and end_test(vert, x1, ym, True):
                    found.append(DimLine(
                        axis="x", start=(x0 / width, ym / height), end=(x1 / width, ym / height),
                        span_px=float(x1 - x0), px=(float(x0), ym, float(x1), ym),
                    ))
            for x0, y0, x1, y1 in vert:
                xm = (x0 + x1) / 2.0
                if end_test(horiz, y0, xm, False) and end_test(horiz, y1, xm, False):
                    found.append(DimLine(
                        axis="y", start=(xm / width, y0 / height), end=(xm / width, y1 / height),
                        span_px=float(y1 - y0), px=(xm, float(y0), xm, float(y1)),
                    ))
            return found, len(horiz), len(vert)

        lines, nh, nv = _find(thin)
        notes = [f"thin_runs_h={nh}", f"thin_runs_v={nv}"]
        # The weight split is a PREMISE about the drawing, not a fact about it. When it
        # leaves nothing to search, searching all the ink is strictly better than
        # returning nothing — and it can only ever ADD, because this runs only when the
        # thin pass came back under the floor. `source` says which mask a line came from,
        # so a caller can weigh a full-ink span differently if it ever needs to.
        if len(lines) < MIN_THIN_LINES:
            full, fh, fv = _find(ink, require_crossing=True)
            notes.append(f"thin_lines={len(lines)}")
            if len(full) > len(lines):
                lines = [
                    DimLine(l.axis, l.start, l.end, l.span_px, l.px, source="ink_span_full")
                    for l in full
                ]
                notes.extend([f"full_ink_fallback", f"full_runs_h={fh}", f"full_runs_v={fv}"])
        notes.append(f"dimension_lines={len(lines)}")
        return lines, notes
    except Exception as exc:  # noqa: BLE001
        return [], [f"ink_dimensions_failed:{type(exc).__name__}"]
