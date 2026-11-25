"""A callout whose `φ` the OCR dropped still counts, when its size is one the sheet states.

MEASURED 2026-10-21 on a customer sheet: the sheet says `3-M12` (three tapped holes) and
`3-φ12長穴` (three slots). Paddle drops the `φ` and the `長穴`, so the text carries
`3-M12 ... 3-12`; the check saw three holes of 12 against the model's six and called the
other three "not on the drawing".
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import _bare_callouts_of_stated_sizes, _holes_over_callout

_REAL = "LlE9 ON SS16 t =2 10 10 143 143 10 3-M12 160 306 3-12"


def _ir(n_holes: int, dia: float = 12.0):
    return parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 306.0, "height": 50.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [10 + 40 * i, 20], "diameter": dia}
            for i in range(n_holes)
        ],
        "dimensions": [], "clarify": [],
    }).ir


def test_the_real_sheet_text_states_six_holes_of_twelve() -> None:
    assert _bare_callouts_of_stated_sizes(_REAL, {12.0}) == {12.0: 3}
    assert _holes_over_callout(_ir(6), _REAL) == []


def test_a_genuine_overrun_is_still_reported() -> None:
    # three tapped holes stated, seven modelled: more than 3 + 3.
    assert _holes_over_callout(_ir(7), _REAL) == [(12.0, 6, 7)]
    # only the thread is stated: six modelled is an overrun of three, as before.
    assert _holes_over_callout(_ir(6), "3-M12") == [(12.0, 3, 6)]


def test_a_token_that_is_not_a_corroborated_size_is_not_a_hole() -> None:
    assert _bare_callouts_of_stated_sizes("date 2026-10-21 and 03-12 tel 03-1234", {12.0}) == {}
    assert _bare_callouts_of_stated_sizes("3-15", {12.0}) == {}          # 15 is not a stated size
    assert _bare_callouts_of_stated_sizes("3-12", set()) == {}           # nothing stated to corroborate


def test_a_proper_callout_is_not_counted_twice() -> None:
    assert _bare_callouts_of_stated_sizes("3-φ12", {12.0}) == {}
    assert _bare_callouts_of_stated_sizes("3-M12", {12.0}) == {}
