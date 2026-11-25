"""A page that is a program's window is set aside because the model SAW it, not because the
document-lane text happened to contain the words of a dialog.

MEASURED 2026-10-21 on a customer sheet: page 1 draws a a plate, pages 2-4 are the
CAD program's `パターン作図` dialog. The text test (`software_screen_pages`) reads per-page
document-lane markdown, which varies run to run. One run set the three pages aside; the next
modelled them as three extra bodies (a second 306 x 50, a 10 x 10 block, an obround and a
"hole array" with an arc that cannot span its chord) and the job was `draft`, score 0.0.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
import page_triage as PT  # noqa: E402


def _plate() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 306.0, "height": 50.0}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0}],
        "metadata": {},
    }


def _report(*kinds: str) -> dict:
    return {"pages": [{"page": n, "kind": k} for n, k in enumerate(kinds, start=1)]}


# The text of pages 2-4 as PaddleOCR reads them: garbled, none of the words a dialog has.
_PADDLE_TEXT = ["306 50 143 10", "中一プ作囲 角度 計定日", "半径 直径 ピッチ", "Ｌ17 Ｌ12 角度"]


def test_the_triage_vocabulary_has_a_word_for_a_program_window() -> None:
    assert "software_screen" in PT._SCHEMA["properties"]["kind"]["enum"]
    assert "software_screen" in PT._PROMPT


def test_a_screenshot_is_not_a_drawing() -> None:
    assert PT.is_a_drawing({"kind": "software_screen", "parts_drawn": 1, "has_dimensions": True}) is False


def test_a_drawing_that_is_not_a_screenshot_is_unchanged() -> None:
    assert PT.is_a_drawing({"kind": "drawing", "parts_drawn": 1, "has_dimensions": True}) is True
    assert PT.is_a_drawing({"kind": "form", "parts_drawn": 1, "has_dimensions": True}) is True


def test_screen_pages_names_exactly_the_pages_the_model_called_screens() -> None:
    verdicts = {
        1: {"kind": "drawing", "parts_drawn": 1, "has_dimensions": True},
        2: {"kind": "software_screen", "parts_drawn": 1, "has_dimensions": True},
        3: {"kind": "software_screen", "parts_drawn": 0, "has_dimensions": False},
        4: None,                                   # nobody looked: no opinion, not a screen
    }
    assert PT.screen_pages(verdicts) == {2, 3}
    assert PT.screen_pages({}) == set() and PT.screen_pages(None) == set()


def test_looked_screens_leave_the_join_even_when_the_text_has_no_dialog_words() -> None:
    children = [(1, _plate()), (2, _plate()), (3, _plate()), (4, _plate())]
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        children, [], _report("drawing", "drawing", "drawing", "drawing"),
        _PADDLE_TEXT, {2, 3, 4},
    )
    assert dropped == {2, 3, 4}
    assert [i for i, _ in kept] == [1]


def test_without_the_look_the_same_pages_are_modelled_as_bodies() -> None:
    # The failure this closes: the text carries no dialog words, nothing else says "screen".
    children = [(1, _plate()), (2, _plate()), (3, _plate()), (4, _plate())]
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        children, [], _report("drawing", "drawing", "drawing", "drawing"), _PADDLE_TEXT,
    )
    assert dropped == set() and len(kept) == 4


def test_a_document_that_is_only_screens_keeps_every_page() -> None:
    # Dropping every page would leave nothing to model and no account of why.
    children = [(1, _plate()), (2, _plate())]
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        children, [], _report("drawing", "drawing"), ["", ""], {1, 2},
    )
    assert dropped == set() and len(kept) == 2
