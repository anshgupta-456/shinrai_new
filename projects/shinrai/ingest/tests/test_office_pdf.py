"""office_pdf contract — the guards that keep a converter from wedging ingest.

The engine itself (LibreOffice) is exercised on the H200; these pin the pure
decisions: what is convertible, what a missing/failed engine does, and that a
hostile filename cannot steer the output.
"""
from __future__ import annotations

import subprocess

import pytest

from shinrai_ingest.office_pdf import (
    CONVERTIBLE_EXTENSIONS,
    OfficeConvertError,
    convert_to_pdf,
    is_convertible,
    soffice_binary,
)


def test_office_formats_are_convertible():
    for name in ("deck.pptx", "report.docx", "sheet.xlsx", "data.csv", "old.ppt", "s.ods"):
        assert is_convertible(name), name


def test_already_renderable_formats_are_not_converted():
    # PDFs are already PDFs; images render natively — converting either is waste.
    for name in ("scan.pdf", "photo.jpg", "shot.png", "notes.md", "archive.zip"):
        assert not is_convertible(name)


def test_extension_match_is_case_insensitive():
    assert is_convertible("DECK.PPTX")


def test_empty_input_is_refused_before_spawning_anything():
    with pytest.raises(OfficeConvertError, match="empty input"):
        convert_to_pdf(b"", "deck.pptx")


def test_unsupported_extension_is_refused():
    with pytest.raises(OfficeConvertError, match="unsupported extension"):
        convert_to_pdf(b"data", "photo.png")


def test_missing_engine_degrades_honestly(monkeypatch):
    """No LibreOffice must raise, never hang or return a broken file."""
    monkeypatch.setattr("shinrai_ingest.office_pdf.soffice_binary", lambda: None)
    with pytest.raises(OfficeConvertError, match="no LibreOffice"):
        convert_to_pdf(b"data", "deck.pptx")


def test_a_wedged_engine_times_out_rather_than_hanging(monkeypatch):
    """THE hard-won rule: the engine is a direct child WITH a timeout."""
    monkeypatch.setattr("shinrai_ingest.office_pdf.soffice_binary", lambda: "/bin/true")

    def fake_run(*args, **kwargs):
        assert "timeout" in kwargs and kwargs["timeout"] > 0, "no timeout on the child"
        raise subprocess.TimeoutExpired(cmd="soffice", timeout=kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(OfficeConvertError, match="timed out"):
        convert_to_pdf(b"data", "deck.pptx")


def test_engine_producing_no_pdf_is_an_error(monkeypatch):
    monkeypatch.setattr("shinrai_ingest.office_pdf.soffice_binary", lambda: "/bin/true")

    class R:
        returncode = 1
        stdout = b""
        stderr = b"boom"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
    with pytest.raises(OfficeConvertError, match="no PDF produced"):
        convert_to_pdf(b"data", "deck.pptx")


def test_output_that_is_not_a_pdf_is_rejected(monkeypatch, tmp_path):
    """soffice can exit 0 having written a stub — the magic bytes decide."""
    monkeypatch.setattr("shinrai_ingest.office_pdf.soffice_binary", lambda: "/bin/true")

    class R:
        returncode = 0
        stdout = b""
        stderr = b""

    def fake_run(cmd, **kwargs):
        outdir = cmd[cmd.index("--outdir") + 1]
        (tmp_path / "x").write_text("")  # keep tmp_path used
        import pathlib

        pathlib.Path(outdir, "input.pdf").write_bytes(b"not a pdf at all")
        return R()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(OfficeConvertError, match="not a PDF"):
        convert_to_pdf(b"data", "deck.pptx")


def test_the_caller_filename_never_steers_the_output_path(monkeypatch):
    """A hostile name must not decide where bytes are written."""
    seen = {}

    monkeypatch.setattr("shinrai_ingest.office_pdf.soffice_binary", lambda: "/bin/true")

    class R:
        returncode = 0
        stdout = b""
        stderr = b""

    def fake_run(cmd, **kwargs):
        seen["src"] = cmd[-1]
        import pathlib

        outdir = cmd[cmd.index("--outdir") + 1]
        pathlib.Path(outdir, "input.pdf").write_bytes(b"%PDF-1.4 ok")
        return R()

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = convert_to_pdf(b"data", "../../etc/evil.pptx")
    assert out.startswith(b"%PDF-")
    assert seen["src"].endswith("input.pptx"), seen["src"]
    assert ".." not in seen["src"]


def test_binary_discovery_prefers_the_configured_path(monkeypatch, tmp_path):
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("SHINRAI_SOFFICE_BIN", str(fake))
    import importlib

    import shinrai_ingest.office_pdf as mod

    importlib.reload(mod)
    try:
        assert mod.soffice_binary() == str(fake)
    finally:
        monkeypatch.delenv("SHINRAI_SOFFICE_BIN", raising=False)
        importlib.reload(mod)


def test_the_convertible_set_excludes_pdf():
    assert ".pdf" not in CONVERTIBLE_EXTENSIONS


def test_soffice_binary_returns_none_or_a_real_path():
    b = soffice_binary()
    assert b is None or isinstance(b, str)
