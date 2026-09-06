"""Why does detect_dimension_lines return nothing on three of five sheets?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The detector looks for its runs in the ink the weight filter classed THIN — the same split
that makes `part_face` fail on this corpus. If a fax has no line-weight hierarchy the thin
mask is nearly empty and there is nothing left to find, which would make this a symptom of
a known cause rather than a defect of its own.

So: measure the mask it works from, the runs it gets, and what the SAME logic finds when
handed the full ink instead. The last is the question that decides the fix.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

F = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F / "kernel", F / "vision", F / "eval"):
    sys.path.insert(0, str(p))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from engineering_parser.ink_dimensions import (  # noqa: E402
    END_TOL_MM,
    MIN_LINE_MM,
    _runs,
    _touches,
    detect_dimension_lines,
)
from engineering_parser.ink_faces import thick_ink, thick_kernel_px  # noqa: E402

DPI = 200.0


def paired(horiz, vert, tol):
    """Runs with a perpendicular run at BOTH ends — the detector's own test."""
    nx = ny = 0
    for x0, y0, x1, y1 in horiz:
        ym = (y0 + y1) / 2.0
        if _touches(vert, at=x0, along=ym, tol=tol, horizontal_line=True) and _touches(
            vert, at=x1, along=ym, tol=tol, horizontal_line=True
        ):
            nx += 1
    for x0, y0, x1, y1 in vert:
        xm = (x0 + x1) / 2.0
        if _touches(horiz, at=y0, along=xm, tol=tol, horizontal_line=False) and _touches(
            horiz, at=y1, along=xm, tol=tol, horizontal_line=False
        ):
            ny += 1
    return nx, ny


def main() -> int:
    tmp = Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("dimline_probe.json")
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    report = []
    print(f"{'pair':22s} {'ink%':>6} {'thin%':>6} | {'thin runs':>12} {'thin dims':>10} "
          f"| {'full runs':>12} {'full dims':>10}")
    for pdf in sorted(base.glob("*.pdf")):
        png = tmp / f"{pdf.stem}.png"
        if not png.is_file():
            pdfium.PdfDocument(str(pdf))[0].render(scale=DPI / 72.0).to_pil().convert("L").save(png)
        img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
        h, w = img.shape[:2]
        _t, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        thick = thick_ink(img, thick_kernel_px(DPI))
        thin = cv2.bitwise_and(ink, cv2.bitwise_not(thick))
        px = float(w * h)
        ink_pct = 100.0 * cv2.countNonZero(ink) / px
        thin_pct = 100.0 * cv2.countNonZero(thin) / px

        min_len = max(8, int(round(MIN_LINE_MM * DPI / 25.4)))
        tol = max(3.0, END_TOL_MM * DPI / 25.4)

        th, tv = _runs(thin, horizontal=True, min_len=min_len), _runs(thin, horizontal=False, min_len=min_len)
        fh, fv = _runs(ink, horizontal=True, min_len=min_len), _runs(ink, horizontal=False, min_len=min_len)
        t_nx, t_ny = paired(th, tv, tol)
        f_nx, f_ny = paired(fh, fv, tol)
        live, _notes = detect_dimension_lines(png, dpi=DPI)

        print(f"{pdf.stem:22s} {ink_pct:5.2f}% {thin_pct:5.2f}% | "
              f"{len(th):5d}h {len(tv):5d}v {t_nx:4d}x {t_ny:4d}y | "
              f"{len(fh):5d}h {len(fv):5d}v {f_nx:4d}x {f_ny:4d}y   (live={len(live)})")
        report.append({
            "pair": pdf.stem, "ink_pct": ink_pct, "thin_pct": thin_pct,
            "thin_runs": [len(th), len(tv)], "thin_dims": [t_nx, t_ny],
            "full_runs": [len(fh), len(fv)], "full_dims": [f_nx, f_ny],
            "live": len(live),
        })
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
