"""Hostile mail attachments (2026-11-03 audit): attachments are read automatically, so a file an outsider sends must not be able to
exhaust memory, make LibreOffice fetch URLs, or expand XML entities.

Pinned here:
- a multi-frame TIFF is refused once its frames TOGETHER pass the total pixel budget (each frame alone was the only check);
- every LibreOffice run starts from a profile that never updates links, never recalculates on load and runs no macros;
- the DOCX footnote/endnote reader does not expand XML entities, whatever the libxml2 default is;
- /convert-pdf and /preview apply the same zip-bomb guard as /ingest.
"""
from __future__ import annotations

import io
import subprocess
from pathlib import Path
from types import SimpleNamespace

import PIL.Image
import pytest

from shinrai_ingest.guards import GuardRejection


def _tiff(frames: int, size: tuple[int, int]) -> bytes:
    imgs = [PIL.Image.new("RGB", size, (255, 255, 255)) for _ in range(frames)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="TIFF", save_all=True, append_images=imgs[1:], compression="tiff_deflate")
    return buf.getvalue()


def test_tiff_frames_together_are_bounded(monkeypatch):
    from shinrai_ingest.adapters import liteparse_text
    from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

    # 4 frames of 40x40 = 6,400 px against a 5,000 px total: each frame passes, the file does not.
    monkeypatch.setattr(liteparse_text, "MAX_IMAGE_TOTAL_PIXELS", 5_000)
    parser = LiteParseTextParser(ocr_server_url="http://ocr.invalid:9/ocr")
    with pytest.raises(GuardRejection) as err:
        parser._parse_image_via_ocr(_tiff(4, (40, 40)))
    assert err.value.status_code == 413


def test_soffice_runs_from_a_profile_that_fetches_nothing(monkeypatch):
    from shinrai_ingest import office_pdf

    seen: dict[str, str] = {}

    def fake_run(cmd, **_kw):
        profile_arg = next(a for a in cmd if a.startswith("-env:UserInstallation=file://"))
        profile = Path(profile_arg.removeprefix("-env:UserInstallation=file://"))
        seen["xcu"] = (profile / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        (outdir / "input.pdf").write_bytes(b"%PDF-1.7 stub")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(office_pdf, "soffice_binary", lambda: "/bin/true")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert office_pdf.convert_to_pdf(b"PK\x03\x04 not really", "sheet.xlsx").startswith(b"%PDF-")
    xcu = seen["xcu"]
    assert '<prop oor:name="UpdateDocMode" oor:op="fuse"><value>0</value>' in xcu
    assert '<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value>' in xcu
    assert '<prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>1</value>' in xcu


def test_docx_notes_do_not_expand_entities():
    from shinrai_ingest.parsers.docx import _note_lines

    xml = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE w:footnotes [<!ENTITY leak "EXPANDED-ENTITY">]>'
        b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:footnote w:id="1"><w:p><w:r><w:t>note &leak; end</w:t></w:r></w:p></w:footnote>'
        b"</w:footnotes>"
    )
    part = SimpleNamespace(partname="/word/footnotes.xml", blob=xml)
    doc = SimpleNamespace(part=SimpleNamespace(package=SimpleNamespace(iter_parts=lambda: [part])))
    lines = _note_lines(doc, "/word/footnotes.xml", "w:footnote")
    assert not any("EXPANDED-ENTITY" in line for line in lines), lines


@pytest.mark.parametrize("route", ["/convert-pdf", "/preview"])
def test_office_routes_apply_the_zip_bomb_guard(route, monkeypatch):
    from fastapi.testclient import TestClient

    from shinrai_ingest import server

    called: list[bytes] = []

    def refuse(data: bytes) -> None:
        called.append(data)
        raise GuardRejection(413, "zip bomb", "zip bomb")

    monkeypatch.setattr(server, "check_zip_bomb", refuse)
    client = TestClient(server.build_app())
    r = client.post(route, files={"file": ("deck.pptx", b"PK\x03\x04payload", "application/octet-stream")})
    assert called, f"{route} never ran the zip-bomb guard"
    assert r.status_code == 413
