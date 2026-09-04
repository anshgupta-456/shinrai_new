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


def ink_dimensions_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_INK_DIMENSIONS", default=True)


@dataclass(frozen=True)
class DimLine:
    axis: str                       # "x": measures a horizontal distance; "y": vertical
    start: tuple[float, float]      # normalised, top-left — one end of the measured span
    end: tuple[float, float]
    span_px: float
    px: tuple[float, float, float, float]  # x0, y0, x1, y1 of the line in pixels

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

        horiz = _runs(thin, horizontal=True, min_len=min_len)
        vert = _runs(thin, horizontal=False, min_len=min_len)
        notes = [f"thin_runs_h={len(horiz)}", f"thin_runs_v={len(vert)}"]

        lines: list[DimLine] = []
        for x0, y0, x1, y1 in horiz:
            ym = (y0 + y1) / 2.0
            if _touches(vert, at=x0, along=ym, tol=tol, horizontal_line=True) and _touches(
                vert, at=x1, along=ym, tol=tol, horizontal_line=True
            ):
                lines.append(DimLine(
                    axis="x", start=(x0 / width, ym / height), end=(x1 / width, ym / height),
                    span_px=float(x1 - x0), px=(float(x0), ym, float(x1), ym),
                ))
        for x0, y0, x1, y1 in vert:
            xm = (x0 + x1) / 2.0
            if _touches(horiz, at=y0, along=xm, tol=tol, horizontal_line=False) and _touches(
                horiz, at=y1, along=xm, tol=tol, horizontal_line=False
            ):
                lines.append(DimLine(
                    axis="y", start=(xm / width, y0 / height), end=(xm / width, y1 / height),
                    span_px=float(y1 - y0), px=(xm, float(y0), xm, float(y1)),
                ))
        notes.append(f"dimension_lines={len(lines)}")
        return lines, notes
    except Exception as exc:  # noqa: BLE001
        return [], [f"ink_dimensions_failed:{type(exc).__name__}"]
