"""How wide is the gap the part's interior leaks through?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Measured 2026-09-05: on complex_1, complex_2 and normaldrawing_2 the background component
covers 0.91-0.97 of the page and CONTAINS the part's interior — the outline is not
watertight, so the interior drains to the outside and `part_face` rejects the lot as
page-edge-touching. On normaldrawing_1, which works, that component is 0.80.

The fix direction depends entirely on the gap's SIZE, and the two answers need opposite
treatment:

  * a few pixels — a scan artifact, a dashed centreline crossing the edge, a leader's
    white halo. Sealing that is reading the drawing as a draughtsman would.
  * millimetres — the outline genuinely is not closed. Sealing that FABRICATES an
    outline, which is the one thing this lane must not do.

So this closes the thick mask at increasing radii and reports, at each one, whether a
part-sized face appears and what shape it is. The aspect against the STL's is the honest
check: a face that appears at the right shape is the part; one that appears at any shape
is the seal inventing geometry.
"""
from __future__ import annotations

import sys
from pathlib import Path

F = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F / "kernel", F / "vision", F / "eval"):
    sys.path.insert(0, str(p))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from engineering_parser.ink_faces import (  # noqa: E402
    MAX_FACE_FRAC,
    MAX_SPAN_FRAC,
    MIN_FACE_FRAC,
    thick_ink,
    thick_kernel_px,
)
from stl_ground_truth import metrics  # noqa: E402

DPI = 200.0


def best_face(thick, w, h):
    """The largest part-band candidate, and the background's own fraction."""
    bg = (thick == 0).astype(np.uint8)
    n, labels, stats, _c = cv2.connectedComponentsWithStats(bg, connectivity=4)
    page = float(w * h)
    best = None
    bg_frac = 0.0
    for label in range(1, n):
        x, y, ww, hh, area = (int(v) for v in stats[label][:5])
        frac = area / page
        touches = x == 0 or y == 0 or x + ww >= w or y + hh >= h
        if touches:
            bg_frac = max(bg_frac, frac)
            continue
        if ww / w > MAX_SPAN_FRAC and hh / h > MAX_SPAN_FRAC:
            continue
        if MIN_FACE_FRAC <= frac <= MAX_FACE_FRAC and (best is None or frac > best[0]):
            best = (frac, x, y, ww, hh)
    return best, bg_frac


def main() -> int:
    tmp = Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    mm_per_px = 25.4 / DPI
    for pdf in sorted(base.glob("*.pdf")):
        stl = pdf.with_suffix(".stl")
        if not stl.exists():
            continue
        truth = sorted(metrics(stl).bounds_mm, reverse=True)[:2]
        t_asp = truth[0] / truth[1] if truth[1] else 0.0
        png = tmp / f"{pdf.stem}.png"
        if not png.is_file():
            pdfium.PdfDocument(str(pdf))[0].render(scale=DPI / 72.0).to_pil().convert("L").save(png)
        img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
        h, w = img.shape[:2]
        base_thick = thick_ink(img, thick_kernel_px(DPI))
        print(f"\n=== {pdf.stem}  page {w}x{h}  truth {truth[0]:.0f} x {truth[1]:.0f} "
              f"(aspect {t_asp:.3f}) ===")
        print(f"{'seal':>12} {'bg frac':>8} {'face frac':>10} {'face px':>13} {'aspect':>7}  verdict")
        for seal_px in (0, 1, 2, 3, 4, 6, 8, 12, 16):
            t = base_thick
            if seal_px:
                k = cv2.getStructuringElement(
                    cv2.MORPH_ELLIPSE, (2 * seal_px + 1, 2 * seal_px + 1)
                )
                t = cv2.morphologyEx(base_thick, cv2.MORPH_CLOSE, k)
            best, bg = best_face(t, w, h)
            mm = seal_px * mm_per_px
            if best is None:
                print(f"{seal_px:5d}px {mm:5.2f}mm {bg:8.3f} {'—':>10} {'—':>13} {'—':>7}  no face")
                continue
            frac, x, y, ww, hh = best
            asp = ww / hh if hh else 0
            err = abs(asp - t_asp) / t_asp if t_asp else 9
            verdict = "SHAPE MATCHES" if err <= 0.10 else f"aspect off {100*err:.0f}%"
            print(f"{seal_px:5d}px {mm:5.2f}mm {bg:8.3f} {frac:10.5f} "
                  f"{str(ww)+'x'+str(hh):>13} {asp:7.3f}  {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
