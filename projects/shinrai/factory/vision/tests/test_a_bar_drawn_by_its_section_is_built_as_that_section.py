"""A bent bar drawn by its cross-section is built as that section, run along its length.

MEASURED 2026-11-24 on 452-260702-100-KS-452 (live box): page 3 draws `t3.2 L曲げ` as a small L
outline (70 x 66.5) with `ℓ=2582`. The OCR garbled both (`一曲げ`, `と：2S＃2`) and the reader built the
outline as a FLAT 66.5 x 70 plate 3.2 thick. The flange look never fires there: the page has no plan
view, only the section. Asked about the section, the vision model answered every field right on page 3;
on page 2, where a tiny Z sketch shares the page with an L bracket, it called the section an "L" while
listing three legs -- so an answer is built only when it agrees with itself.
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
from factory_kernel.bend_build import form_bar_from_section  # noqa: E402

#: What the model answered on KS-452 page 3 (live, 2026-11-24).
PAGE3 = {"is_formed_bar": True, "looks_like": "L", "thickness_mm": 3.2, "length_mm": 2582,
         "length_chain_mm": [], "legs": [{"length_mm": 70, "runs": "down"},
                                         {"length_mm": 66.5, "runs": "right"}]}
#: ...and on page 2: an "L" with three legs, walking down / right / up (a channel).
PAGE2 = {"is_formed_bar": True, "looks_like": "L", "thickness_mm": 3.2, "length_mm": None,
         "length_chain_mm": [25, 49, 160, 49, 650, 49, 160, 49, 650, 49, 160, 49, 200, 49, 160, 49, 25],
         "legs": [{"length_mm": 125, "runs": "down"}, {"length_mm": 69.7, "runs": "right"},
                  {"length_mm": 128.2, "runs": "up"}]}


def _z(**over) -> dict:
    out = {"is_formed_bar": True, "looks_like": "Z", "thickness_mm": 3.2, "length_mm": None,
           "length_chain_mm": [25, 49, 160, 49, 650, 49, 160, 49, 650, 49, 160, 49, 200, 49, 160, 49, 25],
           "legs": [{"length_mm": 128.2, "runs": "down"}, {"length_mm": 69.7, "runs": "left"},
                    {"length_mm": 70, "runs": "down"}]}
    out.update(over)
    return out


# ---- the answer, cleaned ------------------------------------------------------------------------

def test_the_page3_answer_is_an_l_run_2582_long() -> None:
    got = BL.clean_section(PAGE3)
    assert got["legs"] == [70.0, 66.5] and got["turns_deg"] == [90.0]
    assert got["start_deg"] == -90.0 and got["length"] == 2582.0 and got["thickness"] == 3.2
    assert got["length_from"] == "printed"


def test_an_answer_that_contradicts_itself_builds_nothing() -> None:
    assert BL.clean_section(PAGE2) is None          # "L", yet three legs turning the same way


def test_a_z_turns_one_way_then_the_other_and_takes_its_length_from_the_chain() -> None:
    got = BL.clean_section(_z())
    assert got["turns_deg"] == [-90.0, 90.0] and got["legs"] == [128.2, 69.7, 70.0]
    assert got["length"] == 2582.0 and got["length_from"] == "chain"


def test_a_z_that_walks_like_a_channel_is_refused() -> None:
    walks_u = _z(legs=[{"length_mm": 128.2, "runs": "down"}, {"length_mm": 69.7, "runs": "right"},
                       {"length_mm": 70, "runs": "up"}])
    assert BL.clean_section(walks_u) is None


def test_a_short_chain_does_not_override_a_printed_length() -> None:
    # page 3's hole chain `31 420 '' '' '' '' '' 31` read with its ditto marks dropped
    got = BL.clean_section({**PAGE3, "length_chain_mm": [31, 420, 31]})
    assert got["length"] == 2582.0 and got["length_from"] == "printed"


def test_a_long_chain_wins_over_a_printed_number_it_disagrees_with() -> None:
    got = BL.clean_section(_z(length_mm=1650))
    assert got["length"] == 2582.0 and got["length_from"] == "chain"


@pytest.mark.parametrize("bad", [
    {**PAGE3, "is_formed_bar": False},
    {**PAGE3, "length_mm": None, "length_chain_mm": []},              # no length at all
    {**PAGE3, "legs": [{"length_mm": 70, "runs": "down"}]},           # one leg is not a section
    {**PAGE3, "legs": [{"length_mm": 70, "runs": "down"}, {"length_mm": 66.5, "runs": "down"}]},  # no turn
    {**PAGE3, "legs": [{"length_mm": None, "runs": "down"}, {"length_mm": 66.5, "runs": "right"}]},
    {**PAGE3, "thickness_mm": None},
    "nonsense", None,
])
def test_answers_that_describe_no_buildable_bar_are_nothing(bad) -> None:
    assert BL.clean_section(bad) is None


def test_other_looks_like_trusts_the_walk() -> None:
    got = BL.clean_section({**PAGE3, "looks_like": "other"})
    assert got is not None and got["turns_deg"] == [90.0]


# ---- the kernel builds it ------------------------------------------------------------------------

def _drawn_as_a_plate() -> dict:
    """What the reader made of KS-452 page 3: the section outline as a flat plate, plus a cut-out."""
    return {
        "units": "mm", "view": "front",
        "entities": [
            {"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True, "segments": [
                {"kind": "line", "to": [66.5, 0.0]}, {"kind": "line", "to": [66.5, 70.0]},
                {"kind": "line", "to": [0.0, 70.0]}]},
            {"kind": "rect", "id": "cutout", "corner": [13.0, 53.5], "width": 40.5, "height": 13.0},
        ],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 3.2, "op": "add"}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {"ocr_text": "も32 一曲げ", "keep": 1},
    }


def test_the_bar_is_its_section_extruded_along_its_length() -> None:
    from factory_kernel.ir import parse_sketch_ir

    out = form_bar_from_section(_drawn_as_a_plate(), BL.clean_section(PAGE3))
    assert out is not None and parse_sketch_ir(out).ok
    (poly,) = out["entities"]
    xs, ys = [p[0] for p in poly["points"]], [p[1] for p in poly["points"]]
    assert (max(xs) - min(xs), max(ys) - min(ys)) == (66.5, 70.0)
    ext, bend = out["ops"]
    assert ext["height"] == 2582.0 and bend["legs"] == [70.0, 66.5] and bend["thickness"] == 3.2
    meta = out["metadata"]
    assert meta["keep"] == 1 and meta["section_read_by_model"]["length_from"] == "printed"
    assert meta["section_read_by_model"]["replaced_entities"] == 2


@pytest.mark.parametrize("length", [10.0, 1e6])
def test_a_bar_shorter_than_its_section_or_absurdly_long_is_refused(length) -> None:
    facts = {**BL.clean_section(PAGE3), "length": length}
    assert form_bar_from_section(_drawn_as_a_plate(), facts) is None


def test_the_operator_is_told_the_section_was_read_by_the_model() -> None:
    from factory_kernel.standing_notes import standing_notes

    out = form_bar_from_section(_drawn_as_a_plate(), BL.clean_section(PAGE3))
    msg = {n["code"]: n for n in standing_notes(out)}["section_read_by_model_note"]["message_en"]
    assert "70" in msg and "66.5" in msg and "2582" in msg


# ---- the hook ------------------------------------------------------------------------------------

@pytest.fixture()
def page(tmp_path):
    out = tmp_path / "p.png"
    cv2.imwrite(str(out), np.full((200, 300), 255, dtype=np.uint8))
    return out


def _fake(monkeypatch, answer, calls=None):
    async def ask(png):
        if calls is not None:
            calls.append(png)
        return answer

    monkeypatch.setattr(BL, "ask_section", ask)
    monkeypatch.setattr(BL, "ask_bend_structure", ask_none)
    monkeypatch.setattr(BL, "ask_bar_holes_answer", ask_no_holes)


async def ask_none(png):
    return None


async def ask_no_holes(png, facts):
    return None


def test_a_page_read_as_a_plate_whose_words_name_a_bend_is_rebuilt_as_its_bar(monkeypatch, page) -> None:
    _fake(monkeypatch, BL.clean_section(PAGE3))
    out = asyncio.run(FP._bend_from_look(_drawn_as_a_plate(), page=page, text="も32 一曲げ"))
    assert out is not None
    assert next(o for o in out["ops"] if o["kind"] == "extrude")["height"] == 2582.0


def test_no_bend_word_means_no_section_question(monkeypatch, page) -> None:
    calls: list = []
    _fake(monkeypatch, BL.clean_section(PAGE3), calls)
    assert asyncio.run(FP._bend_from_look(_drawn_as_a_plate(), page=page, text="SS400 4-φ13")) is None
    assert calls == []


def test_a_part_that_is_already_formed_is_not_asked_again(monkeypatch, page) -> None:
    calls: list = []
    _fake(monkeypatch, BL.clean_section(PAGE3), calls)
    built = form_bar_from_section(_drawn_as_a_plate(), BL.clean_section(PAGE3))
    assert asyncio.run(FP._bend_from_look(built, page=page, text="一曲げ")) is None
    assert calls == []


def test_the_switch_turns_the_section_question_off(monkeypatch, page) -> None:
    monkeypatch.setenv("FACTORY_SECTION_LOOK", "0")
    calls: list = []
    _fake(monkeypatch, BL.clean_section(PAGE3), calls)
    assert asyncio.run(FP._bend_from_look(_drawn_as_a_plate(), page=page, text="一曲げ")) is None
    assert calls == []


# ---- the bend gate hears every reading of the page ----------------------------------------------------
# MEASURED 2026-11-24 on KS-452 page 3 (live): the page's OWN OCR read `一曲げ`; the parent document's
# OCR slice of that page did not, and the child loop gave the bend hook only the slice -- so the section
# question was never asked and the L bar stayed a flat plate.

def test_the_bend_gate_text_includes_the_pages_own_reading() -> None:
    ir_d = {"metadata": {"ocr_text": "も32 一曲げ（ミザキラ"}}
    text = FP._bend_gate_text("", "70 と：2S＃2 66,", ir_d)
    assert "曲げ" in text and "70" in text


def test_the_bend_gate_text_does_not_repeat_a_reading_it_already_has() -> None:
    same = "t3.2 L曲げ"
    assert FP._bend_gate_text(same, same, {"metadata": {"ocr_text": same}}).count("曲げ") == 1


# ---- the holes along the bar ---------------------------------------------------------------------------
# MEASURED 2026-11-25 on KS-452 page 3 (live, twice, same answer): 5φ, 7 holes, on the 66.5 face, 53.5 from
# the bend and 13 from the free edge -- all as drawn -- and the chain `31 420 '' '' '' '' '' 31` read with
# ONE 420 missing. The count and the bar's length decide the chain; nothing else is guessed.

HOLES3 = {"has_holes": True, "hole_diameter_mm": 5, "hole_count": 7, "face_width_mm": 66.5,
          "to_bend_edge_mm": 53.5, "to_free_edge_mm": 13,
          "positions_chain_mm": [31, 420, 420, 420, 420, 420, 31]}
L_BAR = BL.clean_section(PAGE3)


def test_the_page3_holes_are_seven_on_the_665_leg_53_5_from_the_bend() -> None:
    got = BL.clean_bar_holes(HOLES3, L_BAR)
    assert got["leg"] == 1 and got["a"] == 53.5 and got["diameter"] == 5.0
    assert got["z"] == [31.0, 451.0, 871.0, 1291.0, 1711.0, 2131.0, 2551.0]
    assert got["chain_from"] == "margin_pitch"


def test_a_full_chain_that_adds_up_to_the_bar_is_used_as_printed() -> None:
    got = BL.clean_bar_holes({**HOLES3, "positions_chain_mm": [31] + [420] * 6 + [31]}, L_BAR)
    assert got["z"][-1] == 2551.0 and len(got["z"]) == 7 and got["chain_from"] == "chain"


@pytest.mark.parametrize("bad", [
    {**HOLES3, "hole_count": 6},                                    # the count the chain cannot make
    {**HOLES3, "positions_chain_mm": [31, 400, 420, 31]},           # neither adds up nor a pattern
    {**HOLES3, "face_width_mm": 50.0},                              # on no leg of this section
    {**HOLES3, "to_bend_edge_mm": 40.0},                            # 40 + 13 is not the face
    {**HOLES3, "hole_diameter_mm": None},
    {**HOLES3, "has_holes": False},
    "nonsense",
])
def test_holes_that_do_not_add_up_are_not_placed(bad) -> None:
    assert BL.clean_bar_holes(bad, L_BAR) is None


def test_a_chain_that_adds_up_but_makes_a_different_count_places_nothing() -> None:
    full = [31] + [420] * 6 + [31]                       # 7 holes' worth, summing to the bar
    assert BL.clean_bar_holes({**HOLES3, "positions_chain_mm": full, "hole_count": 6}, L_BAR) is None


def test_on_the_first_leg_the_free_edge_is_where_the_walk_starts() -> None:
    got = BL.clean_bar_holes({**HOLES3, "face_width_mm": 70.0, "to_bend_edge_mm": 57.0,
                              "to_free_edge_mm": 13.0}, L_BAR)
    assert got["leg"] == 0 and got["a"] == 13.0


def test_the_bar_carries_its_holes_through_the_leg_they_are_on() -> None:
    from factory_kernel.ir import parse_sketch_ir

    out = form_bar_from_section(_drawn_as_a_plate(), L_BAR, holes=BL.clean_bar_holes(HOLES3, L_BAR))
    assert parse_sketch_ir(out).ok
    cuts = out["side_cuts"]
    assert len(cuts) == 7 and {c["plane"] for c in cuts} == {"xz"} and {c["diameter"] for c in cuts} == {5.0}
    assert [c["center"] for c in cuts][0] == [53.5, 31.0] and cuts[-1]["center"] == [53.5, 2551.0]
    assert out["metadata"]["section_read_by_model"]["holes_placed"] == 7


def test_holes_that_would_cut_the_bend_are_left_out_and_said_so() -> None:
    holes = {**BL.clean_bar_holes(HOLES3, L_BAR), "a": 3.0}
    out = form_bar_from_section(_drawn_as_a_plate(), L_BAR, holes=holes)
    assert out is not None and out["side_cuts"] == []
    assert out["metadata"]["section_read_by_model"]["holes_refused"] == "a hole would cut a bend or leave the leg"


def test_the_hook_asks_for_the_holes_and_builds_them(monkeypatch, page) -> None:
    _fake(monkeypatch, BL.clean_section(PAGE3))

    async def holes(png, facts):
        return HOLES3

    monkeypatch.setattr(BL, "ask_bar_holes_answer", holes)
    out = asyncio.run(FP._bend_from_look(_drawn_as_a_plate(), page=page, text="も32 一曲げ"))
    assert out is not None and len(out["side_cuts"]) == 7


# ---- the Z bar of KS-452 page 2 -----------------------------------------------------------------------
# MEASURED 2026-11-25 (live box): page 2 draws an L bracket x4 ABOVE the Z bar x1. Asked for "the longest
# bar" the model mixed the two; asked to LIST every bent part, it separated them and called the second a
# "Z" with a consistent walk -- but gave its lower leg 125 (the upper leg's other face), and, asked for the
# section's numbers in page order, read the lower `70` as `170`. Both faces are dimensioned, so the two
# columns must agree: each row differs by the thickness and both add up to the same height.

PAGE2_BARS = {"bars": [
    {"looks_like": "L", "quantity": 4, "page_band": "top", "thickness_mm": 2.3, "length_mm": None,
     "length_chain_mm": [], "legs": [{"length_mm": 50.3, "runs": "right"}, {"length_mm": 50, "runs": "down"}]},
    {"looks_like": "Z", "quantity": 1, "page_band": "bottom", "thickness_mm": 3.2, "length_mm": None,
     "length_chain_mm": [25, 49, 160, 49, 650, 49, 160, 49, 650, 49, 160, 49, 200, 49, 160, 49, 25],
     "legs": [{"length_mm": 125, "runs": "up"}, {"length_mm": 69.7, "runs": "right"},
              {"length_mm": 128.2, "runs": "up"}]},
]}
#: The numbers it listed around the Z's section, top to bottom (the `70` read as `170`).
PAGE2_NUMBERS = {"numbers": [
    {"value": 125, "side": "left", "measures": "vertical"},
    {"value": 170, "side": "left", "measures": "vertical"},
    {"value": 69.7, "side": "left", "measures": "horizontal"},
    {"value": 128.2, "side": "right", "measures": "vertical"},
    {"value": 66.8, "side": "right", "measures": "vertical"},
]}


def test_listing_the_bars_keeps_the_z_apart_from_the_bracket_above_it() -> None:
    bars = BL.clean_bars(PAGE2_BARS)
    assert [b["looks_like"] for b in bars] == ["Z"]          # the bracket has no length: not a bar
    z = BL.choose_bar(bars)
    assert z["turns_deg"] == [-90.0, 90.0] and z["length"] == 2582.0 and z["thickness"] == 3.2


def test_of_two_real_bars_the_longest_is_the_part() -> None:
    short_first = {"looks_like": "L", "quantity": 2, "page_band": "top", "thickness_mm": 3.2,
                   "length_mm": 600, "length_chain_mm": [],
                   "legs": [{"length_mm": 40, "runs": "down"}, {"length_mm": 40, "runs": "right"}]}
    bars = BL.clean_bars({"bars": [short_first, PAGE2_BARS["bars"][1]]})
    assert [b["length"] for b in bars] == [600.0, 2582.0]
    assert BL.choose_bar(bars)["looks_like"] == "Z"


def test_two_parallel_legs_one_thickness_apart_are_one_leg_read_twice() -> None:
    assert BL.parallel_duplicate(BL.choose_bar(BL.clean_bars(PAGE2_BARS)))
    assert not BL.parallel_duplicate(BL.clean_section(PAGE3))


def test_the_two_faces_correct_the_misread_and_give_the_outside_legs() -> None:
    z = BL.choose_bar(BL.clean_bars(PAGE2_BARS))
    fixed = BL.reconcile_two_sided(PAGE2_NUMBERS, z, face_total=195.0)
    # walking up from the lower free end: lower leg 70, web 69.7, upper leg 128.2 (outside extents)
    assert fixed["legs"] == [70.0, 69.7, 128.2] and fixed["legs_from"] == "two_sided"
    assert fixed["turns_deg"] == z["turns_deg"] and fixed["length"] == 2582.0


def test_the_same_answer_read_cleanly_reconciles_the_same_way() -> None:
    clean = {"numbers": [dict(n, value=70) if n["value"] == 170 else n for n in PAGE2_NUMBERS["numbers"]]}
    fixed = BL.reconcile_two_sided(clean, BL.choose_bar(BL.clean_bars(PAGE2_BARS)))
    assert fixed["legs"] == [70.0, 69.7, 128.2]            # no misread: no face total needed


def test_a_misread_is_corrected_only_when_the_face_view_says_which() -> None:
    z = BL.choose_bar(BL.clean_bars(PAGE2_BARS))
    # 170 -> 70 (left) and 66.8 -> 166.8 (right) BOTH make the columns agree; only the face view's own
    # height chain (20 + 49 + 56 + 70 = 195, read on the live box) tells them apart.
    assert BL.reconcile_two_sided(PAGE2_NUMBERS, z) is None
    assert BL.reconcile_two_sided(PAGE2_NUMBERS, z, face_total=295.0)["legs"] == [170.0, 69.7, 128.2]
    assert BL.reconcile_two_sided(PAGE2_NUMBERS, z, face_total=250.0) is None


def test_the_ocr_that_lost_the_dakuten_still_names_the_bend() -> None:
    from factory_kernel.cad_j_repair import bend_evidence

    assert bend_evidence("ｔ２、３  一曲け`（窯皮てøkう") == "曲け"


def test_two_misreads_are_not_corrected() -> None:
    bad = {"numbers": [dict(n, value=999) if n["value"] in (170, 128.2) else n for n in PAGE2_NUMBERS["numbers"]]}
    assert BL.reconcile_two_sided(bad, BL.choose_bar(BL.clean_bars(PAGE2_BARS))) is None


def test_the_triage_seeing_a_bent_part_counts_as_evidence() -> None:
    assert FP._seen_bent("sheet_metal_bend") and FP._seen_bent("l_profile")
    assert not FP._seen_bent("plate") and not FP._seen_bent(None)


def _strip_650() -> dict:
    """What the reader made of KS-452 page 2: one 650 x 20 plate."""
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate2", "corner": [0, 0], "width": 650.0, "height": 20.0}],
            "ops": [{"kind": "extrude", "profile": "plate2", "height": 25.0, "op": "add"}],
            "features": [], "dimensions": [], "clarify": [], "metadata": {}}


def test_a_page_the_triage_saw_bent_rebuilds_its_flat_strip_as_the_z(monkeypatch, page) -> None:
    async def section(png):
        return BL.choose_bar(BL.clean_bars(PAGE2_BARS))

    async def numbers(png, facts):
        return PAGE2_NUMBERS

    async def across(png, facts):
        return 195.0

    monkeypatch.setattr(BL, "ask_bend_structure", ask_none)
    monkeypatch.setattr(BL, "ask_section", section)
    monkeypatch.setattr(BL, "ask_section_numbers", numbers)
    monkeypatch.setattr(BL, "ask_face_across", across)
    monkeypatch.setattr(BL, "ask_bar_holes_answer", ask_no_holes)
    out = asyncio.run(FP._bend_from_look(_strip_650(), page=page, text="no words here", seen_bent=True))
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["legs"] == [70.0, 69.7, 128.2] and bend["turns_deg"] == [-90.0, 90.0]
    assert next(o for o in out["ops"] if o["kind"] == "extrude")["height"] == 2582.0
    assert out["metadata"]["section_read_by_model"]["legs_from"] == "two_sided"


def test_without_the_triage_or_words_the_strip_is_left_alone(monkeypatch, page) -> None:
    calls: list = []

    async def section(png):
        calls.append(png)
        return BL.choose_bar(BL.clean_bars(PAGE2_BARS))

    monkeypatch.setattr(BL, "ask_bend_structure", ask_none)
    monkeypatch.setattr(BL, "ask_section", section)
    assert asyncio.run(FP._bend_from_look(_strip_650(), page=page, text="no words here")) is None
    assert calls == []


# ---- when the walk is not readable, the letter and the printed numbers are --------------------------------
# MEASURED 2026-11-25 with the production prompt (twice, same answer): the Z's walk came back "down 125,
# up 128.2, down 66.8" -- a U-turn with no web -- while its letter, thickness, length chain, the section's
# numbers and the face view's height were read the same way on every run.

PAGE2_PROD_BAR = {"looks_like": "Z", "quantity": 1, "page_band": "bottom", "thickness_mm": 3.2, "length_mm": None,
                  "length_chain_mm": [25, 49, 160, 49, 650, 49, 160, 49, 650, 49, 160, 49, 200, 49, 160, 49, 25],
                  "legs": [{"length_mm": 125, "runs": "down"}, {"length_mm": 128.2, "runs": "up"},
                           {"length_mm": 66.8, "runs": "down"}]}


def test_the_production_answer_walks_no_section() -> None:
    assert BL.clean_bars({"bars": [PAGE2_PROD_BAR]}) == []


def test_a_named_letter_and_the_printed_numbers_build_the_z() -> None:
    facts = BL.section_from_numbers("Z", PAGE2_NUMBERS, thickness=3.2, length=2582.0, face_total=195.0)
    assert facts["legs"] == [70.0, 69.7, 128.2] and facts["turns_deg"] == [-90.0, 90.0]
    assert facts["legs_from"] == "letter_and_numbers"


def test_a_named_l_takes_its_two_printed_legs() -> None:
    numbers = {"numbers": [{"value": 70, "side": "left", "measures": "vertical"},
                           {"value": 66.5, "side": "below", "measures": "horizontal"}]}
    facts = BL.section_from_numbers("L", numbers, thickness=3.2, length=2582.0, face_total=None)
    assert facts["legs"] == [70.0, 66.5] and facts["turns_deg"] == [90.0]


def test_numbers_that_do_not_make_the_letter_build_nothing() -> None:
    assert BL.section_from_numbers("Z", {"numbers": []}, thickness=3.2, length=2582.0, face_total=195.0) is None
    assert BL.section_from_numbers("hat", PAGE2_NUMBERS, thickness=3.2, length=2582.0, face_total=195.0) is None


def test_ask_section_falls_back_to_the_letter_and_numbers(monkeypatch, tmp_path) -> None:
    async def fake(png, prompt, schema, name, max_tokens):
        if name == "bars":
            return {"bars": [PAGE2_BARS["bars"][0], PAGE2_PROD_BAR]}
        if name == "section_numbers":
            return PAGE2_NUMBERS
        if name == "face_across":
            return {"across_chain_mm": [20, 49, 56, 70]}
        return None

    monkeypatch.setattr(BL, "_ask_json", fake)
    facts = asyncio.run(BL.ask_section(tmp_path / "p.png"))
    assert facts["looks_like"] == "Z" and facts["legs"] == [70.0, 69.7, 128.2] and facts["length"] == 2582.0


def test_a_u_whose_walls_stand_side_by_side_is_not_built_from_numbers() -> None:
    # Each wall dimensioned on both faces: the rows pair up and the totals agree, so the two-face rules
    # alone WOULD build it -- but which number belongs to which wall the numbers cannot say.
    numbers = {"numbers": [{"value": 40, "side": "left", "measures": "vertical"},
                           {"value": 38, "side": "left", "measures": "vertical"},
                           {"value": 60, "side": "below", "measures": "horizontal"},
                           {"value": 38, "side": "right", "measures": "vertical"},
                           {"value": 40, "side": "right", "measures": "vertical"}]}
    assert BL.section_from_numbers("U", numbers, thickness=2.0, length=1000.0, face_total=None) is None


def test_more_numbers_on_one_legs_axis_than_its_two_faces_build_nothing() -> None:
    numbers = {"numbers": [{"value": 70, "side": "left", "measures": "vertical"},
                           {"value": 30, "side": "right", "measures": "vertical"},
                           {"value": 66.5, "side": "below", "measures": "horizontal"}]}
    assert BL.section_from_numbers("L", numbers, thickness=3.2, length=2582.0, face_total=None) is None


def test_the_operator_is_told_the_section_was_built_from_its_letter() -> None:
    from factory_kernel.standing_notes import standing_notes

    facts = BL.section_from_numbers("Z", PAGE2_NUMBERS, thickness=3.2, length=2582.0, face_total=195.0)
    out = form_bar_from_section(_drawn_as_a_plate(), {**facts, "length_from": "chain"})
    msg = {n["code"]: n for n in standing_notes(out)}["section_read_by_model_note"]["message_en"]
    assert "letter Z" in msg and "orientation" in msg and "70 × 69.7 × 128.2" in msg


def test_a_leg_dimensioned_on_both_faces_takes_its_outside_face() -> None:
    numbers = {"numbers": [{"value": 66.8, "side": "right", "measures": "vertical"},
                           {"value": 70, "side": "left", "measures": "vertical"},
                           {"value": 66.5, "side": "below", "measures": "horizontal"}]}
    facts = BL.section_from_numbers("L", numbers, thickness=3.2, length=2582.0, face_total=None)
    assert facts["legs"] == [70.0, 66.5]


def test_of_two_named_parts_the_longer_is_built_from_its_numbers(monkeypatch, tmp_path) -> None:
    short = dict(PAGE2_PROD_BAR, length_chain_mm=[], length_mm=600)

    async def fake(png, prompt, schema, name, max_tokens):
        if name == "bars":
            return {"bars": [short, PAGE2_PROD_BAR]}
        if name == "section_numbers":
            return PAGE2_NUMBERS
        if name == "face_across":
            return {"across_chain_mm": [20, 49, 56, 70]}
        return None

    monkeypatch.setattr(BL, "_ask_json", fake)
    facts = asyncio.run(BL.ask_section(tmp_path / "p.png"))
    assert facts["length"] == 2582.0 and facts["length_from"] == "chain"


# ---- a bar whose first reading is not long and thin ----------------------------------------------------
# MEASURED 2026-11-26: the same KS-452 page 3 read as a 66.5 x 70 outline on one GPU (.206) and as a
# 258 x 53.5 plate on another (.53, the same model and weights). The second is 4.8:1, so a gate that
# offered the section question only to plates 8:1 or longer never asked it, and the L bar shipped flat.

def _plate_258() -> dict:
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "rect", "id": "plate3", "corner": [0, 0], "width": 258.0, "height": 53.5}],
            "ops": [{"kind": "extrude", "profile": "plate3", "height": 3.2, "op": "add"}],
            "features": [], "dimensions": [], "clarify": [], "metadata": {}}


def test_a_short_plate_on_a_bent_page_is_still_asked_about_its_section(monkeypatch, page) -> None:
    _fake(monkeypatch, BL.clean_section(PAGE3))
    out = asyncio.run(FP._bend_from_look(_plate_258(), page=page, text="t3.2 L曲げ"))
    assert out is not None
    assert next(o for o in out["ops"] if o["kind"] == "extrude")["height"] == 2582.0
    assert next(o for o in out["ops"] if o["kind"] == "sheet_bend")["legs"] == [70.0, 66.5]
