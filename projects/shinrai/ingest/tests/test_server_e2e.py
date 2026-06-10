"""Sidecar e2e gate (INGEST-PLAN step 8) — the in-process app via httpx ASGI:
real ingest on fixtures, ns-reject + smuggling at the HTTP edge, the additive
contract snapshot (Mutant F), tables joining chunks, and the health-wedge
test (C3: /health answers while a slow parse runs).
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from shinrai_ingest.server import build_app
from shinrai_ingest.types import ParsedDocument, StructuredTable, TextSegment
from tests.fixtures.build_fixtures import mock_odl_json, TABLE_PAGE_H
from shinrai_ingest.adapters.odl_tables import tables_from_odl_json

FIXTURES = Path(__file__).resolve().parent / "fixtures"
JA_PDF = FIXTURES / "ja_born_digital.pdf"
CONTRACT = json.loads((Path(__file__).resolve().parent / "contract_v1.json").read_text())


def _client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _run(coro):
    return asyncio.run(coro)


NS = {"tenant_id": "tenant-1", "product": "corporate"}


def _post_ingest(app, files=None, data=None):
    async def go():
        async with _client(app) as c:
            return await c.post("/ingest", files=files, data=data)

    return _run(go())


@pytest.fixture(scope="module")
def app():
    return build_app()  # real LiteParse lane, tables lane off (default)


def test_ingest_ja_pdf_end_to_end(app):
    r = _post_ingest(
        app,
        files={"file": ("ja.pdf", JA_PDF.read_bytes(), "application/pdf")},
        data=NS,
    )
    assert r.status_code == 200
    body = r.json()
    # frozen contract: superset-only
    for key in CONTRACT["frozen_top_level_keys"]:
        assert key in body, f"FROZEN key {key} missing (contract drift)"
    assert body["source_kind"] in CONTRACT["source_kinds"]
    assert body["chunks"]
    for ch in body["chunks"]:
        for key in CONTRACT["frozen_chunk_keys"]:
            assert key in ch
        assert ch["page_start"] == 1
    assert body["regions"]
    assert all(len(reg["bbox"]) == 4 for reg in body["regions"])


def test_ns_fail_closed_at_the_http_edge(app):
    pdf = JA_PDF.read_bytes()
    # missing tenant
    r = _post_ingest(app, files={"file": ("a.pdf", pdf)}, data={"product": "corporate"})
    assert r.status_code == 422
    assert r.json()["error"]["ja"]
    # bad product
    r = _post_ingest(app, files={"file": ("a.pdf", pdf)}, data={"tenant_id": "t", "product": "corp"})
    assert r.status_code == 422
    # duplicate-field smuggling: two products → list → 422
    r = _post_ingest(
        app,
        files={"file": ("a.pdf", pdf)},
        data={"tenant_id": "t", "product": ["corporate", "education"]},
    )
    assert r.status_code == 422
    # no file
    r = _post_ingest(app, data=NS)
    assert r.status_code == 422


def test_forbidden_format_and_oversize(app):
    r = _post_ingest(app, files={"file": ("vec.svg", b"<svg/>")}, data=NS)
    assert r.status_code == 415
    r = _post_ingest(app, files={"file": ("big.pdf", b"x" * (20 * 1024 * 1024 + 1))}, data=NS)
    assert r.status_code == 413


def test_office_and_image_formats_deferred_415(app):
    # AGPL decision: the LibreOffice/ImageMagick funnel pulls ghostscript, so
    # office/image ingest is deferred — clean 415, not a 500 from the funnel
    for name in ("report.docx", "sheet.xlsx", "scan.png", "photo.jpg"):
        r = _post_ingest(app, files={"file": (name, b"\x00\x01binary")}, data=NS)
        assert r.status_code == 415, f"{name} should be a deferred 415"


def test_plain_text_ingest(app):
    r = _post_ingest(
        app, files={"file": ("memo.md", "# 議事録\n\n決定事項です。".encode())}, data=NS
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source_kind"] == "text"
    assert body["chunks"][0]["content"].startswith("# 議事録")


def test_tables_lane_joins_chunks_when_injected():
    class FakeLayout:
        def extract_tables(self, pdf_bytes):
            return tables_from_odl_json(mock_odl_json(), {1: float(TABLE_PAGE_H)})

    app = build_app(layout_parser=FakeLayout())
    r = _post_ingest(
        app, files={"file": ("doc.pdf", JA_PDF.read_bytes())}, data=NS
    )
    assert r.status_code == 200
    body = r.json()
    assert len(body["tables"]) == 1
    assert body["tables"][0]["cells"] == [["項目", "金額"], ["売上高", "1,591,600"]]
    # table markdown is searchable via chunks
    assert any("売上高" in c["content"] for c in body["chunks"])


def test_huge_mediabox_rejected_on_live_ingest_path(app):
    """The HIGH pixel-budget fix is now WIRED into /ingest (was dead in
    screenshot_pages). A huge-MediaBox PDF dies 413 at the route, before
    LiteParse rasterizes it for OCR."""
    from tests.fixtures.build_fixtures import build_huge_mediabox_pdf

    r = _post_ingest(app, files={"file": ("huge.pdf", build_huge_mediabox_pdf())}, data=NS)
    assert r.status_code == 413


def test_scan_without_ocr_is_503(app, monkeypatch):
    monkeypatch.delenv("SHINRAI_OCR_URL", raising=False)
    from tests.fixtures.build_fixtures import build_rect_pdf

    r = _post_ingest(app, files={"file": ("scan.pdf", build_rect_pdf())}, data=NS)
    assert r.status_code == 503


def test_health_never_wedges_while_parsing():
    """C3: a slow (threadpooled) parse must not block /health."""

    class SlowParser:
        def parse(self, data, filename):
            time.sleep(1.5)
            return ParsedDocument(
                text="遅い文書です。",
                segments=[TextSegment(kind="text", index=0, char_start=0, char_end=7)],
                source_kind="text",
            )

    app = build_app(text_parser=SlowParser())

    async def go():
        async with _client(app) as c:
            slow = asyncio.create_task(
                c.post("/ingest", files={"file": ("s.pdf", b"%PDF-1.4")}, data=NS)
            )
            await asyncio.sleep(0.2)  # the slow parse is now in flight
            t0 = time.monotonic()
            health = await c.get("/health")
            dt = time.monotonic() - t0
            r = await slow
            return health, dt, r

    health, dt, slow_resp = _run(go())
    assert health.status_code == 200
    assert dt < 1.0, f"/health took {dt:.2f}s while a parse ran — the loop is wedged"
    assert slow_resp.status_code == 200
