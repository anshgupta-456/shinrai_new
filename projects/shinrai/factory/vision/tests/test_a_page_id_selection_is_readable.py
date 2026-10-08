"""A part picked from a joined document's list can be read on its own.

Audit 2026-09-24, finding G6. The picker of a joined document offers `page-01`, `page-01b`,
`page-02`, and /select-part and /split send those ids back. Every one ended in
`part_selection_invalid` with no geometry: the text lookup knows only the sheet's own ①②
ids, and nothing re-cropped the second part of a page -- so the remedy every multi-part
note points the operator to did not exist, and those jobs could never leave review.

The full route needs the OCR plane (a selected part is read as a child with its own OCR),
so this pins the id arithmetic and the two places the route is wired.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as fp  # noqa: E402
from factory_kernel.page_catalog import page_from_part_id, page_part_id, part_index_from_id  # noqa: E402


def test_the_ids_the_picker_offers_name_a_page_and_a_part() -> None:
    for page in (1, 2, 12):
        for index in (0, 1, 2):
            pid = page_part_id(page, index)
            assert page_from_part_id(pid) == page
            assert part_index_from_id(pid) == index


def test_a_catalog_id_is_not_a_page_id() -> None:
    assert page_from_part_id("part-01") is None
    assert part_index_from_id("part-01") == 0


def test_a_page_id_skips_the_catalog_text_lookup() -> None:
    src = inspect.getsource(fp._run_factory_fugu_pipeline)
    assert "elif selected_part_id and page_from_part_id(selected_part_id) is None:" in src


def test_a_page_id_on_a_split_page_is_read_as_its_own_part() -> None:
    src = inspect.getsource(fp._run_factory_fugu_pipeline)
    at = src.index("_sel_page = page_from_part_id(selected_part_id)")
    block = src[at:at + 2500]
    assert "part_index_from_id(selected_part_id)" in block
    assert "_padded_part_box" in block, "cropped the way the join crops it"
    assert "sheet_text=_sheet" in block, "with the page's notes, which a crop lacks"
    assert '"part_selected_by"] = "operator"' in block
