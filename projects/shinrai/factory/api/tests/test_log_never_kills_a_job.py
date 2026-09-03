"""A log line must never be able to kill the job it is describing.

Found live, 2026-09-03. A real customer drawing —
``272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf`` — failed the entire
pipeline with::

    pipeline_failed: 'charmap' codec can't encode characters in position 95-105

Nothing was wrong with the drawing, the OCR or the extraction. The job died at the line that
ANNOUNCED it, because the process stdout was a Windows cp1252 console and a Japanese
filename is not representable there.

That is the worst shape a bug can take: the observability destroyed the work it existed to
observe, and it did so for precisely the documents this product is FOR. A JA-first pipeline
whose inputs are Japanese filenames and Japanese title blocks cannot have a logger that
refuses Japanese.

Running the process under UTF-8 is the other half of the fix, but it is a deployment
property and therefore not guaranteed at the call site — which is why these tests assert the
behaviour under a console that CANNOT encode, rather than asserting that the console is
always right.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
FACTORY = API.parent
for _p in (FACTORY / "kernel", FACTORY / "vision", API):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import main  # noqa: E402

#: The exact filename that took the pipeline down.
JA_FILENAME = "272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf"


class _StrictConsole(io.TextIOWrapper):
    """A stdout that behaves like a Windows cp1252 console: it raises on non-Latin-1."""

    def __init__(self) -> None:
        super().__init__(io.BytesIO(), encoding="cp1252", errors="strict")


def _capture(monkeypatch, message: str) -> str:
    console = _StrictConsole()
    monkeypatch.setattr(sys, "stdout", console)
    main.log(message)
    console.flush()
    return console.buffer.getvalue().decode("cp1252", "replace")


def test_a_japanese_filename_does_not_raise_on_a_cp1252_console(monkeypatch) -> None:
    """The regression itself. Before the fix this raised UnicodeEncodeError and the
    surrounding `except` turned it into `pipeline_failed`."""
    out = _capture(monkeypatch, f"[factory] job=abc extract start source={JA_FILENAME}")
    assert "extract start" in out
    assert "272-260701-4201-HX-CAD-272" in out, "the ASCII part must survive intact"


def test_the_unencodable_characters_degrade_rather_than_vanish(monkeypatch) -> None:
    """A '?' in a console line costs nothing; losing the job costs the customer."""
    out = _capture(monkeypatch, f"source={JA_FILENAME}")
    assert "?" in out
    assert "坪井電機工業" not in out, "cp1252 cannot carry it — that is the premise"


def test_an_ascii_line_is_unchanged(monkeypatch) -> None:
    """The fallback must not disturb the ordinary case."""
    out = _capture(monkeypatch, "[factory] job=abc extract done ok=True")
    assert out.strip() == "[factory] job=abc extract done ok=True"


def test_japanese_survives_intact_on_a_utf8_console(monkeypatch) -> None:
    """The fix is a fallback, not a downgrade — a correct console still logs correctly."""
    console = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdout", console)
    main.log(f"source={JA_FILENAME}")
    console.flush()
    assert "坪井電機工業" in console.buffer.getvalue().decode("utf-8")


def test_logging_never_raises_whatever_the_stream_does(monkeypatch) -> None:
    """There is no failure of printing worth more than the pipeline run."""

    class _Hostile:
        encoding = "cp1252"

        def write(self, *_a, **_kw):
            raise OSError("the console went away")

        def flush(self):
            raise OSError("the console went away")

    monkeypatch.setattr(sys, "stdout", _Hostile())
    main.log(f"source={JA_FILENAME}")  # must simply return


def test_every_log_site_in_the_api_goes_through_the_safe_helper() -> None:
    """A single stray `print()` reintroduces the whole bug, silently, on the next JA file."""
    source = (API / "main.py").read_text(encoding="utf-8")
    body = source.split("def log(message: str) -> None:", 1)[1]
    _helper, rest = body.split("\n\n\n", 1)
    stray = [
        line.strip()
        for line in rest.splitlines()
        if line.lstrip().startswith("print(")
    ]
    assert stray == [], f"these bypass log() and can kill a job: {stray}"
