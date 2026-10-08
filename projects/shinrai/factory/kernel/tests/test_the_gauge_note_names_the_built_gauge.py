"""The `gauge_unread` note names the thickness the model is built at.

MEASURED 2026-09-24 on 225-260702-100-KS-225: no gauge is stated anywhere in 44k
characters, the vision model proposed `plate.t = 20`, `_apply_stock_gauge` snapped the
extrude to the stock 19 and recorded `used: 19` -- and the commit re-applied the model's
own `plate.t`, so the part shipped 20 mm thick under a note saying 19 was the value in use.
"""
from __future__ import annotations

from factory_kernel.standing_notes import standing_notes


def _plate(height: float, *, extra_ops: list | None = None) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 270.0, "height": 240.0}],
        "dimensions": [{"type": "linear", "id": "t", "value": 20.0, "target": "plate.t", "source": "vlm"}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": height}] + (extra_ops or []),
        "metadata": {"gauge_unread": {"proposed": 20.0, "used": 19.0}},
    }


def _gauge_note(ir: dict) -> str:
    return next(n["message_en"] for n in standing_notes(ir) if n["code"] == "gauge_unread")


def test_the_note_names_the_gauge_the_model_is_built_at() -> None:
    msg = _gauge_note(_plate(20.0))
    assert "20 mm" in msg and "19" not in msg, msg


def test_a_cut_does_not_count_as_the_gauge() -> None:
    msg = _gauge_note(_plate(19.0, extra_ops=[
        {"kind": "extrude", "profile": "plate", "height": 5.0, "op": "cut"}]))
    assert "19 mm" in msg, msg


def test_two_gauges_fall_back_to_the_record() -> None:
    ir = _plate(20.0)
    ir["entities"].append({"kind": "rect", "id": "rib", "corner": [300, 0], "width": 50.0, "height": 50.0})
    ir["ops"].append({"kind": "extrude", "profile": "rib", "height": 6.0})
    assert "19.0 mm" in _gauge_note(ir)
