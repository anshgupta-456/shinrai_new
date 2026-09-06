"""rescue_log — a rescue that gives up says which endpoint and which error.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Both failures this exists for happened on 2026-09-06 and both were one log line away from
obvious: a sidecar that accepted the connection and dropped it, and an OCR service that came
back from an outage on a different address. Each cost a debugging cycle.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rescue_log  # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    rescue_log.reset_rescue_failures()
    yield
    rescue_log.reset_rescue_failures()


def test_the_first_failure_names_the_endpoint_and_the_error(capsys):
    rescue_log.note_rescue_failure(
        "direct_ocr", "http://host.docker.internal:8829/ocr",
        ConnectionError("All connection attempts failed"),
    )
    out = capsys.readouterr().out
    assert "direct_ocr" in out
    assert "host.docker.internal:8829/ocr" in out, out
    assert "ConnectionError" in out, out
    assert "All connection attempts failed" in out, out


def test_a_page_of_failing_crops_costs_two_lines_not_forty(capsys):
    """The reason this is not just a print: `material_reread` can issue one call per
    region, and a dead endpoint would otherwise write a line for each."""
    for _ in range(40):
        rescue_log.note_rescue_failure("callout_reread", "http://x/ocr", TimeoutError("t"))
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert len(lines) == 2, lines          # the first, and the x10 report
    assert "x10" in lines[1], lines[1]


def test_distinct_failures_are_reported_separately(capsys):
    rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", TimeoutError("t"))
    rescue_log.note_rescue_failure("direct_ocr", "http://b/ocr", TimeoutError("t"))
    rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", ValueError("v"))
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert len(lines) == 3, lines


def test_the_record_is_available_to_a_caller_that_wants_it():
    rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", TimeoutError("t"))
    rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", TimeoutError("t"))
    rows = rescue_log.rescue_failures()
    assert rows == [{
        "lane": "direct_ocr", "endpoint": "http://a/ocr",
        "error": "TimeoutError", "count": 2,
    }], rows


def test_it_returns_a_note_the_caller_can_carry():
    note = rescue_log.note_rescue_failure("vertical_reread", "http://a/ocr", TimeoutError())
    assert note == "vertical_reread_unavailable:TimeoutError"


def test_a_missing_endpoint_is_said_rather_than_blank(capsys):
    rescue_log.note_rescue_failure("material_reread", "", ValueError("boom"))
    assert "(no endpoint)" in capsys.readouterr().out


def test_the_reporter_can_never_become_the_failure():
    """It runs inside an `except`. If it raised, a rescue would take the job down with
    it — which is the whole thing these catches exist to prevent."""

    class Hostile(Exception):
        def __str__(self):
            raise RuntimeError("even my message explodes")

    note = rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", Hostile())
    assert note.startswith("direct_ocr_unavailable")


def test_a_multiline_error_stays_on_one_line(capsys):
    rescue_log.note_rescue_failure("direct_ocr", "http://a/ocr", ValueError("a\nb\nc"))
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert len(lines) == 1, lines


def test_every_rescue_reader_reports_through_it():
    """The point of a shared reporter: none of them is allowed to stay silent."""
    import callout_reread
    from engineering_parser import material_reread, vertical_text
    import factory_ocr

    for mod in (factory_ocr, callout_reread, vertical_text, material_reread):
        assert hasattr(mod, "note_rescue_failure"), mod.__name__
