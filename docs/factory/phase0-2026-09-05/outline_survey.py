"""Which premise can find the part on a drawing with no line-weight hierarchy?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`part_face` reads the part as the largest face THICK strokes enclose, and on this corpus
that premise holds once in five: these are faint faxes whose outline is drawn at the same
weight as the dimension lines, with dimension chains running through the part and a scan
that breaks the boundary so the interior drains to the page.

Rather than tune that lane again, this measures what the failing pages actually carry.
Three premises, scored the same way — the ASPECT of the outline each proposes against the
aspect the customer's solid has, which is scale-free and so says whether the SHAPE is right
without depending on any number being read.

  A  thick-ink enclosed face      — today's lane, for reference
  B  the dimension-span rectangle — the extension lines of the outermost dimensions ARE
                                    the part's edges, so two perpendicular spans bound it
  C  the largest ruled rectangle  — cluster long axis-aligned segments into candidate
                                    lines and take the biggest rectangle whose four sides
                                    are actually inked

No OCR, no GPU: this is about what the ink can say on its own.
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

from engineering_parser.ink_dimensions import detect_dimension_lines  # noqa: E402
from engineering_parser.ink_faces import part_face  # noqa: E402
from stl_ground_truth import metrics  # noqa: E402

DPI = 200.0
#: A segment shorter than this fraction of the page is detail, not structure.
MIN_SEG_FRAC = 0.08
#: Segments within this fraction of the page count as the same ruled line.
CLUSTER_FRAC = 0.004
#: A side must be inked over at least this much of its length to bound a part.
COVER_MIN = 0.75


def _segments(ink: np.ndarray, page: tuple[int, int]):
    """Long axis-aligned segments as (coord, lo, hi) per orientation."""
    w, h = page
    min_len = int(MIN_SEG_FRAC * max(w, h))
    lines = cv2.HoughLinesP(
        ink, 1, np.pi / 360.0, threshold=60, minLineLength=min_len, maxLineGap=6
    )
    horiz: list[tuple[float, float, float]] = []
    vert: list[tuple[float, float, float]] = []
    if lines is None:
        return horiz, vert
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        dx, dy = abs(int(x2) - int(x1)), abs(int(y2) - int(y1))
        if dx >= dy and dy <= max(2, dx * 0.02):
            horiz.append(((y1 + y2) / 2.0, min(x1, x2), max(x1, x2)))
        elif dy > dx and dx <= max(2, dy * 0.02):
            vert.append(((x1 + x2) / 2.0, min(y1, y2), max(y1, y2)))
    return horiz, vert


def _cluster(segs, page_span: float):
    """Merge segments sharing a ruled line; keep each line's covered intervals."""
    tol = max(2.0, CLUSTER_FRAC * page_span)
    out: list[tuple[float, list[tuple[float, float]]]] = []
    for coord, lo, hi in sorted(segs):
        if out and abs(coord - out[-1][0]) <= tol:
            out[-1][1].append((lo, hi))
        else:
            out.append((coord, [(lo, hi)]))
    return out


def _covered(intervals, lo, hi) -> float:
    """Fraction of [lo, hi] the intervals cover."""
    if hi <= lo:
        return 0.0
    span = sorted((max(lo, a), min(hi, b)) for a, b in intervals if b > lo and a < hi)
    total, cur = 0.0, None
    for a, b in span:
        if b <= a:
            continue
        if cur is None or a > cur[1]:
            if cur:
                total += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    if cur:
        total += cur[1] - cur[0]
    return total / (hi - lo)


