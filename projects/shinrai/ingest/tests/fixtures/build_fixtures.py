"""Deterministic fixture-PDF builder (no engine deps — hand-emitted PDF).

Fixtures are BUILT, never hand-transcribed (the same-length-base64
corruption lesson). Rect-only content streams: zero font rasterization →
the overlay goldens are stable across platforms/pdfium builds.

Run: uv run python tests/fixtures/build_fixtures.py
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

# The known truth the overlay tests assert against (canonical top-left points):
# page 200x100pt, one BLUE filled rect at [50, 20, 120, 45]. Deliberately
# VERTICALLY ASYMMETRIC: a bottom-left/top-left confusion moves the box
# (a symmetric fixture would make the wrong-convention check vacuous).
RECT_PAGE_W, RECT_PAGE_H = 200, 100
RECT_CANONICAL = [50.0, 20.0, 120.0, 45.0]

# DoS fixture: a huge-MediaBox page (2000x2000pt). At dpi=300 that is
# 2000*2000*(300/72)^2 ≈ 69 MPix — over the ~50 MPix/page budget.
HUGE_PAGE_W = HUGE_PAGE_H = 2000


def _pdf_single_page(width: int, height: int, content: bytes) -> bytes:
    """Emit a minimal valid one-page PDF with a byte-accurate xref."""
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {width} {height}]/Contents 4 0 R>>".encode(),
        b"<</Length " + str(len(content)).encode() + b">>\nstream\n" + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    )
    return bytes(out)


def build_rect_pdf() -> bytes:
    # PDF content streams use a BOTTOM-LEFT origin: canonical y [40,60] on a
    # 100pt page → re-rect at y=100-60=40, h=20.
    x0, y0, x1, y1 = RECT_CANONICAL
    llx, lly = x0, RECT_PAGE_H - y1
    w, h = x1 - x0, y1 - y0
    content = f"0 0 1 rg {llx:g} {lly:g} {w:g} {h:g} re f".encode()
    return _pdf_single_page(RECT_PAGE_W, RECT_PAGE_H, content)


def build_huge_mediabox_pdf() -> bytes:
    return _pdf_single_page(HUGE_PAGE_W, HUGE_PAGE_H, b"1 0 0 rg 10 10 50 50 re f")


def main() -> None:
    (HERE / "rect_200x100.pdf").write_bytes(build_rect_pdf())
    (HERE / "huge_mediabox_2000x2000.pdf").write_bytes(build_huge_mediabox_pdf())
    print("fixtures written:", HERE)


if __name__ == "__main__":
    main()
