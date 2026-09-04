"""vector_pdf — exact ink from a vector PDF, through the binder and the §6 mask.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The fixture is written by hand: a valid single-page PDF with a sheet frame, a 300 x 400 pt
part rectangle, a stray leader line, and four text runs — the width above the part, the
height beside it, a feature dimension inside it, and 991 in the corner where "the two
largest linears" would find it.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

pdfium = pytest.importorskip("pypdfium2")

import reprojection_masks  # noqa: E402
import vector_pdf as vpdf  # noqa: E402
from engineering_parser.dimensions import parse_dimensions_from_ocr  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402


def write_minimal_pdf(path: Path) -> Path:
    content = b"""
2 w
20 20 555 802 re S
150 250 300 400 re S
1 w
200 300 m 260 300 l S
BT /F1 14 Tf 285 665 Td (495) Tj ET
BT /F1 14 Tf 110 445 Td (660) Tj ET
BT /F1 14 Tf 480 60 Td (991) Tj ET
BT /F1 14 Tf 320 420 Td (60) Tj ET
"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def render(pdf: Path, png: Path, dpi: int = 200) -> Path:
    doc = pdfium.PdfDocument(str(pdf))
    doc[0].render(scale=dpi / 72.0).to_pil().convert("RGB").save(png)
    return png


def test_segments_and_texts_are_exact(tmp_path):
    vp = vpdf.extract_vector_page(write_minimal_pdf(tmp_path / "d.pdf"))
    assert vp is not None and vp.is_drawing
    assert (vp.width_pt, vp.height_pt) == (595.0, 842.0)
    assert len(vp.segments) == 9, vp.notes  # frame 4 + part 4 + leader 1
    assert sorted(t.text for t in vp.texts) == ["495", "60", "660", "991"]
    w = next(t for t in vp.texts if t.text == "495")
    # 285..308 pt wide, 665..675 pt high, y flipped to top-left
    assert abs(w.bbox_pt[0] - 285.2) < 0.5 and abs(w.bbox_pt[1] - (842 - 675.1)) < 0.5


def test_the_outline_is_the_part_not_the_frame(tmp_path):
    vp = vpdf.extract_vector_page(write_minimal_pdf(tmp_path / "d.pdf"))
    bbox, polygon, notes = vpdf.vector_outline(vp)
    assert bbox is not None, notes
    x0, y0, x1, y1 = bbox
    assert abs(x0 - 150 / 595) < 1e-3 and abs(x1 - 450 / 595) < 1e-3
    assert abs(y0 - (842 - 650) / 842) < 1e-3 and abs(y1 - (842 - 250) / 842) < 1e-3
    assert polygon is not None and len(polygon) == 4, "a rectangle chains into one loop"
    assert any(n.startswith("outline_loop=") for n in notes)


def test_a_scan_has_no_segments_and_is_not_a_drawing(tmp_path):
    # No paths at all: the extractor reports it rather than inventing an outline.
    pdf = tmp_path / "blank.pdf"
    write_minimal_pdf(pdf)
    data = pdf.read_bytes().replace(b"20 20 555 802 re S", b"").replace(b"150 250 300 400 re S", b"").replace(b"200 300 m 260 300 l S", b"")
    pdf.write_bytes(data)
    vp = vpdf.extract_vector_page(pdf)
    assert vp is not None and not vp.is_drawing


def test_regions_position_the_numbers_for_the_binder(tmp_path):
    vp = vpdf.extract_vector_page(write_minimal_pdf(tmp_path / "d.pdf"))
    regions = vpdf.vector_regions(vp)
    assert [r["text"] for r in regions] == ["495", "660", "991", "60"]
    dims = parse_dimensions_from_ocr("495 660 991 60", regions)
    positioned = {d.value: d.region_id for d in dims if d.bbox}
    assert positioned == {495.0: "vt1", 660.0: "vt2", 991.0: "vt3", 60.0: "vt4"}


def test_number_token_matches_a_region_spelled_differently():
    regions = [{"id": "r", "page": 1, "bbox": [1, 1, 2, 2], "text": "495"}]
    dims = parse_dimensions_from_ocr("495 mm", regions)
    assert dims and dims[0].region_id == "r"
    assert parse_dimensions_from_ocr("4950 mm", regions)[0].region_id is None, "no substring games"


def test_pipeline_a_uses_the_exact_outline_and_leaves_the_sidecar(tmp_path, monkeypatch):
    import pipeline_a

    monkeypatch.delenv("FACTORY_VECTOR_PDF", raising=False)
    monkeypatch.delenv("FACTORY_EXTENT_BINDING", raising=False)
    monkeypatch.setenv("FACTORY_SKETCH_RENDER_DPI", "200")
    pdf = write_minimal_pdf(tmp_path / "drawing.pdf")
    png = render(pdf, tmp_path / "page-1.png", dpi=200)
    res = asyncio.run(pipeline_a.run_pipeline_a(
        pdf, ocr_text="495 660 991 60", payload={"regions": [], "metadata": {}}, vision_images=[png],
    ))
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0), "the numbers beside the exact outline"
    meta = ir.metadata or {}
    assert meta.get("vector_pdf", {}).get("segments") == 9
    assert meta.get("extent_binding", {}).get("width", {}).get("region_id") == "vt1"
    sidecar = vpdf.sidecar_path(png)
    assert sidecar.is_file(), "the exact outline was left beside the rendered page"
    data = vpdf.read_outline_sidecar(png)
    assert data and len(data["polygon"]) == 4


def test_the_mask_prefers_the_exact_outline(tmp_path):
    png = tmp_path / "page-1.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)  # unreadable to any raster lane
    poly = [(0.25, 0.23), (0.76, 0.23), (0.76, 0.70), (0.25, 0.70)]  # 300 x 400 pt on A4
    assert vpdf.write_outline_sidecar(png, poly, (0.25, 0.23, 0.76, 0.70), (595.0, 842.0))
    right = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
    }).ir
    wrong = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 660, "height": 495}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
    }).ir
    ok = reprojection_masks.reprojection_report(right, png)
    bad = reprojection_masks.reprojection_report(wrong, png)
    assert ok is not None and ok.ok, ok
    assert bad is not None and not bad.ok
