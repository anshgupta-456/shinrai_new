"""A crop of one part has none of its sheet's standing notes, and needs them.

MEASURED 2026-09-14 on 452-260702-100-KS-452 page 1. The page draws two plates and
writes `穴は13φ` ONCE, above both of them -- the hole size for every part on the sheet,
in the white that belongs to neither. Splitting the page into one crop per plate got the
dimensions right (the right-hand plate came back exactly 308 x 308) and took the hole
size away from both: the document went from six holes to none.

That is what a standing note IS: the material, the gauge, the quantity and the hole size
are written once for the sheet, and a part's own crop is the one place they are not.

Given to a CROP only. A whole page already carries its own notes, so `sheet_text` is
empty for everything that is not a split, and an unsplit document reads exactly as
before -- which is what keeps this off the ten single-page drawings in the corpus.
"""
from __future__ import annotations

import ast
import inspect
import pathlib

import factory_pipeline as FP

SRC = pathlib.Path(inspect.getfile(FP))


def test_the_child_pipeline_accepts_its_sheet_s_notes() -> None:
    sig = inspect.signature(FP._run_factory_fugu_pipeline)
    assert "sheet_text" in sig.parameters, list(sig.parameters)
    assert sig.parameters["sheet_text"].default == "", "a page must default to its own"


def test_every_read_of_the_page_goes_through_it() -> None:
    """Four branches set the text, and a note reaching only one of them is a note the
    other three lose."""
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "ocr_text = ocr_text_from_ingest(payload)" not in src, (
        "a read that bypasses _read_ocr cannot see the sheet's notes"
    )
    assert src.count("ocr_text = _read_ocr(payload)") >= 4, src.count(
        "ocr_text = _read_ocr(payload)")


def test_a_page_that_was_not_split_reads_exactly_as_before() -> None:
    """The whole safety argument: `sheet_text` is empty unless this is a crop."""
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "if not sheet_text.strip():\n            return own" in src, src[:2000]


def test_only_a_split_page_is_given_them() -> None:
    """A page read whole already has its notes; handing them to it again would double
    every number on it."""
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "index in _split_pages" in src, "the notes must be scoped to split pages"


def test_the_sheet_s_words_are_marked_as_the_sheet_s() -> None:
    """A reader has to be able to tell the part's own chains from the page's notes."""
    assert FP.SHEET_NOTE_MARK.strip(), FP.SHEET_NOTE_MARK
    call = next(
        n for n in ast.walk(ast.parse(SRC.read_text(encoding="utf-8")))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id == "_run_factory_fugu_pipeline"
        and any(k.arg == "sheet_text" for k in n.keywords)
    )
    assert call is not None
