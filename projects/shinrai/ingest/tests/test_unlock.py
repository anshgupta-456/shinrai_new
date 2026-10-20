"""Password-protected PDFs: read with the owner's password (unlock.py + POST /ingest `password`).

Fixtures are the 1 KB `sideways_page.pdf` encrypted three ways (RC4-128, AES-128, AES-256), password ABCDE1234F — the kinds of
lock bank, depository and tax statements use. The text on the page: "Quarterly review: order PO-2026-4471, total $1,275,000.00".
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pypdfium2 as pdfium
import pytest

from shinrai_ingest.server import build_app
from shinrai_ingest.unlock import WrongPassword, is_locked, unlock_pdf

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLAIN = (FIXTURES / "sideways_page.pdf").read_bytes()
LOCKED = {name: (FIXTURES / f"locked_{name}.pdf").read_bytes() for name in ("rc4", "aes128", "aes256")}
PASSWORD = "ABCDE1234F"
NS = {"tenant_id": "tenant-1", "product": "corporate"}


def _text(data: bytes) -> str:
    pdf = pdfium.PdfDocument(data)
    try:
        return "".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    finally:
        pdf.close()


@pytest.mark.parametrize("kind", ["rc4", "aes128", "aes256"])
def test_a_locked_pdf_is_recognised_and_unlocked_with_the_right_password(kind):
    assert is_locked(LOCKED[kind])
    out = unlock_pdf(LOCKED[kind], PASSWORD)
    assert not is_locked(out)
    assert b"/Encrypt" not in out
    assert _text(out) == _text(PLAIN)
    assert "PO-2026-4471" in _text(out)


@pytest.mark.parametrize("kind", ["rc4", "aes128", "aes256"])
def test_a_wrong_password_is_refused_and_never_echoed(kind):
    with pytest.raises(WrongPassword) as exc:
        unlock_pdf(LOCKED[kind], "not-the-password")
    assert "not-the-password" not in str(exc.value)
    with pytest.raises(WrongPassword):
        unlock_pdf(LOCKED[kind], "")


def test_the_owner_password_is_not_needed_and_the_user_password_is_enough():
    # opening with the USER password is what a statement holder has; the OWNER password is the issuer's
    assert "PO-2026-4471" in _text(unlock_pdf(LOCKED["aes256"], PASSWORD))


def test_a_file_that_is_not_locked_is_returned_unchanged_and_the_password_ignored():
    assert not is_locked(PLAIN)
    assert unlock_pdf(PLAIN, "whatever") == PLAIN


def test_damaged_input_is_not_called_locked():
    assert is_locked(b"%PDF-1.4 not really a pdf") is False


# ── the HTTP edge: POST /unlock ─────────────────────────────────────────────────────────────────────────────────────

def _post(app, name, data_bytes, extra=None):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await c.post("/unlock", files={"file": (name, data_bytes, "application/pdf")}, data={**NS, **(extra or {})})
    return asyncio.run(go())


@pytest.fixture(scope="module")
def app():
    return build_app()


def test_unlock_returns_an_unlocked_copy_the_normal_reader_can_open(app):
    r = _post(app, "statement.pdf", LOCKED["aes256"], {"password": PASSWORD})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-was-locked"] == "1"
    assert r.headers["cache-control"] == "no-store"
    assert not is_locked(r.content)
    assert "PO-2026-4471" in _text(r.content)
    assert PASSWORD.encode() not in r.content and PASSWORD not in r.headers.get("x-was-locked", "")


def test_the_unlocked_copy_ingests_like_any_pdf(app):
    unlocked = _post(app, "statement.pdf", LOCKED["rc4"], {"password": PASSWORD}).content

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await c.post("/ingest", files={"file": ("statement.pdf", unlocked, "application/pdf")}, data=NS)

    r = asyncio.run(go())
    assert r.status_code == 200, r.text
    assert any("PO-2026-4471" in c["content"] for c in r.json()["chunks"])


def test_a_wrong_password_is_a_clear_422_that_names_no_password(app):
    r = _post(app, "statement.pdf", LOCKED["aes256"], {"password": "nope-nope"})
    assert r.status_code == 422
    assert "incorrect" in r.json()["error"]["en"]
    assert "nope-nope" not in r.text


def test_a_pdf_that_is_not_locked_comes_back_unchanged(app):
    r = _post(app, "plain.pdf", PLAIN, {"password": "anything"})
    assert r.status_code == 200
    assert r.headers["x-was-locked"] == "0"
    assert r.content == PLAIN


def test_missing_password_other_formats_and_smuggling_are_refused(app):
    assert _post(app, "s.pdf", LOCKED["aes256"]).status_code == 422
    assert _post(app, "s.pdf", LOCKED["aes256"], {"password": ""}).status_code == 422
    assert _post(app, "notes.docx", b"PK", {"password": PASSWORD}).status_code == 422

    async def twice():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await c.post("/unlock", files={"file": ("s.pdf", LOCKED["aes256"], "application/pdf")}, data={**NS, "password": [PASSWORD, "other"]})
    assert asyncio.run(twice()).status_code == 422
    bad_ns = asyncio.run(_ns_missing(app))
    assert bad_ns == 422


async def _ns_missing(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/unlock", files={"file": ("s.pdf", LOCKED["aes256"], "application/pdf")}, data={"password": PASSWORD})
        return r.status_code


def test_the_password_never_reaches_the_logs(app, caplog):
    with caplog.at_level("DEBUG"):
        _post(app, "statement.pdf", LOCKED["aes256"], {"password": PASSWORD})
        _post(app, "statement.pdf", LOCKED["aes256"], {"password": "wrong-secret-xyz"})
    assert PASSWORD not in caplog.text
    assert "wrong-secret-xyz" not in caplog.text
