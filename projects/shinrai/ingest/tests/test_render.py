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


def test_render_pdf_page_honors_bounded_dpi(client):
    r = client.post(
        "/render",
        files={"file": ("t.pdf", _one_page_pdf(), "application/pdf")},
        data={"page": "1", "dpi": "300"},
    )
    assert r.status_code == 200
    img = Image.open(io.BytesIO(r.content))
    assert abs(img.width - round(200 * 300 / 72)) <= 2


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
    assert r.headers["content-type"] == "image/png"
    assert float(r.headers["x-page-width-pts"]) == 64.0
    assert r.headers["x-page-count"] == "1"


def _multipage_tiff(colors) -> bytes:
    frames = [Image.new("RGB", (40 + 10 * i, 30), c) for i, c in enumerate(colors)]
    buf = io.BytesIO()
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:])
    return buf.getvalue()


def test_render_multipage_tiff_returns_the_requested_page_and_the_real_count(client):
    # A fax is a multi-page TIFF. Rendering always returned frame 1 with a count of 1, so the model (and the
    # citation viewer) could only ever see the cover sheet of a fax whose answer was on page 2.
    tif = _multipage_tiff(["red", "lime", "blue"])
    r = client.post("/render", files={"file": ("fax.tif", tif, "image/tiff")}, data={"page": "2"})
    assert r.status_code == 200
    assert r.headers["x-page-count"] == "3"
    assert float(r.headers["x-page-width-pts"]) == 50.0  # frame 2's own size
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    assert img.getpixel((5, 5)) == (0, 255, 0)


def test_render_multipage_tiff_page_out_of_range_422(client):
    r = client.post("/render", files={"file": ("fax.tif", _multipage_tiff(["red", "blue"]), "image/tiff")}, data={"page": "3"})
    assert r.status_code == 422


def test_render_animated_gif_is_one_page(client):
    frames = [Image.new("RGB", (20, 20), c) for c in ("red", "blue")]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:])
    r = client.post("/render", files={"file": ("banner.gif", buf.getvalue(), "image/gif")})
    assert r.status_code == 200
    assert r.headers["x-page-count"] == "1"


def test_render_image_jpeg_max_edge_keeps_point_dims(client):
    buf = io.BytesIO()
    Image.new("RGB", (800, 400), "white").save(buf, format="PNG")
    r = client.post(
        "/render",
        files={"file": ("t.png", buf.getvalue(), "image/png")},
        data={"max_edge": "200", "format": "jpeg", "quality": "50"},
    )
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"
    assert float(r.headers["x-page-width-pts"]) == 800.0
    assert float(r.headers["x-page-height-pts"]) == 400.0
    img = Image.open(io.BytesIO(r.content))
    assert img.format == "JPEG"
    assert img.width == 200 and img.height == 100


def test_render_garbage_422(client):
    r = client.post("/render", files={"file": ("t.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 422


def test_render_forbidden_extension_422(client):
    r = client.post("/render", files={"file": ("t.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 422


def test_ingest_text_family_fallback(client):
    """json/yaml/xml/log/html land via the plaintext lane — never a 500."""
    cases = [
        ("a.json", b'{"title":"JSON\xe8\xa9\xa6\xe9\xa8\x93","body":"\xe6\x9c\xac\xe6\x96\x87"}'),
        ("a.yaml", "title: YAML試験\nbody: 本文です\n".encode()),
        ("a.xml", "<doc><body>XML本文</body></doc>".encode()),
        ("a.log", b"level=INFO msg=log line one\n"),
        ("a.html", "<html><script>x()</script><body><h1>見出し</h1><p>本文</p></body></html>".encode()),
    ]
    for name, payload in cases:
        r = client.post(
            "/ingest",
            data={"tenant_id": "t-a", "product": "corporate"},
            files={"file": (name, payload, "application/octet-stream")},
        )
        assert r.status_code == 200, (name, r.text)
        chunks = r.json()["chunks"]
        assert chunks and chunks[0]["content"].strip(), name
    # html: tags and scripts stripped, the visible JA text kept
    assert "見出し" in chunks[0]["content"] and "script" not in chunks[0]["content"]


def test_ingest_unsupported_binary_415(client):
    r = client.post(
        "/ingest",
        data={"tenant_id": "t-a", "product": "corporate"},
        files={"file": ("a.bin", b"\x00\x01\x02\xff\xfe binary", "application/octet-stream")},
    )
    assert r.status_code in (415, 422)
    assert "ja" in r.json()["error"]


def test_ingest_image_via_ocr_lane(monkeypatch):
    """Standalone images wrap into a 1px=1pt PDF and ride the NORMAL PDF
    lane (no ImageMagick/gs, no network code in this tree)."""
    import io

    from PIL import Image

    from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

    seen = {}

    class FakeItem:
        def __init__(self):
            self.text, self.confidence = "領収書", 0.97
            self.x, self.y, self.width, self.height = 10.0, 5.0, 80.0, 15.0

    class FakePage:
        text = "領収書"
        text_items = [FakeItem()]

    class FakeResult:
        pages = [FakePage()]

    class FakeEngine:
        def parse(self, path):
            seen["suffix"] = str(path).rsplit(".", 1)[-1]
            seen["bytes"] = open(path, "rb").read(5)
            return FakeResult()

    parser = LiteParseTextParser(ocr_server_url="http://ocr-test:8829/ocr")
    monkeypatch.setattr(LiteParseTextParser, "_engine", lambda self, dpi=None: FakeEngine())
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(buf, format="PNG")
    doc = parser.parse(buf.getvalue(), "receipt.png")
    assert seen["suffix"] == "pdf" and seen["bytes"] == b"%PDF-"
    assert doc.page_count == 1 and "領収書" in doc.text
    assert doc.parser_meta["image_px"] == [200, 100]
    assert doc.layout_regions and doc.layout_regions[0].bbox == [10.0, 5.0, 90.0, 20.0]


def test_ingest_unsupported_binary_415(client):
    r = client.post(
        "/ingest",
        data={"tenant_id": "t-a", "product": "corporate"},
        files={"file": ("a.bin", b"\x00\x01\x02\xff\xfe binary", "application/octet-stream")},
    )
    assert r.status_code in (415, 422)
    assert "ja" in r.json()["error"]
