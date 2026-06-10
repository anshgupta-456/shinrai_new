"""guards.py gate (INGEST-PLAN step 4) — every fail-closed edge, including
the huge-MediaBox DoS fixture (THE HIGH FIX) and ns smuggling shapes.
"""
from __future__ import annotations

import io
import zipfile

import pytest
import pypdfium2 as pdfium

import PIL.Image

from shinrai_ingest.guards import (
    GuardRejection,
    MAX_DPI,
    MAX_UPLOAD_BYTES,
    MAX_ZIP_MEMBERS,
    PIXEL_BUDGET_PER_PAGE,
    check_forbidden_extension,
    check_page_count,
    check_pixel_budget,
    check_upload_size,
    check_zip_bomb,
    require_ns,
    scrub_nul,
)
from tests.fixtures.build_fixtures import build_huge_mediabox_pdf


# ── ns guard ─────────────────────────────────────────────────────────────────
def test_ns_accepts_exact_valid_pairs():
    assert require_ns("tenant-1", "corporate") == ("tenant-1", "corporate")
    assert require_ns("学園-01", "education") == ("学園-01", "education")


@pytest.mark.parametrize(
    "tenant,product",
    [
        (None, "corporate"),
        ("", "corporate"),
        ("   ", "corporate"),
        (["t1", "t2"], "corporate"),  # duplicate-field smuggling → list → reject
        ("t1\nX", "corporate"),  # CR/LF injection
        ("t" * 300, "corporate"),  # oversized
        ("t1", None),
        ("t1", ""),
        ("t1", "Corporate"),  # case-exact only
        ("t1", "corp"),
        ("t1", ["corporate", "education"]),  # smuggling
        ("t1", "corporate "),  # no trimming forgiveness — default-DENY
    ],
)
def test_ns_default_deny_422(tenant, product):
    with pytest.raises(GuardRejection) as e:
        require_ns(tenant, product)
    assert e.value.status_code == 422
    assert e.value.detail_ja  # bilingual error present


# ── upload shape ─────────────────────────────────────────────────────────────
def test_oversize_upload_413():
    with pytest.raises(GuardRejection) as e:
        check_upload_size(b"x" * (MAX_UPLOAD_BYTES + 1))
    assert e.value.status_code == 413
    check_upload_size(b"x")  # small is fine


@pytest.mark.parametrize("name", ["a.svg", "b.EPS", "c.ps", "d.ai"])
def test_forbidden_vector_formats_415(name):
    with pytest.raises(GuardRejection) as e:
        check_forbidden_extension(name)
    assert e.value.status_code == 415


def test_allowed_extensions_pass():
    # PDF + plain text are the AGPL-clean P4·6 surface
    for name in ("a.pdf", "d.txt", "e.md", "noext"):
        check_forbidden_extension(name)


@pytest.mark.parametrize("name", ["b.docx", "c.xlsx", "f.png", "g.jpg", "h.pptx"])
def test_office_and_image_deferred_415(name):
    # office/image funnel needs ghostscript (AGPL) — deferred, clean 415
    with pytest.raises(GuardRejection) as e:
        check_forbidden_extension(name)
    assert e.value.status_code == 415


def test_zip_member_bomb_rejected_pre_expand():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(MAX_ZIP_MEMBERS + 1):
            zf.writestr(f"m{i}", b"")
    with pytest.raises(GuardRejection) as e:
        check_zip_bomb(buf.getvalue())
    assert e.value.status_code == 413


def test_zip_size_bomb_rejected_by_declared_size(monkeypatch):
    # declared-size branch: lower the limit instead of building a real 200MB
    # bomb — the guard reads infolist file_size, which this exercises
    monkeypatch.setattr("shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 1024)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"0" * 4096)
    with pytest.raises(GuardRejection) as e:
        check_zip_bomb(buf.getvalue())
    assert e.value.status_code == 413


def test_normal_docx_shaped_zip_passes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", b"<w:document/>")
    check_zip_bomb(buf.getvalue())
    check_zip_bomb(b"%PDF-1.4 not a zip")  # non-zip passes through


def test_page_cap():
    check_page_count(5000)
    with pytest.raises(GuardRejection):
        check_page_count(5001)


# ── THE HIGH FIX: pixel budget ───────────────────────────────────────────────
def test_huge_mediabox_dos_fixture_rejected_before_render():
    """A 2000x2000pt page @ dpi 300 ≈ 69 MPix > the 50 MPix budget — the
    request dies in the guard, pypdfium2 never rasterizes it."""
    pdf = build_huge_mediabox_pdf()
    doc = pdfium.PdfDocument(pdf)
    try:
        page = doc[0]
        w, h = page.get_size()
    finally:
        doc.close()
    with pytest.raises(GuardRejection) as e:
        check_pixel_budget(w, h, 300.0)
    assert e.value.status_code == 413
    # the same page at a modest dpi is fine (2000pt @72dpi = 4 MPix)
    check_pixel_budget(w, h, 72.0)


def test_dpi_ceiling_and_floor():
    with pytest.raises(GuardRejection):
        check_pixel_budget(100, 100, MAX_DPI + 1)
    with pytest.raises(GuardRejection):
        check_pixel_budget(100, 100, 0)


def test_pil_global_ceiling_is_set():
    assert PIL.Image.MAX_IMAGE_PIXELS == PIXEL_BUDGET_PER_PAGE


# ── text hygiene ─────────────────────────────────────────────────────────────
def test_nul_scrub():
    assert scrub_nul("a\x00b\x00") == "ab"
    assert scrub_nul("清潔なテキスト") == "清潔なテキスト"
