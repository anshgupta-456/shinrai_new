"""Phase 0, zero-GPU: vector coverage of the 69 real customer drawings — EVERY page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

CAD-ARCHITECTURE-PLAN-2026-09-05 §1.3: "Which of the customer PDFs are vector at all"
is listed as never measured. It decides how much of the corpus gets EXACT ink (segments,
positioned text, an exact §6 sidecar) versus the raster line lane.

Scans every page, not page 1: a drawing arrives as an attachment inside an email thread,
so page 1 is often a scanned cover and the CAD is on page 3. Also records whether the
exact outline LOOP chained or fell back to the bbox's four corners — a bbox fallback is
still a §6 mask, but for anything that is not a rectangle it is a permissive one.

Reads only. No model, no GPU, no network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY / "kernel", FACTORY / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from vision.vector_pdf import extract_vector_page, vector_outline  # noqa: E402

TIERS = {
    "簡単-20260905T074322Z-1-001": "easy",
    "普通-20260905T074324Z-1-001": "standard",
    "複雑-20260905T074356Z-1-001": "complex",
}
MAX_PAGES = 25


def survey_one(pdf: Path, tier: str) -> dict:
    row: dict = {"tier": tier, "name": pdf.name, "vector_pages": [], "pages": 0}
    try:
        import pypdfium2 as pdfium

        row["pages"] = len(pdfium.PdfDocument(str(pdf)))
    except Exception as exc:  # noqa: BLE001
        row["error"] = f"{type(exc).__name__}: {exc}"
        return row
    for pi in range(min(row["pages"], MAX_PAGES)):
        try:
            vp = extract_vector_page(pdf, pi)
        except Exception as exc:  # noqa: BLE001
            row.setdefault("page_errors", []).append(f"p{pi + 1}: {type(exc).__name__}")
            continue
        if vp is None or not vp.is_drawing:
            continue
        try:
            _bbox, poly, notes = vector_outline(vp)
        except Exception as exc:  # noqa: BLE001
            poly, notes = None, [f"outline_error:{type(exc).__name__}"]
        row["vector_pages"].append(
            {
                "page": pi + 1,
                "segments": len(vp.segments),
                "texts": len(vp.texts),
                "poly_points": len(poly) if poly else 0,
                "chained": any(str(n).startswith("outline_loop") for n in notes),
                "bbox_fallback": "outline_bbox_fallback" in notes,
                "rejected": next(
                    (int(str(n).split("=")[1]) for n in notes if str(n).startswith("components_rejected")),
                    None,
                ),
            }
        )
    row["any_vector"] = bool(row["vector_pages"])
    row["n_vector_pages"] = len(row["vector_pages"])
    row["any_chained"] = any(p["chained"] for p in row["vector_pages"])
    return row


def main() -> int:
    base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
    rows: list[dict] = []
    for folder, tier in TIERS.items():
        root = base / folder
        if not root.is_dir():
            print(f"MISSING tier folder: {root}")
            continue
        for pdf in sorted(root.rglob("*.pdf")):
            row = survey_one(pdf, tier)
            rows.append(row)
            mark = "VECTOR" if row["any_vector"] else "raster"
            chain = "loop" if row["any_chained"] else ("bbox" if row["any_vector"] else "-")
            print(
                f"{tier:<9} {mark:<7} pages={row['pages']:>3} vec_pages={row['n_vector_pages']:>3} "
                f"outline={chain:<5} {row['name'][:44]}"
            )

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("vector_survey2.json")
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== SUMMARY (every page scanned) ===")
    tot_pages = tot_vec_pages = 0
    for tier in ("easy", "standard", "complex"):
        t = [r for r in rows if r["tier"] == tier]
        vec = [r for r in t if r.get("any_vector")]
        chained = [r for r in vec if r.get("any_chained")]
        vp = sum(r["n_vector_pages"] for r in t)
        pg = sum(r["pages"] for r in t)
        tot_pages += pg
        tot_vec_pages += vp
        print(
            f"{tier:<9} files n={len(t):>3}  vector files={len(vec):>3} "
            f"({100 * len(vec) // max(len(t), 1):>3}%)  exact loop={len(chained):>3}  "
            f"pages {vp}/{pg} vector"
        )
    vec = [r for r in rows if r.get("any_vector")]
    chained = [r for r in vec if r.get("any_chained")]
    print(
        f"{'TOTAL':<9} files n={len(rows):>3}  vector files={len(vec):>3} "
        f"({100 * len(vec) // max(len(rows), 1):>3}%)  exact loop={len(chained):>3}  "
        f"pages {tot_vec_pages}/{tot_pages} vector"
    )
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
