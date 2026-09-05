"""Is the line-weight filter failing because the page is rendered too coarsely?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The closing sweep refuted the "broken outline" hypothesis: no closing kernel up to 13 px
produces an enclosed face on 15 of 16 failing files. And `thick_pixels / ink_pixels` came
back ABOVE 1.0 on most of them — the 0.35 mm opening is removing almost nothing, so every
dimension line, leader and glyph is surviving as "thick" ink and the part's interior is
crossed by strokes that should have been filtered out.

That points at resolution. JIS draws visible edges at ~0.5 mm and thin lines at ~0.25 mm.
At the pipeline's 200 dpi those are 3.9 px and 2.0 px — and after scan blur and JPEG both
converge to the same 2–4 px blob, so no opening can separate them. At 400 dpi they are
7.9 px and 3.9 px, which is separable.

This measures the actual stroke-width distribution (distance transform on the ink) and
whether `part_face` succeeds, at each render resolution.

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

from vision.engineering_parser.ink_faces import part_face, thick_kernel_px  # noqa: E402

DPIS = (200, 300, 400, 600)


def stroke_widths(png: Path) -> tuple[float, float, float]:
    """(median, p90, p99) stroke width in px, from the distance transform of the ink.

    The distance transform's value on the skeleton is the half-width, so 2x it. Taking
    percentiles over ink pixels weights by area, which is what we want: a page that is
    mostly thin lines should report a small median.
    """
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    _, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    vals = dist[ink > 0] * 2.0
    if vals.size == 0:
        return 0.0, 0.0, 0.0
    return (
        float(np.percentile(vals, 50)),
        float(np.percentile(vals, 90)),
        float(np.percentile(vals, 99)),
    )


def main() -> int:
    survey = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
    tmp = Path(sys.argv[2])
    tmp.mkdir(parents=True, exist_ok=True)
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    tiers = {
        "easy": "簡単-20260905T074322Z-1-001",
        "standard": "普通-20260905T074324Z-1-001",
        "complex": "複雑-20260905T074356Z-1-001",
    }
    import pypdfium2 as pdfium

    misses = [r for r in survey if not r["pages_with_face"]]
    # spread across tiers rather than taking the first N alphabetically
    picked: list[dict] = []
    for t in ("easy", "standard", "complex"):
        picked += [r for r in misses if r["tier"] == t][: max(1, limit // 3)]

    wins = {d: 0 for d in DPIS}
    print(f"{'tier':<9} " + " ".join(f"{d}dpi(med/p99 face)" for d in DPIS))
    for frow in picked:
        folder = tiers.get(frow["tier"])
        m = list((base / folder).rglob(frow["name"])) if folder else []
        if not m:
            continue
        doc = pdfium.PdfDocument(str(m[0]))
        cells = []
        for d in DPIS:
            png = tmp / f"p{d}.png"
            try:
                doc[0].render(scale=d / 72.0).to_pil().convert("L").save(png)
            except Exception:  # noqa: BLE001
                cells.append("render-fail")
                continue
            med, _p90, p99 = stroke_widths(png)
            face, _notes = part_face(png, dpi=float(d))
            if face:
                wins[d] += 1
            cells.append(f"{med:.1f}/{p99:.1f} {'FACE' if face else '  - '}")
        print(f"{frow['tier']:<9} " + " ".join(f"{c:<17}" for c in cells) + f" {frow['name'][:22]}")

    print("\nfaces found per render resolution (kernel_px in brackets):")
    for d in DPIS:
        print(f"  {d} dpi [k={thick_kernel_px(float(d))}]: {wins[d]} / {len(picked)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
