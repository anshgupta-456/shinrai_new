"""The sheet's printed gauge outranks a gauge the model guessed.

MEASURED 2026-10-21 on a customer sheet: the strip titled `SS4.5t` came back 9 mm thick --
the vision model's own `plate.t` -- with the printed 4.5 in the same text. The extrude clamp
only fired for absurd heights (a cube), so a height that was merely wrong stayed.
"""
from __future__ import annotations

from factory_kernel.merge import sanitize_plate_extrude

_TEXT = "SS4.5tレーザー=4枚  4-φ7"


def _strip(height: float, *, source: str = "vlm") -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 18.0, "height": 500.0}],
        "dimensions": [{"type": "linear", "id": "t", "value": height, "target": "plate.t", "source": source}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": height, "op": "add"}],
        "features": [], "metadata": {},
    }


def test_a_guessed_gauge_gives_way_to_the_printed_one() -> None:
    out = sanitize_plate_extrude(_strip(9.0), ocr_text=_TEXT)
    assert out["ops"][0]["height"] == 4.5
    t = next(d for d in out["dimensions"] if d["target"] == "plate.t")
    assert t["value"] == 4.5 and t["source"] == "ocr_callout"


def test_a_matching_gauge_is_left_alone() -> None:
    out = sanitize_plate_extrude(_strip(4.5), ocr_text=_TEXT)
    assert out["ops"][0]["height"] == 4.5
    assert next(d for d in out["dimensions"] if d["target"] == "plate.t")["source"] == "vlm"


def test_an_operators_thickness_is_never_overridden() -> None:
    out = sanitize_plate_extrude(_strip(9.0, source="operator"), ocr_text=_TEXT)
    assert out["ops"][0]["height"] == 9.0


def test_several_bodies_keep_their_own_gauges() -> None:
    ir = _strip(9.0)
    ir["entities"].append({"kind": "rect", "id": "rib", "corner": [40, 0], "width": 10.0, "height": 10.0})
    ir["ops"].append({"kind": "extrude", "profile": "rib", "height": 20.0, "op": "add"})
    out = sanitize_plate_extrude(ir, ocr_text=_TEXT)
    assert [o["height"] for o in out["ops"]] == [9.0, 20.0]


def test_no_printed_gauge_changes_nothing() -> None:
    out = sanitize_plate_extrude(_strip(9.0), ocr_text="4-φ7")
    assert out["ops"][0]["height"] == 9.0


def test_a_sheet_that_titles_each_part_with_its_own_gauge_decides_none_of_them() -> None:
    # Read alone, a part gets the whole sheet's notes: the FIRST gauge must not become its gauge.
    notes = "SS4.5tレーザー=4枚  SS2.3tレーザー=4枚  SS2.3t曲げ=2枚"
    out = sanitize_plate_extrude(_strip(9.0), ocr_text=notes)
    assert out["ops"][0]["height"] == 9.0, "ambiguous gauges must not override anything"


def test_the_same_gauge_stated_twice_is_still_one_gauge() -> None:
    out = sanitize_plate_extrude(_strip(9.0), ocr_text="SS4.5tレーザー=4枚  SS4.5t曲げ=2枚")
    assert out["ops"][0]["height"] == 4.5


def test_a_garbled_title_still_counts_as_a_second_gauge() -> None:
    # OCR turned the `t` of the first title into `セ`: two gauges are still stated.
    notes = "SS4,5セレーザー＝4枚  SS2.3tレーザー=4枚"
    out = sanitize_plate_extrude(_strip(9.0), ocr_text=notes)
    assert out["ops"][0]["height"] == 9.0
