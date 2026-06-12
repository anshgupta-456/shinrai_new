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
    # PDF + text (TRUST spine) + the office/image funnel (LibreOffice/IM,
    # AGPL-clean — ghostscript is a Recommends excluded by --no-install-recommends)
    for name in ("a.pdf", "b.docx", "c.xlsx", "d.txt", "e.md", "f.png", "noext"):
        check_forbidden_extension(name)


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


# ── wrapped-image native-dpi lane (the NDL-eval 413 finding, 2026-06-12) ────
def test_wrapped_image_parses_at_native_dpi_not_oversampled():
    """A 1pt=1px wrapped image must be rasterized at native resolution: a
    normal 12 MPix photo passes the budget at 72 dpi but would explode to
    ~208 MPix re-rendered at 300 dpi (the old path 413'd every image > ~2.9MPix)."""
    from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

    check_pixel_budget(3000, 4000, 72.0)  # native: 12 MPix — allowed
    with pytest.raises(GuardRejection):   # the old path's effective check
        check_pixel_budget(3000, 4000, 300.0)

    p = LiteParseTextParser("http://ocr.invalid", dpi=300.0)
    native = p._native_image_parser()
    assert native.dpi == 72.0
    assert native.ocr_server_url == p.ocr_server_url
    assert native.max_pages == p.max_pages
    # identity at 72 — no extra instance churn
    p72 = LiteParseTextParser("http://ocr.invalid", dpi=72.0)
    assert p72._native_image_parser() is p72
