"""A PDF that cannot be opened is the person's file to fix: a clear 4xx, never "internal ingest error".

Measured 2026-10-16: a corrupt PDF, a zero-byte PDF and a password-protected PDF all came back `500 internal ingest error`
(LiteParse says "invalid PDF format" / "password required"). Files then offered "Read again", which can never succeed.
"""
from __future__ import annotations

import pytest
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.guards import GuardRejection


class _Engine:
    def __init__(self, message: str) -> None:
        self._message = message

    def parse(self, _path):  # noqa: ANN001
        raise RuntimeError(self._message)


def _parse(monkeypatch, message: str):
    monkeypatch.setattr(LiteParseTextParser, "_engine", lambda self, dpi=None: _Engine(message))
    with pytest.raises(GuardRejection) as info:
        LiteParseTextParser().parse(b"%PDF-1.4 junk", "x.pdf")
    return info.value


def test_a_password_protected_pdf_says_so_and_how_to_fix_it(monkeypatch):
    err = _parse(monkeypatch, "PDF error: password required")
    assert err.status_code == 422
    assert "password" in err.detail_en.lower() and "パスワード" in err.detail_ja


@pytest.mark.parametrize("message", ["PDF error: invalid PDF format", "PDF error: unexpected end of file"])
def test_a_corrupt_pdf_is_a_422(monkeypatch, message):
    err = _parse(monkeypatch, message)
    assert err.status_code == 422
    assert "pdf" in err.detail_en.lower()
