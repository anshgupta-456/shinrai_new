"""A joined document renames every id a dimension names, and still knows its sheet.

MEASURED 2026-09-25 on 074-260702-7131-NAM (manual upload, 4 pages, pages 2-4 set aside
as CAD-dialog screenshots). Page 1 read correctly -- a 306 x 50 x 5 plate, three M12
holes and three Ø12 slots, six features against six called out -- and shipped
`feature_count_underfit: ~8 called out, 6 modelled`, review_required. Both phantom
features came from the join renaming ids:

    h1,h2      -> p1_h1,h2       `h2` no longer exists; `p1_h2` does
    thickness  -> p1_thickness   no longer recognised as the sheet

`_dimensioned_but_unmodelled` counted each as a feature the reader saw and skipped.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.resolve import names_the_sheet
from factory_kernel.verify import _dimensioned_but_unmodelled

PAGE = {
    "schema_version": 2,
    "units": "mm",
    "view": "front",
    "entities": [
        {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": 306.0, "height": 50.0},
    ],
    "features": [
        {"kind": "hole", "id": "h1", "center": [10.0, 40.0], "diameter": 12.0},
        {"kind": "hole", "id": "h2", "center": [153.0, 40.0], "diameter": 12.0},
    ],
    "dimensions": [
        {"id": "d1", "type": "linear", "target": "h1,h2", "value": 143.0},
        {"id": "d2", "type": "linear", "target": "thickness", "value": 5.0},
    ],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0, "op": "add"}],
    "metadata": {},
}


def _joined() -> dict:
    return combine_page_irs([(1, PAGE)])


def test_every_id_in_a_pitch_is_renamed() -> None:
    targets = [d.get("target") for d in _joined()["dimensions"]]
    assert "p1_h1,p1_h2" in targets, targets


def test_a_renamed_thickness_still_names_the_sheet() -> None:
    assert names_the_sheet("p1_thickness")
    assert names_the_sheet("p1b_t")
    assert names_the_sheet("p12_plate.t")


def test_a_feature_that_merely_starts_like_a_page_is_not_the_sheet() -> None:
    assert not names_the_sheet("p1_h1")
    assert not names_the_sheet("plate_thickness_rib")


def test_the_joined_page_has_no_phantom_features() -> None:
    parsed = parse_sketch_ir(_joined())
    assert parsed.ir is not None, parsed
    assert _dimensioned_but_unmodelled(parsed.ir) == 0


def test_a_genuinely_missing_hole_is_still_counted() -> None:
    page = dict(PAGE, dimensions=[{"id": "d1", "type": "linear", "target": "h1,h9",
                                        "value": 143.0}])
    parsed = parse_sketch_ir(combine_page_irs([(1, page)]))
    assert parsed.ir is not None, parsed
    assert _dimensioned_but_unmodelled(parsed.ir) == 1
