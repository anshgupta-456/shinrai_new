"""A thickness the vision model proposed is not evidence for that thickness.

Audit 2026-09-24:

* C1 -- `resolve_authoritative_thickness` accepted ANY thickness-named dimension whatever
  its source, so the model's own `plate.t` vouched for the model's own extrude and the
  fabrication guard's `synthetic_dimension` could never fire.
* C2 -- at the commit point a dotted `<profile>.t` (the model's spelling) beat the gauge OCR
  read: the pipeline verified 3.2 and the job shipped the model's 10.
"""
from __future__ import annotations

from factory_kernel.merge import flag_fabricated_extrude, resolve_authoritative_thickness
from factory_kernel.resolve import materialize_dimensions
from factory_kernel.standing_notes import standing_notes


def _plate(height, dims, ocr_text=""):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200.0, "height": 100.0}],
        "dimensions": dims,
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": height}],
        "metadata": {"ocr_text": ocr_text},
    }


VLM_T = {"type": "linear", "id": "t1", "value": 6.0, "target": "plate.t", "source": "vlm"}


def test_the_models_thickness_is_not_authoritative_to_the_guard() -> None:
    ir = _plate(6.0, [VLM_T])
    assert resolve_authoritative_thickness(ir) == 6.0, "unchanged for the clamp"
    assert resolve_authoritative_thickness(ir, trusted_only=True) is None


def test_a_thickness_only_the_model_states_is_flagged_fabricated() -> None:
    out = flag_fabricated_extrude(_plate(6.0, [VLM_T], ocr_text="W 200\nH 100\n"))
    assert out["metadata"].get("fabricated_dimensions") == ["thickness"]


def test_a_printed_gauge_still_backs_the_thickness() -> None:
    out = flag_fabricated_extrude(_plate(3.2, [VLM_T], ocr_text="SPHC t3.2\n"))
    assert "fabricated_dimensions" not in out["metadata"]


def test_an_unstamped_legacy_thickness_is_still_trusted() -> None:
    legacy = {"type": "linear", "id": "ocr_thickness", "value": 3.2, "target": "thickness"}
    assert resolve_authoritative_thickness(_plate(3.2, [legacy]), trusted_only=True) == 3.2


def test_on_one_plate_the_read_gauge_beats_the_models_and_the_disagreement_is_kept() -> None:
    ir = _plate(3.2, [
        {"type": "linear", "id": "t1", "value": 10.0, "target": "plate.t", "source": "vlm"},
        {"type": "linear", "id": "ocr_thickness", "value": 3.2, "target": "thickness",
         "source": "ocr_callout"},
    ], ocr_text="SPHC t3.2\n")
    out = materialize_dimensions(ir)
    assert out["ops"][0]["height"] == 3.2
    record = out["metadata"].get("thickness_conflict_commit")
    assert record == {"read": 3.2, "proposed": 10.0, "used": 3.2}
    assert "thickness_conflict" in [n["code"] for n in standing_notes(out)]


def test_a_typed_thickness_wins_and_answers_the_note() -> None:
    ir = _plate(3.2, [
        {"type": "linear", "id": "t1", "value": 10.0, "target": "plate.t", "source": "vlm"},
        {"type": "linear", "id": "t_op", "value": 4.5, "target": "thickness", "source": "operator"},
    ])
    out = materialize_dimensions(ir)
    assert out["ops"][0]["height"] == 4.5
    assert "thickness_conflict" not in [n["code"] for n in standing_notes(out)]


def test_a_joined_sheet_keeps_each_parts_own_gauge() -> None:
    """The per-profile rule exists for a sheet of several gauges; it is untouched."""
    ir = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "p1", "corner": [0, 0], "width": 100.0, "height": 50.0},
            {"kind": "rect", "id": "p2", "corner": [150, 0], "width": 100.0, "height": 50.0},
        ],
        "dimensions": [
            {"type": "linear", "id": "t1", "value": 3.2, "target": "p1.t", "source": "vlm"},
            {"type": "linear", "id": "t2", "value": 10.0, "target": "p2.t", "source": "vlm"},
            {"type": "linear", "id": "ocr_thickness", "value": 3.2, "target": "thickness",
             "source": "ocr_callout"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "p1", "height": 3.2},
                {"kind": "extrude", "profile": "p2", "height": 3.2}],
        "metadata": {},
    }
    out = materialize_dimensions(ir)
    assert [o["height"] for o in out["ops"]] == [3.2, 10.0]
    assert "thickness_conflict_commit" not in out["metadata"]
