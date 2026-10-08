"""A round "boss" on a sheet body that rises no higher than the sheet is a hole through it.

MEASURED 2026-09-25 on 250-260625-969-BIN (manual upload). 120 x 70 plate, SS 2.3, with a
central `φ34.50` drawn as a double circle: a 3/4 socket passes through it in the side view,
crossed out, not supplied. The vision model returned the bore as

    {"kind": "feature", "feature_type": "boss", "center": [60, 35],
     "params": {"diameter": 34.5, "height": 2.3}}

-- a boss exactly as tall as the sheet. Nothing builds a semantic boss, and the CV pass then
replaced it with two "φ6" rings it found inside the circle: four φ6 holes, no bore. The
operator saw "two different holes instead of a ring".
"""
from __future__ import annotations

from factory_kernel.hole_normalize import feature_round_diameter, promote_flush_bosses_to_holes
from factory_kernel.standing_notes import standing_notes


def _plate(*features, gauge=2.3):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 120.0, "height": 70.0}],
        "features": list(features),
        "dimensions": [{"id": "d1", "type": "diameter", "value": 34.5, "target": "c1"}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": gauge, "op": "add"}],
        "metadata": {},
    }


def _boss(**over):
    f = {"kind": "feature", "id": "c1", "feature_type": "boss", "center": [60.0, 35.0],
         "params": {"diameter": 34.5, "height": 2.3}, "source": "vlm", "status": "proposed",
         "position_source": "vlm_proposed"}
    f.update(over)
    return f


def test_the_250_bin_bore_is_a_hole() -> None:
    out, promoted = promote_flush_bosses_to_holes(_plate(_boss()))
    assert out["features"] == [{"kind": "hole", "id": "c1", "center": [60.0, 35.0],
                                "diameter": 34.5, "position_source": "read"}]
    assert [p["id"] for p in promoted] == ["c1"]


def test_the_promotion_is_recorded() -> None:
    out, _ = promote_flush_bosses_to_holes(_plate(_boss()))
    rec = out["metadata"]["bosses_read_as_holes"]
    assert rec == [{"id": "c1", "diameter": 34.5, "center": [60.0, 35.0],
                    "boss_height": 2.3, "sheet": 2.3}]


def test_a_boss_that_stands_proud_keeps_its_reading() -> None:
    tall = _boss(params={"diameter": 34.5, "height": 10.0})
    out, promoted = promote_flush_bosses_to_holes(_plate(tall))
    assert promoted == []
    assert out["features"] == [tall]


def test_a_boss_of_no_stated_height_on_a_sheet_is_a_hole() -> None:
    out, promoted = promote_flush_bosses_to_holes(_plate(_boss(params={"diameter": 34.5})))
    assert [f["kind"] for f in out["features"]] == ["hole"]
    assert promoted[0]["boss_height"] is None


def test_an_off_centre_bore_keeps_the_models_placement_label() -> None:
    out, _ = promote_flush_bosses_to_holes(_plate(_boss(center=[30.0, 35.0],
                                                        params={"diameter": 20.0})))
    assert out["features"][0]["position_source"] == "vlm_proposed"


def test_a_boss_that_does_not_fit_inside_the_part_is_left_alone() -> None:
    """Wholly inside, or it is a separate body -- the rule its sibling for circles keeps."""
    edge = _boss(center=[110.0, 35.0])
    out, promoted = promote_flush_bosses_to_holes(_plate(edge))
    assert promoted == [] and out["features"] == [edge]


def test_a_boss_without_a_size_is_left_alone() -> None:
    bare = _boss(params={"height": 2.3})
    out, promoted = promote_flush_bosses_to_holes(_plate(bare))
    assert promoted == [] and out["features"] == [bare]


def test_other_semantic_features_are_untouched() -> None:
    slot = {"kind": "feature", "id": "s1", "feature_type": "slot", "center": [20.0, 20.0],
            "params": {"length": 16.0, "width": 6.0}}
    cbore = {"kind": "feature", "id": "cb1", "feature_type": "counterbore",
             "center": [90.0, 20.0], "params": {"thru_dia": 9.0, "cbore_dia": 14.0,
                                                "cbore_depth": 1.0}}
    out, promoted = promote_flush_bosses_to_holes(_plate(slot, cbore))
    assert promoted == [] and out["features"] == [slot, cbore]


def test_a_part_with_no_extruded_sheet_is_left_alone() -> None:
    ir = _plate(_boss())
    ir["ops"] = []
    out, promoted = promote_flush_bosses_to_holes(ir)
    assert promoted == [] and out is ir


def test_the_operator_is_told() -> None:
    out, _ = promote_flush_bosses_to_holes(_plate(_boss()))
    notes = {n["code"]: n for n in standing_notes(out)}
    assert "boss_read_as_hole" in notes
    assert "Ø34.5" in notes["boss_read_as_hole"]["message_en"]
    assert "2.3 mm" in notes["boss_read_as_hole"]["message_en"]


def test_the_note_goes_when_the_hole_does() -> None:
    out, _ = promote_flush_bosses_to_holes(_plate(_boss()))
    out["features"] = []
    assert "boss_read_as_hole" not in {n["code"] for n in standing_notes(out)}


def test_a_confirmation_answers_it() -> None:
    out, _ = promote_flush_bosses_to_holes(_plate(_boss()))
    out["metadata"]["operator_confirmed"] = True
    assert "boss_read_as_hole" not in {n["code"] for n in standing_notes(out)}


def test_a_round_size_is_read_wherever_it_is_stated() -> None:
    assert feature_round_diameter({"diameter": 6}) == 6.0
    assert feature_round_diameter({"params": {"diameter": 34.5}}) == 34.5
    assert feature_round_diameter({"params": {"radius": 5}}) == 10.0
    assert feature_round_diameter({"params": {"cbore_dia": 14, "thru_dia": 9}}) == 14.0
    assert feature_round_diameter({"params": {"length": 16, "width": 6}}) is None
