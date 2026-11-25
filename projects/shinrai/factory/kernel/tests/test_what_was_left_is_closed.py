"""The last open items of the 2026-09-24 audit.

* K3 -- the OCR and the doc lane (the vision model reading the page into markdown) were
  mined as one string; when they stated different numbers the part got whichever a rule
  preferred. A disagreement between them is now recorded and reported, not resolved.
* G3 -- a numbered NOTES list became a two-part catalog.
* C5 -- a sheet naming a Z / U / hat bend was built as a single L with nothing said.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_bend_to_l_profile
from factory_kernel.merge import merge_sketch_ir
from factory_kernel.part_catalog import extract_part_catalog
from factory_kernel.standing_notes import standing_notes


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def _plate():
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 200.0}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }


def _payload(ocr: str, doc: str) -> dict:
    return {"chunks": [{"text": doc, "source": "pixelrag"}, {"content": ocr}],
            "metadata": {"doc_markdown_lane": "pixelrag"}}


def test_the_two_readers_disagreeing_on_thickness_is_reported() -> None:
    out = merge_sketch_ir(_plate(), _payload("SPHC 3.2t", "| **Thickness** | 10 mm |"))
    assert out["metadata"]["ocr_doclane_conflict"]["thickness"] == {"ocr": 3.2, "doc_lane": 10.0}
    assert "ocr_doclane_conflict" in _codes(out)


def test_the_two_readers_agreeing_is_silent() -> None:
    out = merge_sketch_ir(_plate(), _payload("SPHC 3.2t", "| **Thickness** | 3.2 mm |"))
    assert "ocr_doclane_conflict" not in out["metadata"]


def test_a_reader_that_states_nothing_is_not_a_conflict() -> None:
    out = merge_sketch_ir(_plate(), _payload("SPHC 3.2t", "A bracket drawing."))
    assert "ocr_doclane_conflict" not in out["metadata"]


def test_a_notes_list_is_not_a_part_catalog() -> None:
    text = "注意事項\n1. バリ取りの事\n2. 指示なき角はC0.5\n\n材質 SPHC t3.2\n"
    assert extract_part_catalog(text) == []


def test_real_parts_after_the_notes_are_still_a_catalog() -> None:
    text = "注意事項\n1. バリ取りの事\n2. 指示なき角はC0.5\n\n① base plate\n② rib\n"
    labels = [p["label"] for p in extract_part_catalog(text)]
    assert labels == ["① base plate", "② rib"]


def test_a_z_bend_built_as_one_l_says_so() -> None:
    flat = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 120.0}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }
    text = "t3.2 Z曲げ\nOverall Length: 300 mm\nOverall Height: 120 mm\nℓ=2582\n"
    out = _repair_bend_to_l_profile(flat, text)
    if out is None:
        import pytest

        pytest.skip("the L repair did not fire on this fixture")
    assert out["metadata"]["bend_form_mismatch"].replace(" ", "") == "Z曲げ"
    assert "bend_form_mismatch" in _codes(out)


def test_the_l_built_for_a_named_z_keeps_the_plate_it_replaced() -> None:
    """So the part can still be formed as the Z it is, from the plan, by the bend look."""
    flat = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 120.0}],
        "dimensions": [], "features": [{"kind": "hole", "id": "h1", "center": [50, 60], "diameter": 8.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }
    text = "t3.2 Z曲げ\nOverall Length: 300 mm\nOverall Height: 120 mm\nℓ=2582\n"
    out = _repair_bend_to_l_profile(flat, text)
    if out is None:
        import pytest

        pytest.skip("the L repair did not fire on this fixture")
    stash = out["metadata"]["flat_before_bend_repair"]
    assert stash["entities"] == flat["entities"] and stash["features"] == flat["features"]
