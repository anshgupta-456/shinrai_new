"""Why `no_part_face` fires on real scans — the candidate distribution under the floor.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The ink survey found a part face on 30 % of the real corpus and refused the rest with
`no_part_face` — never `no_thick_ink`. So thick ink IS found and components ARE built;
every candidate is falling outside the band [MIN_FACE_FRAC 0.012, MAX_FACE_FRAC 0.82].

That is either calibration (a small part on a big sheet sits under a floor chosen on
synthetic pages) or a wrong assumption (the enclosed face is not the part). This tells
them apart by reproducing part_face's own component pass and printing the largest
candidates that were NOT the frame and did NOT touch the page edge.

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
    part_face,
    thick_ink,
    thick_kernel_px,
)

DPI = 200.0


def candidates_for(png: Path) -> list[float]:
    """part_face's own candidate fractions, before the [MIN,MAX] band is applied."""
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return []
    h, w = img.shape[:2]
    page_area = float(w * h)
    thick = thick_ink(img, thick_kernel_px(DPI))
    if int(cv2.countNonZero(thick)) == 0:
        return []
    background = (thick == 0).astype(np.uint8)
    n, _labels, stats, _c = cv2.connectedComponentsWithStats(background, connectivity=4)
    out: list[float] = []
    for label in range(1, n):
        x, y, cw, ch, area = (int(v) for v in stats[label][:5])
        if x == 0 or y == 0 or x + cw >= w or y + ch >= h:
            continue
        if cw / w > MAX_SPAN_FRAC and ch / h > MAX_SPAN_FRAC:
            continue
        out.append(area / page_area)
    return sorted(out, reverse=True)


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

    would_recover = 0
    checked = 0
    tops: list[float] = []
    print(f"band today: [{MIN_FACE_FRAC}, {MAX_FACE_FRAC}]\n")
    for frow in survey:
        if frow.get("pages_with_face"):
            continue  # already found on some page
        folder = tiers.get(frow["tier"])
        matches = list((base / folder).rglob(frow["name"])) if folder else []
        if not matches:
            continue
        pdf = matches[0]
        doc = pdfium.PdfDocument(str(pdf))
        best_top = 0.0
        for pi in range(min(len(doc), 3)):
            png = tmp / "f.png"
            doc[pi].render(scale=DPI / 72.0).to_pil().convert("L").save(png)
            cands = candidates_for(png)
            if cands:
                best_top = max(best_top, cands[0])
        checked += 1
        tops.append(best_top)
        recov = MIN_FACE_FRAC > best_top > 0.0005
        would_recover += bool(recov)
        print(
            f"{frow['tier']:<9} top_candidate={best_top:<10.5f} "
            f"{'under floor' if recov else ('no candidate' if best_top <= 0.0005 else 'over ceiling')} "
            f"{frow['name'][:40]}"
        )

    print(f"\nchecked {checked} files with no face on any page")
    print(f"  top candidate sits UNDER the 0.012 floor: {would_recover}")
    print(f"  no usable candidate at all:               {sum(1 for t in tops if t <= 0.0005)}")
    live = sorted(t for t in tops if t > 0.0005)
    if live:
        print(f"  their top-candidate fractions: min={min(live):.5f} "
              f"median={live[len(live) // 2]:.5f} max={max(live):.5f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
