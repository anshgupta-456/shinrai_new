"""A file type the server has no converter for is a clear 415, not an opaque 500 "internal ingest error".

Measured 2026-10-15 on the Windows laptop plane (no LibreOffice, no ImageMagick): .doc/.ppt/.xls/.rtf/.odt all came back
`500 internal ingest error`. The Files view then said only "Could not be read" and offered "Read again", which can never
succeed — nothing about the document is wrong, the host lacks the converter. LiteParse reports it as
"conversion error: LibreOffice is not installed"; that is an answer about the SERVER, so it is told to the person with the
way out (save as .docx/.pptx/.xlsx), in both languages.
"""
from __future__ import annotations

import pytest
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.guards import GuardRejection

LIBREOFFICE_MSG = (
    "conversion error: LibreOffice is not installed. Please install LibreOffice to convert office documents. "
    "On macOS: brew install --cask libreoffice, On Ubuntu: apt-get install libreoffice, On Windows: choco install libreoffice-fresh"
)
IMAGEMAGICK_MSG = (
    "conversion error: ImageMagick is not installed. Please install ImageMagick to convert images. "
    "On macOS: brew install imagemagick, On Ubuntu: apt-get install imagemagick, On Windows: choco install imagemagick.app"
)


class _Engine:
    def __init__(self, message: str) -> None:
        self._message = message

    def parse(self, _path):  # noqa: ANN001
        raise RuntimeError(self._message)


def _parser_whose_engine_says(monkeypatch, message: str) -> LiteParseTextParser:
    p = LiteParseTextParser()
    monkeypatch.setattr(LiteParseTextParser, "_engine", lambda self, dpi=None: _Engine(message))
    return p


@pytest.mark.parametrize("name", ["contract.doc", "deck.ppt", "prices.xls", "memo.rtf", "notes.odt"])
def test_a_missing_libreoffice_is_a_415_that_says_what_to_do(monkeypatch, name):
    p = _parser_whose_engine_says(monkeypatch, LIBREOFFICE_MSG)
    with pytest.raises(GuardRejection) as e:
        p.parse(b"\xd0\xcf\x11\xe0 legacy office stub", name)
    assert e.value.status_code == 415
    en, ja = e.value.detail_en, e.value.detail_ja
    assert "LibreOffice" in en and "not installed" in en
    assert ".docx" in en and ".pptx" in en and ".xlsx" in en, "the way out is named"
    assert "LibreOffice" in ja and ".docx" in ja, "and told in Japanese too"
    assert name.rsplit(".", 1)[1] in en, "the extension that cannot be read is named"


def test_a_missing_imagemagick_is_also_a_415_naming_the_tool(monkeypatch):
    p = _parser_whose_engine_says(monkeypatch, IMAGEMAGICK_MSG)
    with pytest.raises(GuardRejection) as e:
        p.parse(b"stub", "scan.heic")
    assert e.value.status_code == 415
    assert "ImageMagick" in e.value.detail_en and "not installed" in e.value.detail_en


def test_other_parser_errors_are_not_relabelled(monkeypatch):
    """Only a missing converter is a 415. A real failure must still surface as itself (the server's 500 handler)."""
    p = _parser_whose_engine_says(monkeypatch, "conversion error: the file is truncated")
    with pytest.raises(RuntimeError):
        p.parse(b"stub", "broken.doc")


def test_the_message_does_not_pass_off_a_fault_in_the_file_as_a_server_gap(monkeypatch):
    """"is not installed" text elsewhere in an error must not be mistaken: it has to name one of the two converters."""
    p = _parser_whose_engine_says(monkeypatch, "conversion error: font Arial is not installed")
    with pytest.raises(RuntimeError):
        p.parse(b"stub", "weird.doc")
