"""Vertical dimension text is read upside-down. How much does that cost, and does a
180-degree re-read recover it?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-05 on complex_drawing_1: the region at (2136,1683)-(2188,1798), aspect
h/w = 2.2, reads `099`. Rotated 180 it reads `660` — the plate's true height, and one of
the two numbers the STL gate needs. The neighbouring tall regions read `991` and `911`,
which are the exact values the 2026-09-04 re-score blamed for a 495 x 660 part coming out
as 991 x 911. They are not noise; they are vertical dimensions read the wrong way up.

This sweeps every pair: find the tall regions, re-read each one rotated, and report what
changes. The question it has to answer before any code is written is whether the recovered
numbers are the RIGHT ones — a rotation that turns garbage into different garbage is not a
fix, so each recovered value is checked against the STL's own bounds.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

F = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F / "kernel", F / "vision", F / "eval"):
    sys.path.insert(0, str(p))

import httpx  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
from PIL import Image  # noqa: E402

from stl_ground_truth import metrics  # noqa: E402

OCR = "http://192.168.2.69:8829/ocr"
DPI = 200.0
#: A region taller than this multiple of its width carries rotated text.
TALL = 1.6
#: Pad the crop so the rotated read sees the glyphs' full extent.
PAD = 6


def ocr_image(im: Image.Image):
    b = io.BytesIO()
    im.save(b, "PNG")
    r = httpx.post(
        OCR, files={"file": ("c.png", b.getvalue(), "image/png")},
        data={"language": "japan"}, timeout=300.0,
    )
    r.raise_for_status()
    return r.json().get("results") or []


def first_text(items) -> str:
    for i in items:
        t = str(i.get("text") or "").strip()
        if t:
            return t
    return ""


def main() -> int:
    out_path = Path(sys.argv[1])
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    report = []
    for pdf in sorted(base.glob("*.pdf")):
        stl = pdf.with_suffix(".stl")
        if not stl.exists():
            continue
        truth = sorted(metrics(stl).bounds_mm, reverse=True)
        page = pdfium.PdfDocument(str(pdf))[0].render(scale=DPI / 72.0).to_pil().convert("L")
        W, H = page.size
        items = ocr_image(page)
        rows = []
        for i in items:
            bb = i.get("bbox")
            if not bb:
                continue
            x0, y0, x1, y1 = (float(v) for v in bb[:4])
            w, h = x1 - x0, y1 - y0
            if w <= 0 or h <= 0 or h / w < TALL:
                continue
            crop = page.crop((max(0, int(x0 - PAD)), max(0, int(y0 - PAD)),
                              min(W, int(x1 + PAD)), min(H, int(y1 + PAD))))
            before = first_text(items=[i])
            after = first_text(ocr_image(crop.rotate(180, expand=True)))
            rows.append({
                "bbox": [x0, y0, x1, y1],
                "aspect": round(h / w, 2),
                "before": before,
                "after": after,
                "changed": before != after,
            })
        report.append({"pair": pdf.stem, "truth": truth, "tall_regions": rows,
                       "total_regions": len(items)})
        # ascii-safe console line
        rec = [r for r in rows if r["changed"]]
        hits = [r["after"] for r in rows
                if any(abs(float(t) - _num(r["after"])) < 0.6 for t in truth[:2])]
        print(f"{pdf.stem:22s} truth={[round(t) for t in truth[:2]]} "
              f"regions={len(items):3d} tall={len(rows):2d} changed={len(rec):2d} "
              f"recovered_truth={hits}")
        for r in rows:
            print(f"    aspect {r['aspect']:>4}  {r['before']!r:>10} -> {r['after']!r}")
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nwrote {out_path}")
    return 0


def _num(s: str) -> float:
    import re
    m = re.search(r"\d+(?:\.\d+)?", s or "")
    return float(m.group(0)) if m else -1.0


if __name__ == "__main__":
    raise SystemExit(main())
