"""part_catalog.locate_parts — a part is a region of the page, joined to its marker."""
from __future__ import annotations

from factory_kernel.part_catalog import extract_part_catalog, locate_parts

TEXT = "① プレート 120 x 80 t6\n② ブラケット 60 x 40 t3\n材質 SS400"


def test_catalog_entries_get_the_ink_nearest_their_marker():
    catalog = extract_part_catalog(TEXT)
    assert [p["id"] for p in catalog] == ["part-01", "part-02"]
    markers = [
        ("① プレート", (0.10, 0.10, 0.20, 0.13)),
        ("② ブラケット", (0.60, 0.10, 0.72, 0.13)),
        ("SS400", (0.80, 0.90, 0.90, 0.93)),
    ]
    ink = [(0.08, 0.15, 0.40, 0.60), (0.58, 0.15, 0.85, 0.45), (0.05, 0.62, 0.42, 0.70)]  # part ①, part ②, ①'s dim row
    located = locate_parts(catalog, markers, ink)
    a = next(p for p in located if p["id"] == "part-01")
    b = next(p for p in located if p["id"] == "part-02")
    assert a["bbox"] == [0.03, 0.08, 0.44, 0.72], "marker ∪ its two ink regions, padded"
    assert b["bbox"] == [0.56, 0.08, 0.87, 0.47]
    assert "located_by" not in a


def test_a_part_with_no_marker_or_no_ink_stays_text_only():
    catalog = extract_part_catalog(TEXT)
    located = locate_parts(catalog, [("① プレート", (0.10, 0.10, 0.20, 0.13))], [])
    a = next(p for p in located if p["id"] == "part-01")
    b = next(p for p in located if p["id"] == "part-02")
    assert a["bbox"] is not None and b["bbox"] is None
    assert locate_parts(catalog, [], [(0.1, 0.1, 0.5, 0.5)])[0]["bbox"] is None


def test_ink_far_from_every_marker_is_left_alone():
    catalog = extract_part_catalog(TEXT)
    located = locate_parts(catalog, [("①", (0.10, 0.10, 0.12, 0.13))], [(0.70, 0.70, 0.95, 0.95)])
    assert located[0]["bbox"] == [0.08, 0.08, 0.14, 0.15], "the marker alone; the far ink is not this part"


def test_digit_labels_and_circled_labels_match_either_way():
    catalog = extract_part_catalog("1. base plate\n2. bracket")
    located = locate_parts(catalog, [("②", (0.6, 0.1, 0.62, 0.13)), ("① base", (0.1, 0.1, 0.2, 0.13))], [])
    assert located[0]["bbox"] is not None and located[1]["bbox"] is not None


def test_input_catalog_is_not_mutated():
    catalog = extract_part_catalog(TEXT)
    before = [dict(p) for p in catalog]
    locate_parts(catalog, [("①", (0.1, 0.1, 0.2, 0.13))], [(0.1, 0.2, 0.3, 0.4)])
    assert catalog == before
