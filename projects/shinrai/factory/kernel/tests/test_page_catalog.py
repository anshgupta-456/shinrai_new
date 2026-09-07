"""A page of a fax is a part, unless the pages agree they are views of one.

MEASURED 2026-09-07 through the product API on whole PDFs. `easy_drawing_1` is sheets 1/6
and 6/6 of a six-part quotation — an 80 x 80 flange and a 72 x 54 flange. Fed both pages
the job came back `holes_off_plate` with a fragmented solid at 51.7 % dimensional error;
fed either page alone, each reads exactly right. `normaldrawing_2` is five parts over two
pages and its gauge came back 2.0 where the pages state t1.6 and t3.2.

Per page the corpus scored 6 of 7 at 0.00 % on the envelope; through the API on whole
documents, 2 of 5. The difference was entirely that the extractor got every page at once.
"""
from __future__ import annotations

from factory_kernel.page_catalog import (
    build_page_catalog,
    choose_page,
    extents_agree,
    pages_are_one_part,
)

#: easy_drawing_1's two sheets, as their OCR reads.
FLANGE_80 = "部品見積依頼書 1/6 25A 特殊フランジ板 SUS304 No1 t8 80 62 60.1 40 P.C.D85 φ12"
FLANGE_72 = "部品見積依頼書 6/6 25A 特殊フランジ板 SUS304 No1 t8 72 62 54 40 5 7 φ30 4-φ5.5"
#: The same part drawn twice — a plan and a section.
PLAN = "図番 A-1 尺度 1:2 部品名称 ベース 1150 550 475 100 t3.2"
SECTION = "図番 A-1 尺度 1:2 部品名称 ベース 1150 550 215 t3.2"


def test_pages_stating_different_overalls_are_different_parts() -> None:
    cat = build_page_catalog([FLANGE_80, FLANGE_72])
    assert not pages_are_one_part(cat)
    # 85 and not 80 on the first page: its P.C.D 85 bolt circle is larger than its 80 mm
    # plate. This module asks "what size does this page state", not "which number is the
    # outline" — telling a pitch circle from an outline is `dimension_binding`'s job, and
    # the split decision does not need it.
    assert [e.overalls[0] for e in cat] == [85.0, 72.0]


def test_the_material_grade_is_not_a_dimension() -> None:
    """Both of easy_drawing_1's sheets say `SUS304`, so 304 was each page's largest number
    and the pages "agreed" on a 304 mm part — a six-part quotation read as one part drawn
    twice. Grades are stripped by the shared `strip_commercial_tokens`."""
    cat = build_page_catalog([FLANGE_80, FLANGE_72])
    assert all(304.0 not in e.overalls for e in cat)


def test_read_extents_decide_when_they_are_supplied() -> None:
    """A plan and its section must stay together, or the model loses a view. Text alone
    cannot say so — dropping what the pages share removes the part's own overall along
    with the fax number — so the reader's extents are the answer when they exist."""
    cat = build_page_catalog([PLAN, SECTION])
    assert pages_are_one_part(cat, [(1150.0, 550.0), (1150.0, 550.0)])
    assert not pages_are_one_part(cat, [(80.0, 80.0), (72.0, 54.0)])


def test_a_page_the_reader_could_not_measure_abstains() -> None:
    """An unreadable page is not evidence of a second part."""
    cat = build_page_catalog([PLAN, SECTION])
    assert pages_are_one_part(cat, [(1150.0, 550.0), None])
    assert pages_are_one_part(cat, [None, None])


def test_extents_agree_is_orientation_independent() -> None:
    assert extents_agree((80.0, 80.0), (80.0, 80.0))
    assert extents_agree((1150.0, 550.0), (550.0, 1150.0))
    assert not extents_agree((80.0, 80.0), (72.0, 54.0))


def test_a_page_with_no_overall_abstains_rather_than_splitting() -> None:
    """A cover letter is not evidence of a second part."""
    cat = build_page_catalog([PLAN, "いつもお世話になっております。よろしくお願いします。"])
    assert pages_are_one_part(cat)


def test_a_single_page_is_never_split() -> None:
    assert pages_are_one_part(build_page_catalog([FLANGE_80]))


def test_the_page_carrying_the_most_drawing_is_chosen() -> None:
    """Not the largest part — that is the rule for parts on ONE sheet. Across pages the
    document's own order decides, and a cover sheet loses on score."""
    cover = "見積依頼 いつもお世話になっております"
    cat = build_page_catalog([cover, PLAN])
    chosen = choose_page(cat)
    assert chosen is not None and chosen.page == 2


def test_ties_go_to_the_earlier_page() -> None:
    cat = build_page_catalog([FLANGE_80, FLANGE_80])
    chosen = choose_page(cat)
    assert chosen is not None and chosen.page == 1


def test_an_empty_document_chooses_nothing() -> None:
    assert choose_page(build_page_catalog([])) is None


def test_a_hole_diameter_never_makes_two_pages_disagree() -> None:
    """Only the page's LARGEST dimension is its part's overall; comparing whole sets
    would call two views different because one also dimensions a hole."""
    cat = build_page_catalog([
        "図番 B 部品名称 板 500 480 t2.0",
        "図番 B 部品名称 板 500 480 101.6 370 t2.0",
    ])
    assert pages_are_one_part(cat)
