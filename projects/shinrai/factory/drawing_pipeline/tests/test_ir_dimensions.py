"""Stage 6 dimensions: split from features. Reference and struck are not driving."""
from __future__ import annotations

from drawing_pipeline.ir import call


def _pkg(ocr, holes=({"id": "h1"},)):
    return {
        "pages": (
            {
                "page_id": "page_001",
                "ocr": ocr,
                "holes": holes,
                "page_notes": (),
                "geometry": {},
                "scale": {},
                "spatial": (),
                "links": (),
            },
        )
    }


def test_14_struck_text_is_not_driving():
    pkg = _pkg(
        (
            {"id": "ocr_old", "text": "70", "original_text": "70", "struck": True, "bbox": (1.0, 2.0, 3.0, 4.0)},
            {"id": "ocr_new", "text": "51", "original_text": "51", "handwritten": True, "bbox": (5.0, 6.0, 7.0, 8.0)},
        )
    )
    rows = (
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_old",), "role": "struck", "driving": False},
        {"feature_type": "correction", "geometry_refs": ("h1",), "linked_ocr": ("ocr_new",), "driving": True},
    )
    dims = call("ir.dimensions", pkg, features=rows)
    feats = call("ir.features", pkg, features=rows)
    assert tuple(item["feature_type"] for item in feats) == ()
    by_ocr = {item["linked_ocr"]: item for item in dims}
    assert by_ocr[("ocr_old",)]["driving"] is False
    assert by_ocr[("ocr_old",)]["kind"] == "dimension"
    assert by_ocr[("ocr_old",)]["bbox"] == (1.0, 2.0, 3.0, 4.0)
    assert by_ocr[("ocr_new",)]["driving"] is not False
    assert by_ocr[("ocr_new",)]["dim_type"] == "correction"
    ir = {"dimensions": dims, "features": feats}
    assert tuple(item["linked_ocr"] for item in call("ir.driving", ir)) == (("ocr_new",),)


def test_15_parenthesised_value_is_reference_not_driving():
    pkg = _pkg(
        (
            {"id": "ocr_ref", "text": "(46)", "original_text": "(46)", "bbox": (10.0, 11.0, 12.0, 13.0)},
            {"id": "ocr_drv", "text": "143", "original_text": "143", "bbox": (20.0, 21.0, 22.0, 23.0)},
        )
    )
    rows = (
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_ref",), "role": "reference", "driving": False},
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_drv",), "driving": True},
    )
    dims = call("ir.dimensions", pkg, features=rows)
    by_ocr = {item["linked_ocr"]: item for item in dims}
    assert by_ocr[("ocr_ref",)]["driving"] is False
    assert by_ocr[("ocr_ref",)]["dim_type"] == "reference"
    assert by_ocr[("ocr_ref",)]["bbox"] == (10.0, 11.0, 12.0, 13.0)
    assert by_ocr[("ocr_drv",)]["driving"] is not False
    ir = {"dimensions": dims}
    driving = call("ir.driving", ir)
    assert tuple(item["linked_ocr"] for item in driving) == (("ocr_drv",),)
    assert all(item["linked_ocr"] != ("ocr_ref",) for item in driving)


def test_unit_copied_from_ocr_row():
    pkg = _pkg(({"id": "ocr_1", "text": "143", "original_text": "143", "bbox": (1.0, 2.0, 3.0, 4.0), "unit": "mm"},))
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["unit"] == "mm"
    assert "tolerance" not in dims[0]


def test_unit_lifted_from_ocr_text():
    pkg = _pkg(({"id": "ocr_1", "text": "143mm", "original_text": "143mm", "bbox": (1.0, 2.0, 3.0, 4.0)},))
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["unit"] == "mm"


def test_tolerance_copied_when_ocr_already_states_a_band():
    pkg = _pkg(
        ({"id": "ocr_1", "text": "12±0.2", "original_text": "12±0.2", "bbox": (1.0, 2.0, 3.0, 4.0), "tolerance": "±0.2"},)
    )
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["tolerance"] == "±0.2"


def test_tolerance_lifted_from_stated_band_in_ocr_text():
    pkg = _pkg(({"id": "ocr_1", "text": "12±0.2", "original_text": "12±0.2", "bbox": (1.0, 2.0, 3.0, 4.0)},))
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["tolerance"] == "±0.2"


def test_dimension_geometry_refs_resolve_to_evidence_center_not_the_look():
    pkg = _pkg(
        ({"id": "ocr_1", "text": "12", "original_text": "12", "bbox": (1.0, 2.0, 3.0, 4.0)},),
        holes=({"id": "h1", "center_px": (40.0, 60.0)},),
    )
    rows = (
        {
            "feature_type": "dimension",
            "geometry_refs": ("h1",),
            "linked_ocr": ("ocr_1",),
            "center": [0, 0],
        },
    )
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["center"] == (40.0, 60.0)
    assert dims[0]["geometry_refs"] == ("h1",)


def test_dimension_copies_consensus_original_text():
    pkg = _pkg(
        ({"id": "ocr_1", "text": "面取り", "original_text": "面取り", "bbox": (1.0, 2.0, 3.0, 4.0)},),
    )
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert dims[0]["original_text"] == "面取り"
    assert dims[0]["source_ocr"] == "ocr_1"


def test_no_invented_iso2768_when_ocr_has_no_band():
    pkg = _pkg(({"id": "ocr_1", "text": "143", "original_text": "143", "bbox": (1.0, 2.0, 3.0, 4.0)},))
    rows = ({"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},)
    dims = call("ir.dimensions", pkg, features=rows)
    assert "tolerance" not in dims[0]
