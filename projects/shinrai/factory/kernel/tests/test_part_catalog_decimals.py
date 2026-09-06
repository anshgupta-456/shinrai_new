"""A decimal dimension is not a numbered part.

MEASURED 2026-09-07 on complex_drawing_2: the sheet's dimensions 31.65, 36.75, 55.1, 45.1
and 12.7 each matched the numbered-item marker as "31." + title "65", giving a SIX-part
catalog for a sheet whose parts carry no numbers at all. The pipeline then scoped its
read to one of those fragments and modelled a 100 x 100 plate instead of the 500 x 480
panel the sheet is about — and, because a catalog entry looks the same however it was
produced, the answer looked like a part.
"""
from __future__ import annotations

from factory_kernel.part_catalog import extract_part_catalog


def test_decimal_dimensions_are_not_parts() -> None:
    text = "\n".join(["31.65", "36.75", "55.1", "45.1", "12.7(メス)バルブ架台"])
    assert extract_part_catalog(text) == []


def test_a_numbered_item_still_needs_a_name() -> None:
    """`7. 143` is a number that wrapped, not part seven."""
    assert extract_part_catalog("7. 143\n8. 219\n9. 27") == []


def test_real_numbered_items_survive() -> None:
    cat = extract_part_catalog(
        "1. Base plate SS400 t6\n2. Cover plate SUS304 t3\n3. Bracket SPHC"
    )
    assert [c["id"] for c in cat] == ["part-01", "part-02", "part-03"]
    assert cat[0]["label"].startswith("1 Base plate")


def test_circled_markers_are_never_guarded_away() -> None:
    """normaldrawing_2's parts are marked with circled numerals, which nothing else on a
    drawing uses — so they need no decimal guard and must not be caught by one."""
    cat = extract_part_catalog(
        "① ミガキ t1.6 数量16\n"
        "② ミガキ t1.6 数量16\n"
        "③ ミガキ t3.2 数量16"
    )
    assert [c["id"] for c in cat] == ["part-01", "part-02", "part-03"]


def test_a_decimal_beside_real_items_does_not_add_a_part() -> None:
    cat = extract_part_catalog(
        "1. Base plate SS400\n31.65\n2. Cover plate SUS304\n55.1"
    )
    assert [c["id"] for c in cat] == ["part-01", "part-02"]
