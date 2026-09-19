"""§9.0 D5 — PDF text layer is a third SOURCE, not a third recogniser."""
from __future__ import annotations

import pytest

from drawing_pipeline.ocr.pdftext import from_runs

# Minimal 1-page PDF with no text operators — a raster-only sheet is the empty set.
_RASTER_PDF = b"""%PDF-1.1
1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj
2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj
3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] /Contents 4 0 R >>endobj
4 0 obj<< /Length 0 >>stream
endstream
endobj
xref
0 5
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000196 00000 n 
trailer<< /Size 5 /Root 1 0 R >>
startxref
245
%%EOF
"""


def test_from_runs_keeps_the_exact_text_and_the_exact_box() -> None:
    reads = from_runs(
        (
            {
                "page": 1,
                "bbox_px": (10.0, 20.0, 110.0, 40.0),
                "text": "φ12",
            },
        )
    )
    assert len(reads) == 1
    item = reads[0]
    assert item["engine"] == "pdftext"
    assert item["page"] == 1
    assert item["bbox_px"] == (10.0, 20.0, 110.0, 40.0)
    assert item["text"] == "φ12"
    assert item["confidence"] == 1.0


def test_empty_layer_is_an_empty_set() -> None:
    assert from_runs(()) == ()


def test_raster_only_pdf_is_an_empty_set(tmp_path) -> None:
    pytest.importorskip("pypdfium2")
    from drawing_pipeline.ocr.pdftext import extract_runs

    path = tmp_path / "blank.pdf"
    path.write_bytes(_RASTER_PDF)
    assert extract_runs(path) == ()


def test_embedded_text_layer_is_exact_text_and_a_box(tmp_path) -> None:
    pytest.importorskip("pypdfium2")
    from drawing_pipeline.ocr.pdftext import extract_runs

    path = tmp_path / "hello.pdf"
    path.write_bytes(_TEXT_PDF)
    runs = extract_runs(path, dpi=72)
    assert runs
    joined = "".join(item["text"] for item in runs)
    assert "HELLO" in joined.replace(" ", "")
    assert runs[0]["page"] == 1
    assert len(runs[0]["bbox_px"]) == 4


# Helvetica "HELLO" on a 72pt page. Boxes come from the text layer, not OCR.
_TEXT_PDF = b"""%PDF-1.1
1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj
2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj
3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj
4 0 obj<< /Length 44 >>stream
BT /F1 12 Tf 20 100 Td (HELLO) Tj ET
endstream
endobj
5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000268 00000 n 
0000000362 00000 n 
trailer<< /Size 6 /Root 1 0 R >>
startxref
434
%%EOF
"""
