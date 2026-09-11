"""A size the drawing prints is not a guess, and must not be settled like one.

`_apply_ocr_to_ir` sized a plate from "the two largest distinct linears". That is an
assumption -- which is why the dimensions it writes are ranked `extent_guess`, the bottom
of the evidence table -- and on any sheet whose biggest numbers are not its outline it is
simply the wrong pair.

MEASURED 2026-09-11 through the product API on RK01-00-002. The sheet prints
"Overall Width: 38 mm" and "Overall Height: 80 mm". Its linears are
{38, 80, 8, 12.5, 65, 10, 3}, so the two largest are 80 and 65 -- and 65 is the HOLE
PITCH. The extent was then decided between that guess and the vision model's proposal,
and the job shipped a 125 x 80 plate carrying a "Ø38 hole": the part's own width offered
as a bore.

`labelled_overall` already reads the printed pair and already has its own tests. The
defect was that this merge never asked it.
"""
from __future__ import annotations

from factory_kernel.merge import merge_sketch_ir

# What the doc lane writes for RK01-00-002, trimmed to the lines that matter.
SHEET = (
    "## 2. Dimensioned Views\n"
    "*   **Overall Width:** 38 mm\n"
    "*   **Overall Height:** 80 mm\n"
    "*   **Corner Radius:** 4-R3\n"
    "*   **Top Hole:** 2-Ø6\n"
    "*   **Center Hole Offset:** 12.5 mm\n"
    "*   **Vertical Spacing:** 65 mm\n"
    "*   **Thickness:** 3 mm\n"
    "*   **Hole spacing:** 8 mm\n"
    "*   **Edge:** 10 mm\n"
)


def _payload(text):
    return {"chunks": [{"content": text}], "regions": []}


def _vlm_ir(width, height):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": width, "height": height}],
        "dimensions": [], "features": [], "ops": [],
    }


def _plate(merged):
    return next(e for e in merged["entities"] if e["id"] == "plate")


def _extent_dims(merged):
    return {d["id"]: d for d in merged.get("dimensions", [])
            if str(d.get("target", "")).startswith("plate.")}


def test_the_printed_size_wins_over_the_two_largest_numbers() -> None:
    merged = merge_sketch_ir(_vlm_ir(125.0, 80.0), _payload(SHEET), extent_source="vlm")
    plate = _plate(merged)
    assert (plate["width"], plate["height"]) == (38.0, 80.0), plate


def test_the_hole_pitch_is_never_mistaken_for_the_outline() -> None:
    """65 is the biggest number after 80, and it is a pitch."""
    merged = merge_sketch_ir(_vlm_ir(125.0, 80.0), _payload(SHEET), extent_source="vlm")
    plate = _plate(merged)
    assert 65.0 not in (plate["width"], plate["height"])


def test_the_printed_size_is_recorded_as_a_reading_not_a_guess() -> None:
    merged = merge_sketch_ir(_vlm_ir(125.0, 80.0), _payload(SHEET), extent_source="vlm")
    dims = _extent_dims(merged)
    assert dims["ocr_w"]["source"] == "ocr_callout", dims["ocr_w"]
    assert dims["ocr_h"]["source"] == "ocr_callout", dims["ocr_h"]


def test_the_model_proposal_is_not_left_on_the_ballot_against_it() -> None:
    """`vlm` and `ocr_callout` rank equal, and a tie here is not a tie."""
    merged = merge_sketch_ir(_vlm_ir(125.0, 80.0), _payload(SHEET), extent_source="vlm")
    dims = _extent_dims(merged)
    assert "read_w" not in dims and "read_h" not in dims, dims


def test_a_sheet_that_prints_nothing_still_uses_the_old_rule() -> None:
    """The guess must survive for the drawings that give it nothing better."""
    bare = "Plate 300 mm x 120 mm, 4-Ø8, t 6 mm\n"
    merged = merge_sketch_ir(_vlm_ir(0.0, 0.0), _payload(bare))
    plate = _plate(merged)
    assert {plate["width"], plate["height"]} == {300.0, 120.0}, plate
    dims = _extent_dims(merged)
    assert dims["ocr_w"]["source"] == "extent_guess"


def test_a_printed_size_is_taken_whatever_the_model_drew() -> None:
    """Orientation comes from the labels, not from the proposal's aspect."""
    for w, h in ((125.0, 80.0), (80.0, 125.0), (10.0, 10.0)):
        merged = merge_sketch_ir(_vlm_ir(w, h), _payload(SHEET), extent_source="vlm")
        plate = _plate(merged)
        assert (plate["width"], plate["height"]) == (38.0, 80.0), (w, h, plate)


def test_japanese_labels_read_the_same_way() -> None:
    ja = "全幅 250 mm\n全高 90 mm\n4-Ø8\nピッチ 300 mm\n板厚 3 mm\n"
    merged = merge_sketch_ir(_vlm_ir(300.0, 90.0), _payload(ja), extent_source="vlm")
    plate = _plate(merged)
    assert (plate["width"], plate["height"]) == (250.0, 90.0), plate
