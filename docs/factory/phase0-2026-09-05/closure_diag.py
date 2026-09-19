"""Diagnose WHY the thick-line face is not found on real scans, before fixing it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two hypotheses explain `no_part_face` on 35 of 48 files, and they need opposite fixes:

  A. THE OUTLINE IS BROKEN — thick ink survives along the outline but the loop has gaps,
     so the background floods through and no enclosed face exists. Fix = bounded closing.
  B. THE OUTLINE IS ERASED — the opening at 0.35 mm removes the outline itself (a scan's
     strokes are thinner than the drafting convention assumes, or the page is effectively
     lower-resolution than its nominal dpi). Fix = the weight threshold, not closure.
     Closing would then be closing gaps in ink that is not the outline.

This distinguishes them: how much ink survives the opening, what the surviving thick ink
looks like, and — the decisive experiment — whether a closing kernel of k px makes an
enclosed face appear, and at what size.

Reads only. No model, no GPU.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY / "kernel", FACTORY / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from vision.engineering_parser.ink_faces import (  # noqa: E402
    MAX_FACE_FRAC,
    MAX_SPAN_FRAC,
    MIN_FACE_FRAC,
    thick_kernel_px,
)

DPI = 200.0
CLOSE_SWEEP = (0, 1, 2, 3, 5, 7, 9, 13)


def best_face_frac(thick: "np.ndarray") -> tuple[float, int]:
    """Largest in-band enclosed face fraction, and the count of in-band candidates."""
    h, w = thick.shape[:2]
    page_area = float(w * h)
    background = (thick == 0).astype(np.uint8)
    n, _labels, stats, _c = cv2.connectedComponentsWithStats(background, connectivity=4)
    best, count = 0.0, 0
    for label in range(1, n):
        x, y, cw, ch, area = (int(v) for v in stats[label][:5])
        if x == 0 or y == 0 or x + cw >= w or y + ch >= h:
            continue
        if cw / w > MAX_SPAN_FRAC and ch / h > MAX_SPAN_FRAC:
            continue
        frac = area / page_area
        if MIN_FACE_FRAC <= frac <= MAX_FACE_FRAC:
            count += 1
            best = max(best, frac)
    return best, count


def diagnose(png: Path) -> dict:
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return {"error": "unreadable"}
    h, w = img.shape[:2]
    _, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = thick_kernel_px(DPI)
    opened = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    thick_base = cv2.dilate(opened, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)

    ink_px = int(cv2.countNonZero(ink))
    thick_px = int(cv2.countNonZero(thick_base))
    row: dict = {
        "page_px": [w, h],
        "kernel_px": k,
        "ink_frac": round(ink_px / (w * h), 5),
        "thick_survives": round(thick_px / max(ink_px, 1), 4),
    }
    # What does the surviving thick ink span? If it is only the frame, hypothesis B.
    ys, xs = np.nonzero(thick_base)
    if xs.size:
        row["thick_span"] = [round(float(xs.max() - xs.min()) / w, 3),
                             round(float(ys.max() - ys.min()) / h, 3)]
    # The decisive sweep: does closing at k px produce an in-band enclosed face?
    sweep = {}
    for c in CLOSE_SWEEP:
        t = thick_base if c == 0 else cv2.morphologyEx(
            thick_base, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c))
        )
        frac, count = best_face_frac(t)
        sweep[c] = (round(frac, 5), count)
    row["close_sweep"] = sweep
    row["first_face_at"] = next((c for c in CLOSE_SWEEP if sweep[c][0] > 0), None)
    return row


def main() -> int:
    survey = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
    tmp = Path(sys.argv[2])
    tmp.mkdir(parents=True, exist_ok=True)
    tiers = {
        "easy": "簡単-20260905T074322Z-1-001",
        "standard": "普通-20260905T074324Z-1-001",
        "complex": "複雑-20260905T074356Z-1-001",
    }
    import pypdfium2 as pdfium

    misses = [r for r in survey if not r["pages_with_face"]][: int(sys.argv[3]) if len(sys.argv) > 3 else 14]
    print(f"{'tier':<9} {'thick/ink':>9} {'span':>13} {'face@close':>10}  sweep(frac@k)")
    firsts: list[int | None] = []
    for frow in misses:
        folder = tiers.get(frow["tier"])
        m = list((base / folder).rglob(frow["name"])) if folder else []
        if not m:
            continue
        doc = pdfium.PdfDocument(str(m[0]))
        png = tmp / "d.png"
        doc[0].render(scale=DPI / 72.0).to_pil().convert("L").save(png)
        d = diagnose(png)
        if "error" in d:
            continue
        firsts.append(d["first_face_at"])
        sw = " ".join(f"{c}:{d['close_sweep'][c][0]:.4f}" for c in (0, 3, 5, 9, 13))
        print(
            f"{frow['tier']:<9} {d['thick_survives']:>9.3f} {str(d.get('thick_span')):>13} "
            f"{str(d['first_face_at']):>10}  {sw}   {frow['name'][:26]}"
        )
    print("\nfirst closing kernel that yields an in-band face:")
    from collections import Counter

    print(" ", dict(Counter(firsts)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
