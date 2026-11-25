"""A bent plate whose flange is a number in another view is built from one small look.

MEASURED 2026-10-21 on a customer sheet: a a plate with a flange along one edge came
back FLAT with `bend_geometry`, because the flange is printed in the side view and the sidecar OCR
carried one dimension. The look answers one number and one choice; the kernel validates them
against the plate and builds the bracket. A look that fails, or that the plate cannot accept,
leaves the flat plate exactly as it was.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bend_look as BL  # noqa: E402
import factory_pipeline as FP  # noqa: E402

_BENT_WORDS = "SS2.3t レーザー曲げ=2枚"


def _flat(w: float = 300.0, h: float = 200.0, t: float = 3.0) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
        "features": [], "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "plate.h", "source": "vlm"},
        ], "clarify": [], "metadata": {},
    }


@pytest.fixture()
def page(tmp_path):
    out = tmp_path / "p.png"
    cv2.imwrite(str(out), np.full((200, 300), 255, dtype=np.uint8))
    return out


def _fake_look(monkeypatch, answer, calls: list | None = None):
    async def ask(png):
        if calls is not None:
            calls.append(png)
        return answer

    monkeypatch.setattr(BL, "ask_bend_structure", ask)


def _run(coro):
    return asyncio.run(coro)


# ---- the answer, cleaned --------------------------------------------------------------------

def test_an_answer_in_the_older_one_flange_shape_still_becomes_plain_facts() -> None:
    got = BL.clean_answer({"is_formed": True, "flange_height_mm": 25, "flange_runs_along": "horizontal_edge",
                           "bend_angle_deg": None})
    assert (got["flange_height"], got["runs_along"], got["angle_deg"]) == (25.0, "horizontal_edge", 90.0)
    assert got["flanges"] == [{"edge": "bottom", "height": 25.0, "angle_deg": 90.0, "side": "up"}]


def _ans(*flanges, relation="unknown") -> dict:
    return {"is_formed": True, "flanges_bend": relation, "flanges": [
        {"edge": e, "height_mm": h, "bent": b, "angle_deg": a} for e, h, b, a in flanges]}


def test_two_flanges_said_to_go_opposite_ways_are_a_z() -> None:
    got = BL.clean_answer(_ans(("bottom", 30, "unknown", None), ("top", 30, "unknown", None),
                               relation="opposite_sides"))
    assert [f["side"] for f in got["flanges"]] == ["up", "down"]
    assert got["direction_assumed"] is True            # the FIRST one's way was not seen: said so


def test_a_direction_the_model_saw_wins_over_the_relation() -> None:
    got = BL.clean_answer(_ans(("left", 40, "away_from_viewer", None), ("right", 40, "unknown", None),
                               relation="same_side"))
    assert [f["side"] for f in got["flanges"]] == ["down", "down"] and got["direction_assumed"] is False


def test_the_printed_angle_is_the_included_angle_and_becomes_the_bend_from_flat() -> None:
    got = BL.clean_answer(_ans(("bottom", 30, "toward_viewer", 135)))
    assert got["flanges"][0]["angle_deg"] == 45.0
    assert BL.clean_answer(_ans(("bottom", 30, "toward_viewer", 90)))["flanges"][0]["angle_deg"] == 90.0


@pytest.mark.parametrize("answer", [
    {"is_formed": True, "flanges": [], "flanges_bend": "unknown"},
    _ans(("bottom", None, "unknown", None)),
    _ans(("diagonal", 30, "unknown", None)),
    _ans(("bottom", -4, "unknown", None)),
    {"is_formed": False, "flanges": [{"edge": "bottom", "height_mm": 30, "bent": "unknown", "angle_deg": None}]},
])
def test_a_flange_list_that_describes_no_usable_flange_is_nothing(answer) -> None:
    assert BL.clean_answer(answer) is None


def test_the_same_edge_twice_is_one_flange() -> None:
    got = BL.clean_answer(_ans(("bottom", 30, "unknown", None), ("bottom", 50, "unknown", None)))
    assert len(got["flanges"]) == 1 and got["flanges"][0]["height"] == 30.0


@pytest.mark.parametrize("answer", [
    None, "x", {}, {"is_formed": False, "flange_height_mm": 25, "flange_runs_along": "horizontal_edge"},
    {"is_formed": True, "flange_height_mm": None, "flange_runs_along": "horizontal_edge"},
    {"is_formed": True, "flange_height_mm": 0, "flange_runs_along": "horizontal_edge"},
    {"is_formed": True, "flange_height_mm": -3, "flange_runs_along": "horizontal_edge"},
    {"is_formed": True, "flange_height_mm": "tall", "flange_runs_along": "horizontal_edge"},
    {"is_formed": True, "flange_height_mm": 25, "flange_runs_along": "unknown"},
])
def test_an_answer_that_describes_no_usable_bend_is_nothing(answer) -> None:
    assert BL.clean_answer(answer) is None


def test_the_schema_cannot_answer_an_edge_we_do_not_know() -> None:
    item = BL._SCHEMA["properties"]["flanges"]["items"]["properties"]
    assert item["edge"]["enum"] == ["top", "bottom", "left", "right"]
    assert BL._SCHEMA["properties"]["flanges"]["maxItems"] == 4


def test_the_question_names_no_shape_family_as_an_answer() -> None:
    """Asked for flanges, not for 'is it an L': the kernel builds whatever they make."""
    props = BL._SCHEMA["properties"]
    assert set(props) == {"is_formed", "flanges", "flanges_bend"}
    assert "flange_runs_along" not in props


# ---- the hook builds whatever section the flanges make --------------------------------------------

def test_two_flanges_bent_the_same_way_become_a_channel(monkeypatch, page) -> None:
    _fake_look(monkeypatch, BL.clean_answer(_ans(("bottom", 25, "toward_viewer", None),
                                                 ("top", 25, "toward_viewer", None))))
    plate = _flat()
    plate["features"] = [{"kind": "hole", "id": "h1", "center": [150.0, 100.0], "diameter": 8.0}]
    out = _run(FP._bend_from_look(plate, page=page, text="SS2.3t コの字曲げ"))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["legs"] == [25.0, 200.0, 25.0] and bend["turns_deg"] == [90.0, 90.0]
    (hole,) = out["side_cuts"]
    assert hole["center"] == [100.0, 150.0]               # through the web, where the plan shows it


def test_two_flanges_bent_opposite_ways_become_a_z(monkeypatch, page) -> None:
    _fake_look(monkeypatch, BL.clean_answer(_ans(("left", 40, "toward_viewer", None),
                                                 ("right", 40, "away_from_viewer", None))))
    out = _run(FP._bend_from_look(_flat(), page=page, text="t3.0 Z曲げ"))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["legs"] == [40.0, 300.0, 40.0] and bend["turns_deg"] == [90.0, -90.0]
    assert bend["length"] == 200.0


# ---- the hook ------------------------------------------------------------------------------

def test_a_flat_plate_with_a_bend_word_and_a_readable_flange_becomes_a_bracket(monkeypatch, page) -> None:
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0})
    out = _run(FP._bend_from_look(_flat(), page=page, text=_BENT_WORDS))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert (bend["leg_a"], bend["leg_b"], bend["length"]) == (200.0, 25.0, 300.0)
    assert out["metadata"]["bend_read_by_model"]["flange"] == 25.0


def test_no_bend_word_means_the_model_is_not_even_asked(monkeypatch, page) -> None:
    calls: list = []
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}, calls)
    assert _run(FP._bend_from_look(_flat(), page=page, text="SS2.3t 4pcs 4-φ7")) is None
    assert calls == []


def test_a_look_that_answers_nothing_leaves_the_plate_flat(monkeypatch, page) -> None:
    _fake_look(monkeypatch, None)
    assert _run(FP._bend_from_look(_flat(), page=page, text=_BENT_WORDS)) is None


def test_a_flange_this_plate_cannot_have_leaves_it_flat(monkeypatch, page) -> None:
    _fake_look(monkeypatch, {"flange_height": 190.0, "runs_along": "horizontal_edge", "angle_deg": 90.0})
    assert _run(FP._bend_from_look(_flat(), page=page, text=_BENT_WORDS)) is None


def test_only_a_flat_plate_is_asked_about(monkeypatch, page) -> None:
    calls: list = []
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}, calls)
    two = _flat()
    two["entities"].append({"kind": "rect", "id": "b", "corner": [400, 0], "width": 10.0, "height": 10.0})
    assert _run(FP._bend_from_look(two, page=page, text=_BENT_WORDS)) is None
    assert calls == []


def test_the_switch_turns_it_off(monkeypatch, page) -> None:
    monkeypatch.setenv("FACTORY_BEND_LOOK", "0")
    calls: list = []
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}, calls)
    assert _run(FP._bend_from_look(_flat(), page=page, text=_BENT_WORDS)) is None
    assert calls == []


# ---- the funnel a single part's result passes through ------------------------------------------

def _result(ir_dict: dict):
    from factory_kernel.ir import parse_sketch_ir

    return parse_sketch_ir(ir_dict)


def test_a_finished_single_part_result_is_rebuilt_as_a_bracket(monkeypatch, page) -> None:
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0})
    flat = _flat()
    flat["metadata"] = {"ocr_text": _BENT_WORDS}
    out = _run(FP._bend_result(_result(flat), page=page))
    assert any(o.kind == "sheet_bend" for o in out.ir.ops)


def test_a_joined_document_is_not_touched_by_the_wrapper_funnel(monkeypatch, page) -> None:
    calls: list = []
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}, calls)
    flat = _flat()
    flat["metadata"] = {"ocr_text": _BENT_WORDS, "keep_all_bodies": True}
    res = _result(flat)
    assert _run(FP._bend_result(res, page=page)) is res and calls == []


def test_a_failing_funnel_returns_the_result_it_was_given(monkeypatch, page) -> None:
    async def boom(png):
        raise RuntimeError("model down")

    monkeypatch.setattr(BL, "ask_bend_structure", boom)
    flat = _flat()
    flat["metadata"] = {"ocr_text": _BENT_WORDS}
    res = _result(flat)
    assert _run(FP._bend_result(res, page=page)) is res


def test_a_result_with_review_questions_still_gets_its_bracket(monkeypatch, page) -> None:
    # A result that carries a hard question is not `ok` -- and neither is the one it replaces.
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0})
    flat = _flat()
    flat["metadata"] = {"ocr_text": _BENT_WORDS}
    flat["clarify"] = [{"code": "multi_part_drawing", "message_en": "x", "message_ja": "y"}]
    res = _result(flat)
    assert not res.ok, "the premise: this result is not ok"
    out = _run(FP._bend_result(res, page=page))
    assert any(o.kind == "sheet_bend" for o in out.ir.ops)


# ---- a sheet that names a form the words could not build ------------------------------------------

def _text_l_for_a_named_z() -> dict:
    from factory_kernel.cad_j_repair import _repair_bend_to_l_profile

    flat = _flat()
    flat["features"] = [{"kind": "hole", "id": "h1", "center": [150.0, 100.0], "diameter": 8.0}]
    out = _repair_bend_to_l_profile(flat, "t3.0 Z曲げ\nOverall Length: 300 mm\nOverall Height: 120 mm\n")
    if out is None:
        pytest.skip("the L repair did not fire on this fixture")
    out.setdefault("metadata", {})["ocr_text"] = "t3.0 Z曲げ"
    return out


def test_an_l_the_words_built_for_a_named_z_becomes_the_z_the_look_sees(monkeypatch, page) -> None:
    _fake_look(monkeypatch, BL.clean_answer(_ans(("bottom", 30, "toward_viewer", None),
                                                 ("top", 30, "away_from_viewer", None))))
    text_l = _text_l_for_a_named_z()
    out = _run(FP._bend_from_look(text_l, page=page, text="t3.0 Z曲げ"))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["turns_deg"] == [90.0, -90.0] and bend["legs"] == [30.0, 200.0, 30.0]
    meta = out["metadata"]
    assert "bend_form_mismatch" not in meta and "flat_before_bend_repair" not in meta
    assert meta["bend_form_from_look"].replace(" ", "") == "Z曲げ"
    assert [c["id"] for c in out["side_cuts"]] == ["h1"]          # the plan's hole survived both rebuilds


def test_a_look_that_sees_one_flange_leaves_the_words_l_alone(monkeypatch, page) -> None:
    _fake_look(monkeypatch, BL.clean_answer(_ans(("bottom", 30, "toward_viewer", None))))
    assert _run(FP._bend_from_look(_text_l_for_a_named_z(), page=page, text="t3.0 Z曲げ")) is None


def test_an_l_with_no_named_form_is_not_asked_about(monkeypatch, page) -> None:
    calls: list = []
    _fake_look(monkeypatch, {"flange_height": 25.0, "runs_along": "horizontal_edge", "angle_deg": 90.0}, calls)
    from factory_kernel.bend_build import build_flange_bend_ir

    bracket = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    assert _run(FP._bend_from_look(bracket, page=page, text=_BENT_WORDS)) is None
    assert calls == []


# ---- more than one flange needs the sheet's own words ------------------------------------------------
# MEASURED 2026-11-24 on the live box, sheet 7013-DUY (two strips and a bracket): asked for every
# flange, the model listed the bracket's ONE 25 mm flange twice -- top bent down, bottom bent up --
# once per view it appears in, and the bracket was built as a Z. The words on that sheet name a
# bend, not a Z or a channel.

def test_two_flanges_on_a_sheet_whose_words_name_no_multi_bend_form_are_one_flange() -> None:
    two = [{"edge": "top", "height": 25.0, "angle_deg": 90.0, "side": "down"},
           {"edge": "bottom", "height": 25.0, "angle_deg": 90.0, "side": "up"}]
    kept, note = BL.corroborated_flanges(two, "SS2.3t レーザー曲げ=2枚 R20 R10")
    assert kept == [two[1]]                      # the bottom one: the frame the bracket details read
    assert note == {"flanges_seen": 2, "kept": 1, "why": "no multi-bend form named on the sheet"}


@pytest.mark.parametrize("words", ["t3.2 Z曲げ", "t2.3 U曲げ", "コの字 曲げ", "ハット曲げ", "Z-bend", "channel bend"])
def test_a_sheet_that_names_the_form_keeps_every_flange(words) -> None:
    two = [{"edge": "bottom", "height": 30.0, "angle_deg": 90.0, "side": "down"},
           {"edge": "top", "height": 30.0, "angle_deg": 90.0, "side": "up"}]
    kept, note = BL.corroborated_flanges(two, words)
    assert kept == two and note is None


def test_one_flange_needs_no_corroboration() -> None:
    one = [{"edge": "left", "height": 30.0, "angle_deg": 90.0, "side": "up"}]
    assert BL.corroborated_flanges(one, "曲げ") == (one, None)


def test_the_hook_builds_the_l_not_a_z_when_the_words_name_no_z(monkeypatch, page) -> None:
    _fake_look(monkeypatch, BL.clean_answer(_ans(("top", 25, "away_from_viewer", None),
                                                 ("bottom", 25, "toward_viewer", None))))
    out = _run(FP._bend_from_look(_flat(), page=page, text=_BENT_WORDS))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["legs"] == [25.0, 200.0] and bend["turns_deg"] == [90.0]
    assert out["metadata"]["bend_read_by_model"]["flanges_reduced"]["flanges_seen"] == 2
