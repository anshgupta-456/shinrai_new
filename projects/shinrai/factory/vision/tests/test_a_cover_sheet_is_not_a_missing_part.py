"""A covering letter read as a page of its document is not a part the model is missing.

MEASURED 2026-09-24 on 570-260302-4566-YK (rk01): page 1 is the customer's email
(`kind: document`), page 2 draws a 38 x 80 plate. Both were read as children; page 1 gave
no body, and its hard `no_entities` plus "this is a business email cover sheet" were
copied into the joined document -- which stopped at `needs_clarify` -- while the join
recorded page 1 under `parts_without_body`, so `part_not_modelled` would have named the
letter as a part the model had lost.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
from factory_kernel.page_catalog import combine_page_irs  # noqa: E402


def _plate() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 38.0, "height": 80.0}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0}],
        "metadata": {},
    }


def _report(*kinds: str) -> dict:
    return {"pages": [{"page": n, "kind": k} for n, k in enumerate(kinds, start=1)]}


_LETTER = [(1, {"code": "no_entities", "message_en": "No geometry"}),
           (1, {"code": "complex_drawing", "message_en": "business email cover sheet"})]
_PLATE_NOTE = [(2, {"code": "hole_position", "message_en": "laid out"})]


def test_a_letter_that_gave_no_body_leaves_the_join() -> None:
    kept, clarify, dropped = FP._drop_pages_that_are_not_parts(
        [(1, {}), (2, _plate())], _LETTER + _PLATE_NOTE, _report("document", "drawing"))
    assert dropped == {1}
    assert [i for i, _ in kept] == [2]
    assert [c["code"] for c in clarify] == ["hole_position"]
    joined = combine_page_irs(kept)
    assert "parts_without_body" not in joined["metadata"]


def test_a_drawing_page_that_gave_no_body_is_still_a_missing_part() -> None:
    kept, clarify, dropped = FP._drop_pages_that_are_not_parts(
        [(1, {}), (2, _plate())], _LETTER + _PLATE_NOTE, _report("drawing", "drawing"))
    assert dropped == set() and len(kept) == 2
    assert combine_page_irs(kept)["metadata"]["parts_without_body"][0]["page"] == 1


def test_a_form_that_gave_a_body_stays() -> None:
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        [(1, _plate()), (2, _plate())], [], _report("form", "drawing"))
    assert dropped == set() and len(kept) == 2


def test_a_document_where_nothing_was_modelled_keeps_every_account() -> None:
    kept, clarify, dropped = FP._drop_pages_that_are_not_parts(
        [(1, {}), (2, {})], _LETTER, _report("document", "drawing"))
    assert dropped == set() and len(kept) == 2 and len(clarify) == 2


def test_the_join_asks_before_it_combines() -> None:
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    ask = src.index("_drop_pages_that_are_not_parts(")
    assert ask < src.index("combine_page_irs(child_irs)")
    assert ask < src.index("_place_described_holes(")


# MEASURED 2026-09-25 on 074-260702-7131-NAM: page 1 draws the plate, pages 2-4 are the CAD
# program's pattern dialog -- and page 4's text shows no button, only the same heading.
_PAGE_TEXTS = [
    "# 1. Title Block & General Info\n**Total Length:** 306\n**Total Width:** 50\n",
    "# パターン作図 (Pattern Drawing)\n## UI Configuration\n**Window Title:** パターン作図\n"
    "| XL | 306 |\n| YL | 50 |\n| OKボタン | キャンセル |\n",
    "# パターン作図 (Pattern Drawing)\n| 直径 | 10.3 |\n| ピッチ | 143 |\n"
    "- [ ] **OKボタンクリックで原点を基準に配置を行う (O)**\n",
    "# パターン作図 (Pattern Drawing)\n| XL (Length) | 17 |\n| YL (Width) | 12 |\n",
]


def test_dialog_screenshots_are_found_by_their_window_and_their_heading() -> None:
    assert FP.software_screen_pages(_PAGE_TEXTS) == {2, 3, 4}
    assert FP.software_screen_pages(_PAGE_TEXTS[:1]) == set()


def test_a_dialog_screenshot_with_a_body_still_leaves_the_join() -> None:
    pages = [(1, _plate()), (2, _plate()), (3, _plate()), (4, _plate())]
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        pages, [], _report("drawing", "drawing", "drawing", "drawing"), _PAGE_TEXTS)
    assert dropped == {2, 3, 4} and [i for i, _ in kept] == [1]


def test_screens_alone_are_not_dropped_to_nothing() -> None:
    pages = [(2, _plate()), (3, _plate())]
    kept, _, dropped = FP._drop_pages_that_are_not_parts(
        pages, [], _report("drawing", "drawing", "drawing"), ["", *_PAGE_TEXTS[1:3]])
    assert dropped == set() and len(kept) == 2


def test_the_operator_is_told_which_pages_were_screens() -> None:
    from factory_kernel.standing_notes import standing_notes

    joined = combine_page_irs([(1, _plate())])
    joined["metadata"]["pages_software_screens"] = [2, 3, 4]
    note = next(n for n in standing_notes(joined) if n["code"] == "software_screen_pages")
    assert "2, 3, 4" in note["message_en"]


def test_the_join_passes_the_page_texts() -> None:
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_texts = _page_texts_for(child_irs, _all_page_texts)" in src
    assert "parent_report, _texts" in src
    assert 'meta["pages_software_screens"]' in src


def test_the_screen_test_reads_each_childs_own_text() -> None:
    """074-260702-7131-NAM (pass 2): the markers were only in the children's doc-lane
    markdown; the parent's PaddleOCR slice of those pages had none of them."""
    children = [(n, {**_plate(), "metadata": {"ocr_text_full": t}})
                for n, t in enumerate(_PAGE_TEXTS, start=1)]
    paddle = ["306 50", "306 50 0", "10.3 3 143", "17 12 90"]
    assert FP.software_screen_pages(paddle) == set()
    assert FP.software_screen_pages(FP._page_texts_for(children, paddle)) == {2, 3, 4}
