"""One hole off the plate does not re-lay the holes the sheet located.

Audit 2026-09-24, finding E5. `normalize_holes_in_plate` re-laid EVERY hole on the
midline whenever ANY one failed the containment test -- including read and chain-located
holes -- which is the swap `_repair_hole_count` refuses ("a row of guesses is not worth a
located hole"). The all-outside case it was written for (the model used drawing-space
coordinates) keeps its behaviour.
"""
from __future__ import annotations

from factory_kernel.hole_normalize import normalize_holes_in_plate


def _plate(holes):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125.0, "height": 40.0}],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }


def _hole(hid, x, y, src):
    return {"kind": "hole", "id": hid, "center": [x, y], "diameter": 6.0, "position_source": src}


def test_only_the_stray_hole_moves() -> None:
    located = [_hole(f"h{i}", 20.0 * i, 12.0, "read") for i in range(1, 5)]
    stray = _hole("h9", 60.0, 41.0, "vlm_proposed")
    out, notes = normalize_holes_in_plate(_plate([*located, stray]))
    by_id = {f["id"]: f for f in out["features"]}
    for h in located:
        assert by_id[h["id"]]["center"] == h["center"], h["id"]
        assert by_id[h["id"]]["position_source"] == "read"
    assert by_id["h9"]["position_source"] == "midline_default"
    assert out["metadata"]["hole_normalize"]["adjusted"] == 1


def test_a_located_hole_outside_is_left_for_verify() -> None:
    inside = _hole("h1", 20.0, 12.0, "read")
    outside = _hole("h2", 60.0, 41.0, "margin_pitch_chain")
    out, notes = normalize_holes_in_plate(_plate([inside, outside]))
    assert [f["center"] for f in out["features"]] == [[20.0, 12.0], [60.0, 41.0]]
    assert not any(n.get("code") == "hole_position_adjusted" for n in notes)


def test_every_hole_outside_is_still_re_laid() -> None:
    holes = [_hole(f"h{i}", 500.0 + 30 * i, 300.0, "read") for i in range(1, 4)]
    out, _ = normalize_holes_in_plate(_plate(holes))
    assert {f["position_source"] for f in out["features"]} == {"midline_default"}
    assert all(0 <= f["center"][0] <= 125 and 0 <= f["center"][1] <= 40 for f in out["features"])


def test_a_bend_repair_that_dropped_features_says_so() -> None:
    """E2's record, re-derived like every other one."""
    from factory_kernel.standing_notes import standing_notes

    ir = _plate([])
    ir["metadata"] = {"bend_repair_dropped_features": 3}
    assert [n["code"] for n in standing_notes(ir)] == ["bend_repair_dropped_features"]
