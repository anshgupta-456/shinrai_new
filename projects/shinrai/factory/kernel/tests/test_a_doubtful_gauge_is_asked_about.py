"""A gauge the record itself doubts is put to the operator, not hidden.

MEASURED 2026-10-21 on a customer sheet: the sheet says `SS16 t =2枚` (two pieces),
PaddleOCR dropped the `枚`, so `t =2` read as a 2 mm gauge. The vision model proposed 5, the
model was extruded at 5, and the IR carried both numbers on a plate with M12 threads -- with
nothing telling the operator they disagreed.
"""
from __future__ import annotations

from factory_kernel.standing_notes import standing_notes


def _plate(height: float, *, ocr_t: float | None = None, thread: str | None = None,
           source: str = "ocr_callout", operator: bool = False) -> dict:
    dims = [{"type": "linear", "id": "p1_t", "value": height, "target": "p1_plate.t", "source": "vlm"}]
    if ocr_t is not None:
        dims.append({"type": "linear", "id": "p1_ocr_thickness", "value": ocr_t,
                     "target": "p1_thickness", "source": source})
    if operator:
        dims.append({"type": "linear", "id": "op_t", "value": height, "target": "p1_plate.t",
                     "source": "operator"})
    feats = []
    if thread:
        feats.append({"kind": "feature", "id": "t1", "feature_type": "thread",
                      "center": [10, 10], "params": {"spec": thread}})
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "p1_plate", "corner": [0, 0], "width": 306.0, "height": 50.0}],
        "dimensions": dims, "features": feats,
        "ops": [{"kind": "extrude", "profile": "p1_plate", "height": height, "op": "add"}],
        "metadata": {},
    }


def _codes(ir: dict) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def test_an_ocr_gauge_that_disagrees_with_the_build_is_named() -> None:
    notes = {n["code"]: n for n in standing_notes(_plate(5.0, ocr_t=2.0))}
    assert "thickness_conflict" in notes
    msg = notes["thickness_conflict"]["message_en"]
    assert "2 mm" in msg and "5 mm" in msg and "枚" in msg, msg
    assert notes["thickness_conflict"]["message_ja"]


def test_agreeing_numbers_raise_nothing() -> None:
    assert "thickness_conflict" not in _codes(_plate(2.0, ocr_t=2.0))


def test_a_model_guess_is_not_an_ocr_callout() -> None:
    # Only a number read off the sheet can contradict the build; the model's own is the build.
    assert "thickness_conflict" not in _codes(_plate(5.0, ocr_t=2.0, source="vlm"))


def test_an_m12_thread_in_two_millimetres_is_flagged() -> None:
    notes = {n["code"]: n for n in standing_notes(_plate(2.0, thread="M12"))}
    assert "thread_exceeds_thickness" in notes
    assert "M12" in notes["thread_exceeds_thickness"]["message_en"]


def test_an_m12_thread_in_a_plate_that_can_hold_it_is_not() -> None:
    assert "thread_exceeds_thickness" not in _codes(_plate(16.0, thread="M12"))
    assert "thread_exceeds_thickness" not in _codes(_plate(4.0, thread="M12"))   # 12/3 = 4: on the line


def test_a_thin_sheet_with_a_small_thread_is_not() -> None:
    assert "thread_exceeds_thickness" not in _codes(_plate(2.0, thread="M4"))


def test_the_thread_may_be_named_only_in_the_manufacturing_record() -> None:
    ir = _plate(2.0)
    ir["manufacturing"] = {"thread_specs": ["M12"]}
    assert "thread_exceeds_thickness" in _codes(ir)


def test_a_thickness_a_human_typed_answers_both() -> None:
    ir = _plate(5.0, ocr_t=2.0, thread="M12", operator=True)
    assert "thickness_conflict" not in _codes(ir)
    assert "thread_exceeds_thickness" not in _codes(ir)


def test_the_new_codes_are_soft() -> None:
    # A gauge question is something to confirm, not a reason to refuse to emit the model.
    from factory_kernel.clarify_policy import is_hard

    assert not is_hard("thickness_conflict")
    assert not is_hard("thread_exceeds_thickness")


def test_slots_read_from_the_ink_are_named_to_the_operator() -> None:
    ir = _plate(5.0)
    ir["metadata"] = {"slots_from_ink": {"count": 3, "slots": [{"id": "h1", "width": 12.0, "length": 17.0}]}}
    notes = {n["code"]: n for n in standing_notes(ir)}
    assert "slots_from_ink_note" in notes
    assert "12 × 17 mm" in notes["slots_from_ink_note"]["message_en"]
    assert notes["slots_from_ink_note"]["message_ja"]
    from factory_kernel.clarify_policy import is_hard

    assert not is_hard("slots_from_ink_note")
    assert "slots_from_ink_note" not in [n["code"] for n in standing_notes(_plate(5.0))]


def test_a_bend_read_by_the_model_is_put_to_the_operator() -> None:
    ir = _plate(3.0)
    ir["metadata"] = {"bend_read_by_model": {"flange": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}}
    notes = {n["code"]: n for n in standing_notes(ir)}
    assert "bend_read_by_model_note" in notes
    assert "25 mm flange" in notes["bend_read_by_model_note"]["message_en"]
    assert notes["bend_read_by_model_note"]["message_ja"]
    from factory_kernel.clarify_policy import is_hard

    assert not is_hard("bend_read_by_model_note")
    assert "bend_read_by_model_note" not in [n["code"] for n in standing_notes(_plate(3.0))]
