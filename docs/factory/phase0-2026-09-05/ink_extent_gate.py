"""Score the ink lane on the one thing that decides whether its IR can ever win: EXTENT.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS IS THE RIGHT SCOREBOARD. Everything this lane has been steered by — `part_face`
coverage, loop-candidate counts, bound rate — measures the lane against itself. The STL gate
measures what ships, and on 2026-09-05 it showed Pipeline A's IR losing to the model's on all
five pairs *because its plate was wrong* (190 x 1110 for a 495 x 660 part). Extent
correctness is therefore the gate that matters, and the ground truth for it is free: the
customer's solid has a bounding box.

Orientation-independent, like `stl_ground_truth.compare`: both pairs sorted descending before
comparing, because a part modelled on its side is the same part.

No GPU. No goldens. The OCR is the live service on the H200.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

F = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F / "kernel", F / "vision", F / "eval"):
    sys.path.insert(0, str(p))

import httpx  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

import pipeline_a  # noqa: E402
from engineering_parser.ink_dimensions import detect_dimension_lines  # noqa: E402
from engineering_parser.ink_faces import part_face  # noqa: E402
from stl_ground_truth import metrics  # noqa: E402

OCR = "http://192.168.2.69:8829/ocr"
DPI = 200.0
TOL = 0.02


#: The orientations production actually sends (`factory_ocr.DIRECT_OCR_ORIENTATIONS`).
#: THIS HARNESS OMITTED IT until 2026-09-06, and the omission was not cosmetic: without
#: it the service reads a JIS vertical dimension upside-down, so `660` came back as `099`
#: and `550`, `215` and `200` did not come back at all. Every number this gate produced
#: before that date was measured against an OCR configured worse than the product's.
OCR_ORIENTATIONS = "0,90,270"


def ocr_page(png: Path):
    with open(png, "rb") as fh:
        r = httpx.post(
            OCR, files={"file": ("p.png", fh.read(), "image/png")},
            data={"language": "japan", "orientations": OCR_ORIENTATIONS},
            timeout=400.0,
        )
    r.raise_for_status()
    return r.json().get("results") or []


def main() -> int:
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    tmp = Path(sys.argv[1])
    tmp.mkdir(parents=True, exist_ok=True)
    rows = []
    sys.stdout.write(
        "%-20s %-16s %-16s %8s  %-6s %-5s %-5s %s\n"
        % ("pair", "ink extent", "truth", "err", "PASS", "face", "spans", "extent sources")
    )
    for pdf in sorted(base.glob("*.pdf")):
        stl = pdf.with_suffix(".stl")
        if not stl.exists():
            continue
        truth = sorted(metrics(stl).bounds_mm, reverse=True)[:2]

        doc = pdfium.PdfDocument(str(pdf))
        png = tmp / "e.png"
        doc[0].render(scale=DPI / 72.0).to_pil().convert("L").save(png)
        items = ocr_page(png)
        text = " ".join(str(i.get("text") or "") for i in items)
        regions = [
            {"id": f"r{n}", "page": 1, "bbox": i.get("bbox"), "text": i.get("text"), "confidence": 1.0}
            for n, i in enumerate(items) if i.get("bbox")
        ]

        face, _fn = part_face(png, dpi=DPI)
        spans, _dn = detect_dimension_lines(png, dpi=DPI)

        try:
            pa = asyncio.run(
                pipeline_a.run_pipeline_a(
                    png, ocr_text=text, payload={"regions": regions, "metadata": {}},
                    vision_images=[png],
                )
            )
        except Exception as exc:  # noqa: BLE001
            sys.stdout.write("%-20s EXCEPTION %s\n" % (pdf.stem, type(exc).__name__))
            continue

        ir = pa.validation.ir
        got = None
        sources: list[str] = []
        if ir is not None:
            rect = next((e for e in ir.entities if e.kind == "rect"), None)
            if rect is not None:
                got = sorted([float(rect.width), float(rect.height)], reverse=True)
            sources = sorted({
                str(getattr(d, "source", "") or "?")
                for d in ir.dimensions
                if str(getattr(d, "target", "") or "").startswith(("plate", "rect"))
            })

        if got:
            err = max(abs(g - t) / t for g, t in zip(got, truth))
            ok = err <= TOL
            sys.stdout.write(
                "%-20s %-16s %-16s %7.1f%%  %-6s %-5s %-5d %s\n"
                % (pdf.stem, "%.0f x %.0f" % tuple(got), "%.0f x %.0f" % tuple(truth),
                   100 * err, "yes" if ok else "NO", "yes" if face else "no",
                   len(spans), ",".join(sources) or "-")
            )
        else:
            err, ok = None, False
            sys.stdout.write(
                "%-20s %-16s %-16s %8s  %-6s %-5s %-5d %s\n"
                % (pdf.stem, "(no plate)", "%.0f x %.0f" % tuple(truth), "-", "NO",
                   "yes" if face else "no", len(spans), ",".join(sources) or "-")
            )
        rows.append({
            "pair": pdf.stem, "got": got, "truth": truth, "err": err, "pass": ok,
            "face": bool(face), "spans": len(spans), "sources": sources,
            "confidence": pa.confidence, "skipped_vlm": pa.skipped_vlm,
        })

    passed = sum(1 for r in rows if r["pass"])
    sys.stdout.write("\n=== ink-lane extent gate: %d/%d within %.0f%% ===\n" % (passed, len(rows), 100 * TOL))
    within = [r for r in rows if r["err"] is not None]
    if within:
        sys.stdout.write("errors: %s\n" % ", ".join("%.0f%%" % (100 * r["err"]) for r in within))
    sys.stdout.write("faces found: %d/%d   pages with >=2 dimension spans: %d/%d\n" % (
        sum(1 for r in rows if r["face"]), len(rows),
        sum(1 for r in rows if r["spans"] >= 2), len(rows),
    ))
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("ink_extent_gate.json")
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write("wrote %s\n" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
