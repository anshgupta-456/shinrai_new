"""Reading the one note that states the material size, with the replies the VLM gave.

MEASURED 2026-09-10 against qwen35-9b-vision on the Phase-0 box. The two replies pinned
below are verbatim, and both are the sheet's own truth:

    3d_3_2  {"thickness_mm": 9, "span_a_mm": 100, "span_b_mm": 360}   sheet: 9t x 100 x 360
    3d_4_1  {"thickness_mm": 9, "span_a_mm": 70,  "span_b_mm": 150}   sheet: 70 x 150 x 9

Both are numbers the OCR lane cannot produce. On 3d_3_2 the note is not in the OCR at all
and the thickness the harvest finds is 6.0 out of the noise `ヨーł6`; on 3d_4_1 the table
row reads `７ｏＸＳｏゝiＳぇiぱ`, and a full-resolution crop still turns 150 into "1.5".

The tests that matter most here are the refusals. This lane can only ever ADD a reading,
so the way it does damage is by adding a wrong one.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_VISION = Path(__file__).resolve().parents[2] / "vision"
if str(_VISION) not in sys.path:
    sys.path.insert(0, str(_VISION))

from note_reread import (  # noqa: E402
    MAX_SPAN_MM,
    MAX_T_MM,
    PROMPT,
    parse_note_reply,
    read_size_note,
)

# --- the measured replies, verbatim ------------------------------------------------

REAL_3D_3_2 = '{"thickness_mm": 9, "span_a_mm": 100, "span_b_mm": 360}'
REAL_3D_4_1 = '{"thickness_mm": 9, "span_a_mm": 70, "span_b_mm": 150}'


def test_the_two_measured_replies_give_the_sheets_own_truth() -> None:
    a = parse_note_reply(REAL_3D_3_2)
    assert a == {"thickness_mm": 9.0, "span_a_mm": 360.0, "span_b_mm": 100.0}
    b = parse_note_reply(REAL_3D_4_1)
    assert b == {"thickness_mm": 9.0, "span_a_mm": 150.0, "span_b_mm": 70.0}


def test_spans_come_back_ordered_so_a_swap_is_not_a_difference() -> None:
    """The drawing does not settle which side is width; comparing them should not care."""
    one = parse_note_reply('{"thickness_mm": 9, "span_a_mm": 360, "span_b_mm": 100}')
    two = parse_note_reply('{"thickness_mm": 9, "span_a_mm": 100, "span_b_mm": 360}')
    assert one == two


@pytest.mark.parametrize("reply", [
    '```json\n{"thickness_mm": 9, "span_a_mm": 100, "span_b_mm": 360}\n```',
    'Here is what it says:\n{"thickness_mm": 9, "span_a_mm": 100, "span_b_mm": 360}\nHope that helps.',
])
def test_a_fenced_or_chatty_reply_is_still_read(reply: str) -> None:
    """A vision model wraps JSON in a fence about half the time.

    Refusing that would throw away a correct read for punctuation.
    """
    assert parse_note_reply(reply)["thickness_mm"] == 9.0


@pytest.mark.parametrize("written,want", [
    ('{"thickness_mm": "t9"}', 9.0),      # the form the table prints
    ('{"thickness_mm": "9t"}', 9.0),      # the form the handwritten note prints
    ('{"thickness_mm": "9 t"}', 9.0),
    ('{"thickness_mm": "3.2t"}', 3.2),
])
def test_the_thickness_forms_these_sheets_actually_use(written: str, want: float) -> None:
    assert parse_note_reply(written)["thickness_mm"] == want


# --- the refusals ------------------------------------------------------------------

@pytest.mark.parametrize("reply", [
    "{}",                       # the explicit "cannot read", which the prompt asks for
    "UNREADABLE",
    "",
    "I'm not able to see the note clearly.",
    "not json at all",
    "[1, 2, 3]",
])
def test_a_non_answer_is_a_non_answer(reply: str) -> None:
    assert parse_note_reply(reply) is None


@pytest.mark.parametrize("reply", [
    '{"thickness_mm": 0}',                      # nothing is 0 thick
    '{"thickness_mm": 340}',                    # the old hopper-cube number
    '{"thickness_mm": %s}' % (MAX_T_MM + 1),
    '{"thickness_mm": "abc"}',
])
def test_an_implausible_thickness_is_refused(reply: str) -> None:
    """A hallucination arrives looking like a number, so the range is the only guard."""
    assert parse_note_reply(reply) is None


def test_implausible_spans_are_dropped_without_losing_a_good_thickness() -> None:
    """Partial credit: a readable thickness survives spans that cannot be right."""
    out = parse_note_reply('{"thickness_mm": 9, "span_a_mm": %s, "span_b_mm": 1}'
                           % (MAX_SPAN_MM + 500))
    assert out == {"thickness_mm": 9.0}


def test_one_span_alone_is_not_an_outline() -> None:
    """Two sides or none — half an outline is not a reading of one."""
    out = parse_note_reply('{"thickness_mm": 9, "span_a_mm": 360, "span_b_mm": null}')
    assert out == {"thickness_mm": 9.0}


# --- the lane itself ---------------------------------------------------------------

def test_a_missing_file_is_silent(tmp_path: Path) -> None:
    assert read_size_note(tmp_path / "nope.png") is None


def test_a_raising_reader_never_takes_the_job_with_it(tmp_path: Path) -> None:
    """A rescue that can raise turns a degraded job into a failed one."""
    p = tmp_path / "page.png"
    p.write_bytes(b"not really a png")

    def boom(prompt: str, png: bytes) -> str:
        raise TimeoutError("vision timed out")

    assert read_size_note(p, ask=boom) is None


def test_the_reader_is_handed_the_prompt_and_the_bytes(tmp_path: Path) -> None:
    p = tmp_path / "page.png"
    p.write_bytes(b"PNGBYTES")
    seen: dict = {}

    def fake(prompt: str, png: bytes) -> str:
        seen["prompt"], seen["png"] = prompt, png
        return REAL_3D_3_2

    out = read_size_note(p, ask=fake)
    assert out["thickness_mm"] == 9.0
    assert seen["png"] == b"PNGBYTES"
    assert seen["prompt"] == PROMPT


def test_the_prompt_offers_a_way_to_say_no() -> None:
    """Without one, a model under pressure invents rather than declines."""
    assert "{}" in PROMPT
    assert "do not guess" in PROMPT.lower()


def test_the_switch_is_off_by_default() -> None:
    import os

    from note_reread import note_reread_enabled

    os.environ.pop("FACTORY_NOTE_REREAD", None)
    assert note_reread_enabled() is False


# --- the integration ---------------------------------------------------------------
# `factory_pipeline` needs numpy, which this venv has not got, so the wiring is pinned at
# the source. Registering a lane and being able to reach it are different things, and this
# branch has already shipped one operator that was registered and unreachable for a whole
# gate run.

def _pipeline_src() -> str:
    import io as _io

    return _io.open(
        Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py",
        encoding="utf-8",
    ).read()


def test_the_lane_is_actually_called() -> None:
    src = _pipeline_src()
    assert "def _apply_size_note(" in src
    assert "_apply_size_note(ir, ocr_text=ocr_text, image_path=image_path)" in src


def test_it_runs_before_the_gauge_snap() -> None:
    """Order matters: a note read is evidence, and snapping a proposal to stock first
    would hand the snapper a number the sheet never contained."""
    src = _pipeline_src()
    assert src.index("_apply_size_note(ir,") < src.index("_apply_stock_gauge(ir)")


def test_a_harvested_gauge_still_wins() -> None:
    """A number off the page outranks anything a model says, so the lane only fills a
    hole — it never competes with a read."""
    src = _pipeline_src()
    body = src[src.index("def _apply_size_note("):src.index("def _apply_stock_gauge(")]
    assert "harvest_sheet_thickness(ocr_text" in body      # it is consulted
    assert "harvested is not None" in body                  # and a hit ends the lane
    # the decline is spoken, not silent — a lane that cannot say it declined is how one
    # sits dead for a week
    assert "_skip(" in body


def test_every_call_site_hands_over_the_page() -> None:
    """Without the page the lane is a no-op, which is how a wired lane still does nothing."""
    src = _pipeline_src()
    assert src.count("image_path=image_path") >= 3
