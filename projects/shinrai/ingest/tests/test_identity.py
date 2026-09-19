"""Deterministic document identity card (Stage 4 / audit B2).

Extracted once from page 1 / the opening span. Feeds retrieval_text and the
grounding excerpt label. NEVER mutates chunk content (TRUST).
"""
from __future__ import annotations

from shinrai_ingest.identity import extract_identity
from shinrai_ingest.types import TextSegment


VANARSDEL = (
    "VanArsdel Ltd.\n"
    "Investor Relations Pack\n"
    "FY2023 Q2\n\n"
    "CASH FLOW STATEMENT\n\n"
    "Cash from operations 340.1\n"
)

KITAKAZE = (
    "株式会社北風\n"
    "2023年度 第2四半期報告書\n\n"
    "営業キャッシュ・フローは340.1百万ドルであった。\n"
)


def test_english_issuer_period_and_title():
    ident = extract_identity(VANARSDEL, "text_report_064.txt")
    assert ident["issuer"] == "VanArsdel Ltd."
    assert ident["title_text"] == "Investor Relations Pack"
    assert ident["period"]["fy"] == 2023
    assert ident["period"]["quarter"] == "Q2"
    assert ident["source"] == "deterministic"
    assert ident["lang"] == "en"
    assert ident["confidence"] >= 0.8


def test_japanese_kabushiki_and_nendo():
    ident = extract_identity(KITAKAZE, "scan.pdf")
    assert ident["issuer"] == "株式会社北風"
    assert ident["period"]["fy"] == 2023
    assert ident["period"]["quarter"] == "Q2"
    assert ident["doc_type"] == "report"
    assert ident["lang"] == "ja"
    assert ident["source"] == "deterministic"


def test_filename_fallback_when_body_has_no_identity():
    ident = extract_identity("just a paragraph of numbers 12 34 56.\n", "scan_0042.pdf")
    assert ident["source"] == "filename_fallback"
    assert ident["title_text"] == "scan_0042"
    assert "issuer" not in ident
    assert ident["confidence"] <= 0.4


def test_first_page_only_ignores_later_company_mentions():
    page0 = "Cover page with no names.\n"
    page1 = "Later: subsidiary VanArsdel Ltd. appears only here.\n"
    text = page0 + page1
    segs = [
        TextSegment(kind="page", index=0, char_start=0, char_end=len(page0)),
        TextSegment(kind="page", index=1, char_start=len(page0), char_end=len(text)),
    ]
    ident = extract_identity(text, "pack.pdf", page_segments=segs)
    assert ident.get("issuer") != "VanArsdel Ltd."
    assert ident["source"] == "filename_fallback"


def test_labeled_company_name():
    text = "会社名：北風工業\n請求書\n"
    ident = extract_identity(text, "inv.pdf")
    assert ident["issuer"] == "北風工業"
    assert ident["doc_type"] == "invoice"


def test_ingest_returns_identity_and_does_not_inject_it_into_content():
    import asyncio

    import httpx

    from shinrai_ingest.server import build_app

    async def go():
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/ingest",
                files={"file": ("pack.txt", VANARSDEL.encode("utf-8"))},
                data={"tenant_id": "tenant-1", "product": "corporate"},
            )

    body = asyncio.run(go()).json()
    ident = body["identity"]
    assert ident["issuer"] == "VanArsdel Ltd."
    assert ident["title_text"] == "Investor Relations Pack"
    assert all(not c["content"].startswith("VanArsdel Ltd. ▸") for c in body["chunks"])
    assert "source_kind" in body and "chunks" in body
