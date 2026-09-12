"""Drawing parity compares the plate to what the sheet CALLS the plate.

MEASURED 2026-09-12 on 162-260701-940-BIN. The doc lane labelled the plate clearly --
`Overall Width: 80`, `Overall Height: 150` -- but the only BARE linears the text yields
are the slot's `10 x 20`, and the parity check took the two largest bare numbers as the
plate. So an 80 x 150 plate the reader had sized correctly was scored
`width_mismatch: ir=80 ocr=20`, parity fell to 0.70, and a reading that verified at 1.0
was discarded for a vision model that found no features.

A label says WHICH dimension a number is, which is stronger evidence than a bare pair.
The slot-callout reader already holds that rule; now the parity check does too. And when
there IS no label, the bare comparison no longer assumes the plate is landscape.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.qa_drawing import qa_drawing_parity


def _plate(w: float, h: float):
    parsed = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def test_the_labelled_overall_is_the_plate() -> None:
    """The bare pair here is a SLOT. The label is the plate."""
    text = "Overall Width: 60\nOverall Height: 200\n長穴 (8x16)\nt=3\n"
    qa = qa_drawing_parity(_plate(60.0, 200.0), text)
    assert qa.ok, qa.issues


def test_a_labelled_overall_that_disagrees_is_still_a_mismatch() -> None:
    text = "Overall Width: 60\nOverall Height: 200\n"
    qa = qa_drawing_parity(_plate(60.0, 180.0), text)
    assert not qa.ok
    assert any(i.startswith("height_mismatch") for i in qa.issues), qa.issues


def test_without_a_label_the_bare_numbers_are_used() -> None:
    qa = qa_drawing_parity(_plate(120.0, 80.0), "120 x 80 mm plate, t=3")
    assert qa.ok, qa.issues


def test_a_bare_pair_has_no_orientation() -> None:
    """The old form matched WIDTH to the largest bare number -- right for a landscape
    plate, and a double mismatch for every portrait one."""
    qa = qa_drawing_parity(_plate(80.0, 120.0), "120 x 80 mm plate, t=3")
    assert qa.ok, qa.issues


def test_bare_numbers_that_disagree_still_fail() -> None:
    qa = qa_drawing_parity(_plate(80.0, 120.0), "150 x 80 mm plate, t=3")
    assert not qa.ok


def test_a_label_the_drawing_transposed_is_still_the_same_two_numbers() -> None:
    """`_plate_dims` transposes a labelled pair the drawing shows the other way round.
    Parity then held the plate to the label's ORDER and re-created the mismatch --
    MEASURED 2026-09-13 on 590-260625-9253-MH: plate 40 x 50, label `50 / 40`,
    `width_mismatch ir=40 ocr=50`, and a correct reading sent to the VLM again."""
    text = "Overall Width: 90\nOverall Height: 60\nt=3\n"
    assert qa_drawing_parity(_plate(60.0, 90.0), text).ok
    assert qa_drawing_parity(_plate(90.0, 60.0), text).ok
    assert not qa_drawing_parity(_plate(60.0, 80.0), text).ok
