"""Render endpoint tests — page PNG + dims headers + fail-closed 422s."""
import io

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from shinrai_ingest.server import build_app


@pytest.fixture()
def client():
    return TestClient(build_app())


def _one_page_pdf() -> bytes:
    doc = pdfium.PdfDocument.new()
    doc.new_page(200, 300)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_render_pdf_page_png_with_dims(client):
    r = client.post(
        "/render",
        files={"file": ("t.pdf", _one_page_pdf(), "application/pdf")},
        data={"page": "1"},
    )
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert float(r.headers["x-page-width-pts"]) == pytest.approx(200.0)
    assert float(r.headers["x-page-height-pts"]) == pytest.approx(300.0)
    assert r.headers["x-page-count"] == "1"
    img = Image.open(io.BytesIO(r.content))
    assert img.format == "PNG"
    # 150 dpi: 200pt * 150/72 ≈ 417px
    assert abs(img.width - round(200 * 150 / 72)) <= 2


def test_render_page_out_of_range_422(client):
    r = client.post(
        "/render",
        files={"file": ("t.pdf", _one_page_pdf(), "application/pdf")},
        data={"page": "9"},
    )
    assert r.status_code == 422
    assert "ja" in r.json()["error"]


def test_render_image_passthrough(client):
    buf = io.BytesIO()
    Image.new("RGB", (64, 32), "white").save(buf, format="PNG")
    r = client.post("/render", files={"file": ("t.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    assert float(r.headers["x-page-width-pts"]) == 64.0
    assert r.headers["x-page-count"] == "1"


def test_render_garbage_422(client):
    r = client.post("/render", files={"file": ("t.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 422


def test_render_forbidden_extension_422(client):
    r = client.post("/render", files={"file": ("t.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 422