def largest_ruled_rect(ink: np.ndarray, page: tuple[int, int]):
    """The biggest rectangle whose four sides are actually drawn."""
    w, h = page
    horiz, vert = _segments(ink, page)
    hl = _cluster(horiz, h)
    vl = _cluster(vert, w)
    if len(hl) < 2 or len(vl) < 2:
        return None, {"h_lines": len(hl), "v_lines": len(vl)}
    best = None
    for i in range(len(hl)):
        for j in range(i + 1, len(hl)):
            ytop, ybot = hl[i][0], hl[j][0]
            if ybot - ytop < 0.05 * h:
                continue
            for a in range(len(vl)):
                for b in range(a + 1, len(vl)):
                    xl, xr = vl[a][0], vl[b][0]
                    if xr - xl < 0.05 * w:
                        continue
                    area = (xr - xl) * (ybot - ytop)
                    if best is not None and area <= best[0]:
                        continue
                    if (_covered(hl[i][1], xl, xr) >= COVER_MIN
                            and _covered(hl[j][1], xl, xr) >= COVER_MIN
                            and _covered(vl[a][1], ytop, ybot) >= COVER_MIN
                            and _covered(vl[b][1], ytop, ybot) >= COVER_MIN):
                        best = (area, xl, ytop, xr, ybot)
    notes = {"h_lines": len(hl), "v_lines": len(vl)}
    if best is None:
        return None, notes
    _a, x0, y0, x1, y1 = best
    return (x0 / w, y0 / h, x1 / w, y1 / h), notes


def span_rect(page_path: Path, page: tuple[int, int]):
    """The rectangle the outermost dimension lines bound."""
    lines, _notes = detect_dimension_lines(page_path, dpi=DPI)
    xs = [l for l in lines if l.axis == "x"]
    ys = [l for l in lines if l.axis == "y"]
    if not xs or not ys:
        return None, {"x_spans": len(xs), "y_spans": len(ys)}
    def _lo_hi(line):
        a, b = (line.start[0], line.end[0]) if line.axis == "x" else (line.start[1], line.end[1])
        return (min(a, b), max(a, b))

    wx = max(xs, key=lambda l: _lo_hi(l)[1] - _lo_hi(l)[0])
    wy = max(ys, key=lambda l: _lo_hi(l)[1] - _lo_hi(l)[0])
    x0, x1 = _lo_hi(wx)
    y0, y1 = _lo_hi(wy)
    return (x0, y0, x1, y1), {"x_spans": len(xs), "y_spans": len(ys)}


def _aspect(box, page):
    if box is None:
        return None
    w, h = page
    bw, bh = (box[2] - box[0]) * w, (box[3] - box[1]) * h
    return bw / bh if bh > 0 else None


def main() -> int:
    tmp = Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("outline_survey.json")
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    report = []
    print(f"{'pair':22s} {'truth':>7} | {'A face':>8} {'B spans':>8} {'C ruled':>8}   verdict")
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
        _t, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        face, _fn = part_face(png, dpi=DPI)
        a_asp = _aspect(face.bbox, (w, h)) if face is not None else None
        b_box, b_notes = span_rect(png, (w, h))
        b_asp = _aspect(b_box, (w, h))
        c_box, c_notes = largest_ruled_rect(ink, (w, h))
        c_asp = _aspect(c_box, (w, h))

        def fmt(x):
            return f"{x:8.3f}" if x is not None else f"{'—':>8}"

        def err(x):
            return abs(x - t_asp) / t_asp if (x and t_asp) else None

        errs = {k: err(v) for k, v in (("A", a_asp), ("B", b_asp), ("C", c_asp))}
        good = [k for k, e in errs.items() if e is not None and e <= 0.15]
        print(f"{pdf.stem:22s} {t_asp:7.3f} | {fmt(a_asp)} {fmt(b_asp)} {fmt(c_asp)}   "
              f"within15%={good or '-'}  {c_notes} {b_notes}")
        report.append({
            "pair": pdf.stem, "truth_aspect": t_asp,
            "A_face": a_asp, "B_spans": b_asp, "C_ruled": c_asp,
            "C_box": c_box, "B_box": b_box, "notes": {**c_notes, **b_notes},
            "errors": errs,
        })
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for key in ("A", "B", "C"):
        n = sum(1 for r in report if (r["errors"].get(key) or 9) <= 0.15)
        print(f"  premise {key}: shape within 15% on {n}/{len(report)}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
