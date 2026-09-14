"""A drawing with two parts on it has two parts whether or not it has two pages.

MEASURED 2026-09-14. The only `detect_parts_on_page` call in the product sits inside
`if page_count > 1`, so the splitter could never look at a ONE-PAGE drawing -- which is
the commonest shape a customer fax takes. A single sheet drawing two plates side by side
came back as one object, which is the "only 1 object comes" complaint in its last form.

Two separate questions were being answered by one flag:

  * do this DOCUMENT's pages describe different parts?  -- `pages_are_one_part`
  * does this PAGE draw several parts?                  -- `detect_parts_on_page`

The second is true or false independently of how many pages there are. Either one means
the document must be read part by part.

Scope kept deliberately narrow: the page-level split is consulted for a lone page, where
nothing else could ever have found it. A multi-page document already reaches the splitter
through the branch it always did.

The corpus says this is quiet: swept over eleven drawings and eighteen pages, exactly one
page splits and it is KS-452 page 1 (see `detect_parts_on_page`'s own tests), so no
single-page drawing in the corpus changes behaviour.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402


def test_a_lone_page_drawing_two_parts_is_read_part_by_part() -> None:
    """The fix: one page, two parts on it."""
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True) is True


def test_a_lone_page_drawing_one_part_is_one_part() -> None:
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=1, pages_one_part=True) is False
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=0, pages_one_part=True) is False


def test_pages_describing_different_parts_still_split() -> None:
    """The behaviour that already worked must keep working."""
    assert FP._document_has_several_parts(
        page_count=3, lone_page_parts=0, pages_one_part=False) is True


def test_pages_that_are_views_of_one_part_stay_one_job() -> None:
    """An orthographic set is one part however many pages it takes -- the whole reason
    `pages_are_one_part` exists."""
    assert FP._document_has_several_parts(
        page_count=3, lone_page_parts=0, pages_one_part=True) is False


def test_a_single_page_is_never_split_by_the_page_rule() -> None:
    """`pages_are_one_part` says nothing useful about a document with one page, so a
    lone page must not be split merely because that predicate came back false."""
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=1, pages_one_part=False) is False


def test_the_pipeline_asks_the_question() -> None:
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_document_has_several_parts(" in src, "the decision is not wired in"
    assert "if page_count > 1 and vision_images:" not in src, (
        "the page-count gate still hides the splitter from one-page drawings"
    )


def test_a_lone_page_is_actually_looked_at() -> None:
    """The predicate is only useful if something counts the parts on a single page."""
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_lone_page_parts" in src, "nothing ever counts the parts on a lone page"


def test_the_note_does_not_claim_pages_a_document_has_not_got() -> None:
    """A one-page sheet told the operator "this document's 1 pages describe different
    parts". It does not; the SHEET draws several."""
    note = FP._several_parts_note(page_count=1, part_count=2, modelled="p1, p1")
    assert "1 pages" not in note["message_en"], note["message_en"]
    assert "2" in note["message_en"], note["message_en"]


def test_the_multi_page_note_is_unchanged_in_substance() -> None:
    note = FP._several_parts_note(page_count=3, part_count=4, modelled="p1, p1, p2, p3")
    assert "3" in note["message_en"] and "pages" in note["message_en"], note
    assert note["code"] == "pages_modelled"


def test_a_numbered_sheet_keeps_its_own_part_names() -> None:
    """THE SHEET'S OWN NUMBERING OUTRANKS A GEOMETRIC GUESS.

    MEASURED 2026-09-14: the first cut of this change split every lone page by contour,
    including the ones that mark their parts (1) (2). Those are already catalogued by
    `extract_part_catalog`, which knows their labels and their order -- so the split
    replaced `part-01`/`part-02` with `page-01`/`page-01b` and threw the naming away.
    `test_part_crops.test_without_a_selection_the_largest_part_is_read_and_named`
    caught it.

    The contour split is for the sheet that numbers NOTHING, which is the case it was
    written for: KS-452 page 1 has no part numbers anywhere.
    """
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    head = src[:src.index("_lone_page_parts = len(")]
    assert "extract_part_catalog(ocr_text)" in head, (
        "a contour split must first ask whether the sheet already names its parts"
    )
