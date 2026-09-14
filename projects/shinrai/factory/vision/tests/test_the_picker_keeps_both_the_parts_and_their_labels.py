"""Naming the pages must not un-name the parts.

MEASURED 2026-09-14 on 452-260702-100-KS-452. `combine_page_irs` returns one entry per
part modelled; the join then did

    if page_parts:
        combined["parts"] = page_parts

which replaces that with one entry per PAGE. So a four-part model shipped a three-entry
picker -- `page-01`, `page-02`, `page-03` -- and page 1's second plate had no entry at
all, while the entities plainly listed `p1_plate`, `p1b_plate`, `p2_l_profile`,
`p3_l_profile`.

Both lists carry something the other needs. The per-part list knows HOW MANY parts there
are and gives them distinct ids; the per-page list carries the label the operator reads
(`p1 145 × 74`) and the text excerpt that tells the pages apart. Merge them: keep every
part, and give each the page-level label of the page it came off.

A page drawing several parts numbers ALL of them (`#1`, `#2`), never just the later ones
-- an unnumbered entry beside a numbered one reads as the whole page.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402

#: What `combine_page_irs` produces for KS-452: four parts, page 1 twice.
MODELLED = [
    {"id": "page-01", "label": "p1", "page": 1, "bbox": None, "ocr_excerpt": ""},
    {"id": "page-01b", "label": "p1 #2", "page": 1, "bbox": None, "ocr_excerpt": ""},
    {"id": "page-02", "label": "p2", "page": 2, "bbox": None, "ocr_excerpt": ""},
    {"id": "page-03", "label": "p3", "page": 3, "bbox": None, "ocr_excerpt": ""},
]

#: What `parts_from_pages` produces: one per page, richly labelled.
BY_PAGE = [
    {"id": "page-01", "label": "p1 145 × 74", "page": 1, "bbox": None,
     "ocr_excerpt": "MAIL SHEET ..."},
    {"id": "page-02", "label": "p2 1262 × 160", "page": 2, "bbox": None,
     "ocr_excerpt": "t3.2 Z ..."},
    {"id": "page-03", "label": "p3 70 × 66.5", "page": 3, "bbox": None,
     "ocr_excerpt": "t3.2 L ..."},
]


def test_every_modelled_part_survives_the_labelling() -> None:
    out = FP._label_parts_from_pages(MODELLED, BY_PAGE)
    assert len(out) == 4, out
    assert [p["id"] for p in out] == ["page-01", "page-01b", "page-02", "page-03"], out


def test_the_page_label_reaches_the_part() -> None:
    out = FP._label_parts_from_pages(MODELLED, BY_PAGE)
    assert out[2]["label"] == "p2 1262 × 160", out[2]
    assert out[2]["ocr_excerpt"] == "t3.2 Z ...", out[2]


def test_two_parts_off_one_page_are_both_numbered() -> None:
    """Neither may wear the bare page label: that reads as the whole sheet."""
    out = FP._label_parts_from_pages(MODELLED, BY_PAGE)
    first, second = out[0]["label"], out[1]["label"]
    assert first != second, (first, second)
    assert "145 × 74" in first and "145 × 74" in second, (first, second)
    assert first.endswith("#1") and second.endswith("#2"), (first, second)


def test_a_page_with_one_part_is_not_numbered() -> None:
    out = FP._label_parts_from_pages(MODELLED, BY_PAGE)
    assert out[2]["label"] == "p2 1262 × 160", "a lone part needs no ordinal"


def test_no_page_labels_leaves_the_parts_alone() -> None:
    out = FP._label_parts_from_pages(MODELLED, [])
    assert [p["id"] for p in out] == [p["id"] for p in MODELLED], out
    assert len(out) == 4


def test_no_parts_falls_back_to_the_pages() -> None:
    """A document whose join produced no part list still offers its pages."""
    out = FP._label_parts_from_pages([], BY_PAGE)
    assert [p["id"] for p in out] == ["page-01", "page-02", "page-03"], out


def test_a_part_from_an_unknown_page_is_kept_as_it_is() -> None:
    odd = [{"id": "page-09", "label": "p9", "page": 9, "bbox": None, "ocr_excerpt": ""}]
    out = FP._label_parts_from_pages(odd, BY_PAGE)
    assert out == odd, out


def test_the_join_uses_it() -> None:
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_label_parts_from_pages(" in src, "the join still clobbers the part list"
    assert 'combined["parts"] = page_parts' not in src, (
        "the per-page list must not replace the per-part list"
    )
