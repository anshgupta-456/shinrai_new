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


# Table fixture: a stroked grid whose CANONICAL box is [40, 30, 160, 80] on a
# 200x100pt page. The matching mock ODL JSON (bottom-left [l,b,r,t]) is
# therefore [40, 20, 160, 70] — vertically asymmetric so a dropped flip moves
# the box off the grid.
TABLE_PAGE_W, TABLE_PAGE_H = 200, 100
TABLE_CANONICAL = [40.0, 30.0, 160.0, 80.0]
TABLE_ODL_BBOX = [40.0, 20.0, 160.0, 70.0]


def build_table_grid_pdf() -> bytes:
    # bottom-left rect: x=40, y=100-80=20, w=120, h=50; border + inner lines
    content = (
        b"2 w 0 0 0 RG "
        b"40 20 120 50 re S "  # outer border
        b"40 45 m 160 45 l S "  # inner horizontal
        b"100 20 m 100 70 l S"  # inner vertical
    )
    return _pdf_single_page(TABLE_PAGE_W, TABLE_PAGE_H, content)


# A short born-digital page: a real text layer (Helvetica, one of the standard 14 fonts, so nothing is embedded),
# too sparse for LiteParse to trust without asking OCR to look as well — the shape of an invoice or a cover note.
SHORT_TEXT = "SHORT-TEXT-MARKER Invoice INV-77: total due 4,250 JPY by 30 November 2026, payable to Shristy Trading."


def build_short_text_pdf() -> bytes:
    content = f"BT /F1 9 Tf 20 60 Td ({SHORT_TEXT}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 120]/Resources<</Font<</F1 5 0 R>>>>/Contents 4 0 R>>",
        b"<</Length " + str(len(content)).encode() + b">>\nstream\n" + content + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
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
    out += f"trailer\n<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


def mock_odl_json() -> dict:
    """The recorded-shape ODL JSON for the table fixture (rows/cells form)."""
    return {
        "type": "document",
        "kids": [
            {
                "type": "table",
                "page number": 1,
                "bounding box": TABLE_ODL_BBOX,
                "rows": [
                    {
                        "type": "table row",
                        "cells": [
                            {"type": "cell", "column number": 1, "content": "項目"},
                            {"type": "cell", "column number": 2, "content": "金額"},
                        ],
                    },
                    {
                        "type": "table row",
                        "cells": [
                            {"type": "cell", "column number": 1, "content": "売上高"},
                            {"type": "cell", "column number": 2, "content": "1,591,600"},
                        ],
                    },
                ],
            },
            {
                "type": "paragraph",
                "page number": 1,
                "bounding box": [10, 80, 100, 95],
                "content": "段落テキスト",
            },
        ],
    }


def main() -> None:
    (HERE / "rect_200x100.pdf").write_bytes(build_rect_pdf())
    (HERE / "huge_mediabox_2000x2000.pdf").write_bytes(build_huge_mediabox_pdf())
    (HERE / "table_grid_200x100.pdf").write_bytes(build_table_grid_pdf())
    print("fixtures written:", HERE)


if __name__ == "__main__":
    main()
