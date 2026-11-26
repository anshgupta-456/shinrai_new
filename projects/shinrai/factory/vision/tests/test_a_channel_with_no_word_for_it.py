"""A channel faxed with no word for a bend: its side view's height asks the question, its drawn walls confirm two flanges.

MEASURED 2026-11-26 on 4586-HT part 1: a 150 x 90 plan with a U-shaped side view (44 mm flanges) and no `曲げ` anywhere.
The bend look was never asked (only words or the page triage ask it) and the part shipped flat. The model had built the
plan 44 mm "thick" before the part's own note said 6. And with no word for a channel, two flanges were cut to one -- the
rule written for the 7013 bracket, whose one flange the model listed twice. The plan view settles which is which: HT
draws a wall line inside BOTH long edges; the bracket draws at most one.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import factory_pipeline as FP  # noqa: E402
import plate_face as PF  # noqa: E402
from bend_look import corroborated_flanges  # noqa: E402

TWO = [{"edge": "left", "height": 44.0, "angle_deg": 90.0, "side": "down"},
       {"edge": "right", "height": 44.0, "angle_deg": 90.0, "side": "down"}]
TWICE = [{"edge": "top", "height": 25.0, "angle_deg": 90.0, "side": "down"},
         {"edge": "bottom", "height": 25.0, "angle_deg": 90.0, "side": "up"}]


# --- which flanges are built ------------------------------------------------------------------------------------


def test_two_flanges_whose_walls_are_drawn_are_both_built() -> None:
    kept, note = corroborated_flanges(TWO, "", {"left", "right"})
    assert [f["edge"] for f in kept] == ["left", "right"] and note is None


def test_one_drawn_wall_still_means_one_flange() -> None:
    """7013's bracket: the model listed its one flange twice; the plan draws one wall at most."""
    kept, note = corroborated_flanges(TWICE, "", {"top"})
    assert len(kept) == 1 and note["kept"] == 1


def test_no_drawn_wall_keeps_the_old_rule() -> None:
    assert len(corroborated_flanges(TWO, "", set())[0]) == 1
    assert len(corroborated_flanges(TWO, "")[0]) == 1


def test_the_words_still_build_every_flange() -> None:
    assert len(corroborated_flanges(TWO, "コの字 曲げ")[0]) == 2


def test_a_flange_whose_wall_is_not_drawn_is_dropped() -> None:
    three = [*TWO, {"edge": "top", "height": 20.0, "angle_deg": 90.0, "side": "down"}]
    kept, note = corroborated_flanges(three, "", {"left", "right"})
    assert {f["edge"] for f in kept} == {"left", "right"} and note["kept"] == 2


# --- when the question is asked ---------------------------------------------------------------------------------


def _ir(was: float, t: float, *, frm: str | None = None) -> dict:
    rec = {"thickness_mm": t, "was": was, **({"from": frm} if frm else {})}
    return {"entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 150, "height": 90}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": t}], "metadata": {"size_note_reread": rec}}


def test_a_height_the_plan_does_not_show_asks_the_question() -> None:
    assert FP._height_in_another_view(_ir(44, 6)) == 44


@pytest.mark.parametrize("was, t", [(9, 6), (16, 6), (120, 6), (0, 6)])
def test_a_height_that_is_not_a_flange_does_not(was, t) -> None:
    """Under three gauges is a misread gauge; over the plate's short side is not a flange of it."""
    assert FP._height_in_another_view(_ir(was, t)) is None


def test_the_sheet_s_shared_note_is_not_the_part_s_own_reading() -> None:
    assert FP._height_in_another_view(_ir(44, 6, frm="sheet")) is None


def test_no_note_no_question() -> None:
    assert FP._height_in_another_view({"entities": [], "ops": [], "metadata": {}}) is None


# --- the walls in the pixels ------------------------------------------------------------------------------------


def _page(tmp_path: Path, walls=(), centre_rows=()) -> Path:
    """HT part 1's plan, drawn: 150 x 90 at 3 px/mm, with wall lines 18 px inside the given edges."""
    img = np.full((600, 800), 255, np.uint8)
    x0, y0, x1, y1 = 150, 150, 600, 420
    cv2.rectangle(img, (x0, y0), (x1, y1), 0, 2)
    for e in walls:
        if e == "left":
            cv2.line(img, (x0 + 18, y0), (x0 + 18, y1), 0, 2)
        if e == "right":
            for y in range(y0, y1, 16):                                # dashed: a hidden wall
                cv2.line(img, (x1 - 18, y), (x1 - 18, y + 10), 0, 2)
        if e == "top":
            cv2.line(img, (x0, y0 + 18), (x1, y0 + 18), 0, 2)
    for dy in centre_rows:                                             # a hole row's centre line, dash-dot
        for x in range(x0 - 30, x1 + 30, 30):
            cv2.line(img, (x, y0 + dy), (x + 18, y0 + dy), 0, 1)
    path = tmp_path / "plan.png"
    cv2.imwrite(str(path), img)
    return path


def _plate(t=6.0) -> dict:
    return {"entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 150, "height": 90}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": t}]}


EDGES = ["left", "right", "top", "bottom"]


def test_solid_and_dashed_walls_are_both_seen(tmp_path) -> None:
    assert PF.drawn_bend_edges(_page(tmp_path, walls=("left", "right")), _plate(), EDGES) == {"left", "right"}


def test_a_plain_plate_has_no_walls(tmp_path) -> None:
    assert PF.drawn_bend_edges(_page(tmp_path), _plate(), EDGES) == set()


def test_a_hole_row_s_centre_line_is_not_a_wall(tmp_path) -> None:
    """HT: centre lines 44 px inside the top and bottom were taken for walls by a band of 3 gauges."""
    assert PF.drawn_bend_edges(_page(tmp_path, centre_rows=(44, 226)), _plate(), EDGES) == set()


def test_one_wall_is_one_wall(tmp_path) -> None:
    assert PF.drawn_bend_edges(_page(tmp_path, walls=("top",)), _plate(), EDGES) == {"top"}


# --- the walls decide the edges, the model the height -----------------------------------------------------------


def test_the_flange_goes_where_the_walls_are_drawn() -> None:
    """HT: the model answered one 44 mm flange on the BOTTOM edge; the plan draws walls on the left and right."""
    one = [{"edge": "bottom", "height": 44.0, "angle_deg": 90.0, "side": "down"}]
    built, note = FP._flanges_on_drawn_walls(one, {"left", "right"})
    assert [(f["edge"], f["height"], f["side"]) for f in built] == [("left", 44.0, "down"), ("right", 44.0, "down")]
    assert note["why"].startswith("edges from the walls")


def test_the_model_s_own_answer_stands_when_it_names_the_walled_edges() -> None:
    assert FP._flanges_on_drawn_walls(TWO, {"left", "right"}) == ([], None)


@pytest.mark.parametrize("walls", [set(), {"left"}, {"left", "top"}, {"left", "right", "top"}, None])
def test_only_one_opposite_pair_of_walls_moves_a_flange(walls) -> None:
    one = [{"edge": "bottom", "height": 44.0, "angle_deg": 90.0, "side": "down"}]
    assert FP._flanges_on_drawn_walls(one, walls) == ([], None)


def test_flanges_of_different_heights_are_not_moved() -> None:
    mixed = [{"edge": "bottom", "height": 44.0, "angle_deg": 90.0, "side": "down"},
             {"edge": "top", "height": 20.0, "angle_deg": 90.0, "side": "down"}]
    assert FP._flanges_on_drawn_walls(mixed, {"left", "right"}) == ([], None)
