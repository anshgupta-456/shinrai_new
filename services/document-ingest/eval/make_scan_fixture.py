"""Build silver-GT scan fixtures from born-digital JA PDFs (INGEST-PLAN step 10).

For each input: (1) extract GT text via LiteParse on the born-digital
original (trusted text layer), (2) rasterize every page at 300 DPI via
pypdfium2 and re-wrap the images into a text-free 'scanned' PDF.
The scan exercises the FULL OCR path; recall is scored against the GT.

⚠️ CAVEAT (carried from G0): rasterized born-digital is an artificial scan —
genuinely-scanned validation deepens at P5 with real datasets.

Run on the Mac (ingest venv): uv run python eval/make_scan_fixture.py <pdf...>
Outputs <name>.scan.pdf + <name>.gt.txt next to eval/fixtures/.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser  # noqa: E402

OUT = Path(__file__).resolve().parent / "fixtures"
DPI = 300.0


def rasterize_to_scan_pdf(pdf_bytes: bytes) -> bytes:
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        images: list[Image.Image] = []
        for i in range(len(doc)):
            bitmap = doc[i].render(scale=DPI / 72.0)
            img = bitmap.to_pil().convert("RGB")
            images.append(img)
    finally:
        doc.close()
    buf = io.BytesIO()
    # PIL multi-page PDF: images only, zero text layer, correct page size via dpi
    images[0].save(buf, format="PDF", save_all=True, append_images=images[1:], resolution=DPI)
    return buf.getvalue()


def main(paths: list[str]) -> None:
    OUT.mkdir(exist_ok=True)
    parser = LiteParseTextParser(ocr_server_url=None)
    for p in paths:
        src = Path(p)
        data = src.read_bytes()
        gt = parser.parse(data, src.name).text
        scan = rasterize_to_scan_pdf(data)
        stem = src.stem.split("_")[0].lower()
        (OUT / f"{stem}.gt.txt").write_text(gt, encoding="utf-8")
        (OUT / f"{stem}.scan.pdf").write_bytes(scan)
        print(f"{stem}: gt={len(gt)} chars, scan={len(scan)//1024}KB")


if __name__ == "__main__":
    main(sys.argv[1:])
