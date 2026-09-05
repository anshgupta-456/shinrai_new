"""Phase 0, zero-GPU: does the RASTER INK LANE find anything on real customer scans?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

CAD-ARCHITECTURE-PLAN-2026-09-05 §1.3: "The raster ink lane, side-view depth, part crops
and best-of-N: replayed on synthetic sheets only." The vector survey showed 94% of the
real corpus is raster, so this lane carries almost all of the work and has never been
pointed at a real page.

This does NOT score accuracy — there are no hand-verified outlines to score against yet
(that is Phase 2's gate, and §7 item 2's two hours of an engineer). It measures COVERAGE
and the failure modes, which is what decides whether the lane is worth calibrating:

  * part_face             — is a thick-line face found at all, and what fraction of the page
  * detect_dimension_lines — how many measured spans, which is what gives mm/px

Rasterises with pypdfium2 at the pipeline's own DPI. Reads only. No model, no GPU.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY / "kernel", FACTORY / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from vision.engineering_parser.ink_dimensions import detect_dimension_lines  # noqa: E402
from vision.engineering_parser.ink_faces import part_face  # noqa: E402

TIERS = {
    "簡単-20260905T074322Z-1-001": "easy",
    "普通-20260905T074324Z-1-001": "standard",
    "複雑-20260905T074356Z-1-001": "complex",
}
DPI = 200.0
MAX_PAGES = 6  # the drawing is in the first few pages; 21-page threads are email noise


def render(pdf: Path, page_index: int, out: Path) -> Path | None:
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(pdf))
        if page_index >= len(doc):
            return None
        pil = doc[page_index].render(scale=DPI / 72.0).to_pil()
        pil.convert("L").save(out)
        return out
    except Exception:  # noqa: BLE001
        return None


def survey_page(png: Path) -> dict:
    face, fnotes = part_face(png, dpi=DPI)
    lines, dnotes = detect_dimension_lines(png, dpi=DPI)
    row: dict = {
        "face": bool(face),
        "face_notes": [n for n in fnotes if not str(n).startswith("kernel_px")][:3],
        "dim_lines": len(lines),
    }
    if face:
        row.update(
            {
                "area_frac": round(face.area_frac, 4),
                "corners": face.corner_count,
                "aspect": round(face.aspect, 3),
                "stroke_px": round(face.stroke_px, 2),
                "holes": len(face.holes),
                "poly_points": len(face.polygon),
            }
        )
    return row


def main() -> int:
    base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
    tmp = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("_ink_tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for folder, tier in TIERS.items():
        root = base / folder
        if not root.is_dir():
            continue
        for pdf in sorted(root.rglob("*.pdf")):
            try:
                import pypdfium2 as pdfium

                npages = len(pdfium.PdfDocument(str(pdf)))
            except Exception:  # noqa: BLE001
                npages = 0
            frow: dict = {"tier": tier, "name": pdf.name, "pages": npages, "page_rows": []}
            for pi in range(min(npages, MAX_PAGES)):
                png = tmp / f"p{pi}.png"
                if render(pdf, pi, png) is None:
                    continue
                pr = survey_page(png)
                pr["page"] = pi + 1
                frow["page_rows"].append(pr)
            faces = [p for p in frow["page_rows"] if p["face"]]
            frow["pages_scanned"] = len(frow["page_rows"])
            frow["pages_with_face"] = len(faces)
            frow["max_dim_lines"] = max((p["dim_lines"] for p in frow["page_rows"]), default=0)
            rows.append(frow)
            best = max(faces, key=lambda p: p.get("area_frac", 0), default=None)
            print(
                f"{tier:<9} face={frow['pages_with_face']}/{frow['pages_scanned']} "
                f"dims={frow['max_dim_lines']:>4} "
                f"area={best.get('area_frac') if best else '-':<8} "
                f"corners={best.get('corners') if best else '-':<4} "
                f"holes={best.get('holes') if best else '-':<4} {frow['name'][:38]}"
            )

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("ink_survey.json")
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== SUMMARY — raster ink lane on real pages ===")
    for tier in ("easy", "standard", "complex"):
        t = [r for r in rows if r["tier"] == tier]
        with_face = [r for r in t if r["pages_with_face"]]
        with_dims = [r for r in t if r["max_dim_lines"] > 0]
        two_dims = [r for r in t if r["max_dim_lines"] >= 2]
        print(
            f"{tier:<9} files={len(t):>3}  any face={len(with_face):>3} "
            f"({100 * len(with_face) // max(len(t), 1):>3}%)  any dim-line={len(with_dims):>3}  "
            f">=2 dim-lines={len(two_dims):>3}"
        )
    with_face = [r for r in rows if r["pages_with_face"]]
    with_dims = [r for r in rows if r["max_dim_lines"] > 0]
    two = [r for r in rows if r["max_dim_lines"] >= 2]
    print(
        f"{'TOTAL':<9} files={len(rows):>3}  any face={len(with_face):>3} "
        f"({100 * len(with_face) // max(len(rows), 1):>3}%)  any dim-line={len(with_dims):>3}  "
        f">=2 dim-lines={len(two):>3}"
    )
    # why a face was refused, when it was
    reasons: dict[str, int] = {}
    for r in rows:
        for p in r["page_rows"]:
            if not p["face"]:
                for n in p["face_notes"]:
                    key = str(n).split("=")[0]
                    reasons[key] = reasons.get(key, 0) + 1
    print("\nface refusal reasons (per page):")
    for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:10]:
        print(f"  {k}: {v}")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
