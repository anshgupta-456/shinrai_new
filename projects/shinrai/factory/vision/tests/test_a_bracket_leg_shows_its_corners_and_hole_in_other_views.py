"""A bracket's rounded corners and flange hole are read from the views that draw them.

MEASURED 2026-10-21 on a a plate with a 25 mm flange: the web's free corners were R10, the
flange's R20, and the flange had a Ø6 hole. The section built from the plan view carried none of it.
The plan view was drawn 4 % short against its printed height, so the mapping from the page cannot
assume one scale on both axes; and a leader along a corner's diagonal, plus an extension line along
its edges, put ink on the tip of corners that are round.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
from engineering_parser import ink_frame as IF  # noqa: E402
from engineering_parser.bracket_details import bracket_side_cuts  # noqa: E402
from factory_kernel.bend_build import build_flange_bend_ir  # noqa: E402

SX = 2.2                    # px per mm along x
SY = 2.1                    # px per mm up the page: the drawing is a few percent short against its numbers
LENGTH, WEB, FLANGE, T = 420.0, 500.0, 25.0, 2.3
X0 = 150
STRIP_BOTTOM = 230          # page row of the flange view's bottom edge
PLAN_BOTTOM = 1400


def _arc_corner(cx, cy, r, a0, steps=24):
    return [(cx + r * np.cos(np.radians(a)), cy + r * np.sin(np.radians(a)))
            for a in np.linspace(a0, a0 + 90, steps)]


def _outline(left, top, w, h, rx, ry, rounded: dict[str, float]):
    """A rectangle outline (page px, y down) with the named bottom corners rounded."""
    right, bottom = left + w, top + h
    pts = [(left, top), (right, top)]
    r_br = rounded.get("bottom_right", 0.0)
    r_bl = rounded.get("bottom_left", 0.0)
    if r_br:
        pts += [(x, y) for x, y in
                [(right - r_br * rx + r_br * rx * np.cos(np.radians(a)), bottom - r_br * ry + r_br * ry * np.sin(np.radians(a)))
                 for a in np.linspace(0, 90, 24)]]
    else:
        pts.append((right, bottom))
    if r_bl:
        pts += [(left + r_bl * rx + r_bl * rx * np.cos(np.radians(a)), bottom - r_bl * ry + r_bl * ry * np.sin(np.radians(a)))
                for a in np.linspace(90, 180, 24)]
    else:
        pts.append((left, bottom))
    return np.array(pts, dtype=np.int32)


def _sheet(tmp_path, *, web_r: float = 10.0, flange_r: float = 20.0, hole: bool = True) -> Path:
    page = np.full((1500, 1200), 255, dtype=np.uint8)
    w_px, f_px, web_px = LENGTH * SX, FLANGE * SY, WEB * SY
    # the flange's face-on view, above the plan: free edge (rounded corners) at the BOTTOM
    cv2.polylines(page, [_outline(X0, STRIP_BOTTOM - f_px, w_px, f_px, SX, SY,
                                  {"bottom_left": flange_r, "bottom_right": flange_r} if flange_r else {})],
                  True, 0, 2)
    if hole:
        cx, cy = X0 + 210 * SX, STRIP_BOTTOM - 10 * SY            # 210 from the end, 10 from the free edge
        cv2.circle(page, (int(cx), int(cy)), int(3 * SX), 0, 2)
        cv2.line(page, (int(cx) - 12, int(cy)), (int(cx) + 12, int(cy)), 0, 1)
        cv2.line(page, (int(cx), int(cy) - 12), (int(cx), int(cy) + 12), 0, 1)
    # the plan view: free end at the BOTTOM
    cv2.polylines(page, [_outline(X0, PLAN_BOTTOM - web_px, w_px, web_px, SX, SY,
                                  {"bottom_left": web_r, "bottom_right": web_r} if web_r else {})],
                  True, 0, 2)
    # clutter the real sheet has: a thin extension line down the strip's left edge and through its corner,
    # and a leader along the right corner's diagonal
    cv2.line(page, (X0, int(STRIP_BOTTOM - f_px)), (X0, 700), 0, 1)
    cv2.line(page, (int(X0 + w_px) + 10, int(STRIP_BOTTOM) + 10), (int(X0 + w_px) - 14, int(STRIP_BOTTOM) - 14), 0, 1)
    out = tmp_path / "bracket.png"
    cv2.imwrite(str(out), page)
    return out


def _cuts(sheet, **kw):
    args = dict(plan_mm=(LENGTH, WEB), flange_mm=FLANGE, thickness_mm=T, radii=[10.0, 20.0, 5.0],
                diameters=[6.0], numbers=[25.0, 420.0, 210.0, 500.0, 10.0])
    args.update(kw)
    return bracket_side_cuts(sheet, **args)


def test_the_plan_view_is_found_even_when_drawn_a_few_percent_short(tmp_path) -> None:
    page = IF.load_page(_sheet(tmp_path))
    frame = IF.frame_from_rectangle(page, (LENGTH, WEB))
    assert frame is not None
    assert frame.scale == pytest.approx(SX, rel=0.03)
    assert frame.sy == pytest.approx(SY, rel=0.03) and frame.sy < frame.scale


def test_the_web_corners_the_flange_corners_and_the_hole_are_all_read(tmp_path) -> None:
    cuts, record = _cuts(_sheet(tmp_path))
    web = [c for c in cuts if c["plane"] == "xz"]
    flange = [c for c in cuts if c["plane"] == "yz" and c["kind"] == "corner_round"]
    hole = [c for c in cuts if c["kind"] == "hole"]
    assert sorted((c["center"][1], c["radius"]) for c in web) == [(0.0, 10.0), (LENGTH, 10.0)]
    assert all(c["center"][0] == WEB for c in web)                       # at the web's free end
    assert sorted((c["center"][1], c["radius"]) for c in flange) == [(0.0, 20.0), (LENGTH, 20.0)]
    assert all(c["center"][0] == FLANGE for c in flange)                 # on the flange's free edge
    assert len(hole) == 1 and hole[0]["diameter"] == 6.0
    assert hole[0]["center"] == [FLANGE - 10.0, 210.0]                   # 10 from the free edge, mid-length
    assert record["flange_free_edge"] == {"edge": "bottom", "from": "ink"}
    assert all(c["depth"] == T and c["offset"] == 0.0 for c in cuts)


def test_square_corners_and_no_hole_read_nothing(tmp_path) -> None:
    cuts, _ = _cuts(_sheet(tmp_path, web_r=0.0, flange_r=0.0, hole=False))
    assert cuts == []


def test_a_radius_the_sheet_does_not_state_is_never_invented(tmp_path) -> None:
    cuts, _ = _cuts(_sheet(tmp_path), radii=[5.0])
    assert not [c for c in cuts if c["kind"] == "corner_round"]


def test_a_hole_size_the_sheet_does_not_state_is_never_invented(tmp_path) -> None:
    cuts, _ = _cuts(_sheet(tmp_path), diameters=[9.0])
    assert not [c for c in cuts if c["kind"] == "hole"]


def test_a_hole_position_the_sheet_does_not_print_is_not_guessed(tmp_path) -> None:
    cuts, _ = _cuts(_sheet(tmp_path), numbers=[25.0, 420.0, 500.0])
    assert not [c for c in cuts if c["kind"] == "hole"]


def test_without_the_flange_view_only_the_web_is_read(tmp_path) -> None:
    sheet = _sheet(tmp_path)
    page = cv2.imread(str(sheet), cv2.IMREAD_GRAYSCALE)
    page[:300, :] = 255                                                  # erase the strip (the plan starts at row ~350)
    cv2.imwrite(str(sheet), page)
    cuts, record = _cuts(sheet)
    assert [c["plane"] for c in cuts] == ["xz", "xz"] and record["flange_view"] == "not found"


# ---- the pipeline step ------------------------------------------------------------------------

def _flat() -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": LENGTH, "height": WEB}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": T, "op": "add"}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {},
    }


FACTS = {"flange_height": FLANGE, "runs_along": "horizontal_edge", "angle_deg": 90.0}
TEXT = "SS2.3t R20 R10 25 420 210 500 10 φ6"


def test_the_step_adds_the_cuts_and_records_them(tmp_path) -> None:
    built = build_flange_bend_ir(_flat(), flange_height=FLANGE, runs_along="horizontal_edge")
    out = FP._with_bracket_details(built, _flat(), page=_sheet(tmp_path), text=TEXT, facts=FACTS)
    assert len(out["side_cuts"]) == 5
    assert out["metadata"]["bracket_details_from_ink"]["flange_hole"]["diameter"] == 6.0
    assert built.get("side_cuts", []) == [], "the caller's bracket is not mutated"


def test_the_cuts_read_from_the_views_join_the_holes_the_plan_carried(tmp_path) -> None:
    flat = _flat()
    flat["features"] = [{"kind": "hole", "id": "web1", "center": [100.0, 100.0], "diameter": 8.0}]
    built = build_flange_bend_ir(flat, flange_height=FLANGE, runs_along="horizontal_edge")
    assert [c["id"] for c in built["side_cuts"]] == ["web1"]
    out = FP._with_bracket_details(built, flat, page=_sheet(tmp_path), text=TEXT, facts=FACTS)
    assert len(out["side_cuts"]) == 6 and out["side_cuts"][0]["id"] == "web1"


def test_the_step_stands_down_when_it_should(tmp_path, monkeypatch) -> None:
    built = build_flange_bend_ir(_flat(), flange_height=FLANGE, runs_along="horizontal_edge")
    sheet = _sheet(tmp_path)
    assert FP._with_bracket_details(built, _flat(), page=sheet, text="25 420", facts=FACTS) is built
    monkeypatch.setenv("FACTORY_BRACKET_DETAILS", "0")
    assert FP._with_bracket_details(built, _flat(), page=sheet, text=TEXT, facts=FACTS) is built


# ---- callouts the OCR cannot read ------------------------------------------------------------

def test_the_callout_look_is_cleaned_to_plain_positive_numbers() -> None:
    from bend_look import clean_callouts

    assert clean_callouts({"corner_radii_mm": [20, "10", 10, -3, 0, 5000, "x"], "hole_diameters_mm": [6.0],
                           "dimension_numbers_mm": [210, 10]}) == {
        "radii": [10.0, 20.0], "diameters": [6.0], "numbers": [10.0, 210.0]}
    assert clean_callouts({"corner_radii_mm": [], "hole_diameters_mm": [], "dimension_numbers_mm": []}) == {
        "radii": [], "diameters": [], "numbers": []}
    assert clean_callouts({"corner_radii_mm": [10]}) is None
    assert clean_callouts("R10") is None


def test_radii_and_diameters_the_model_read_are_used_but_only_where_the_ink_agrees(tmp_path) -> None:
    built = build_flange_bend_ir(_flat(), flange_height=FLANGE, runs_along="horizontal_edge")
    sheet = _sheet(tmp_path)
    numbers_only = "25 420 210 500 10"                          # the OCR read no R and no diameter
    out = FP._with_bracket_details(
        built, _flat(), page=sheet, text=numbers_only, facts=FACTS,
        proposed={"radii": [10.0, 20.0], "diameters": [6.0], "numbers": [210.0]})
    assert len(out["side_cuts"]) == 5
    # a size the model misread has no arc or ring on the page, so it places nothing
    wrong = FP._with_bracket_details(
        built, _flat(), page=sheet, text=numbers_only, facts=FACTS,
        proposed={"radii": [40.0], "diameters": [14.0]})
    assert wrong is built or not wrong.get("side_cuts")


def test_a_flange_along_the_vertical_edge_is_read_by_turning_the_page(tmp_path) -> None:
    sheet = _sheet(tmp_path)
    page = cv2.imread(str(sheet), cv2.IMREAD_GRAYSCALE)
    turned = tmp_path / "turned.png"
    cv2.imwrite(str(turned), cv2.rotate(page, cv2.ROTATE_90_COUNTERCLOCKWISE))   # plan's length now runs up the page
    cuts, record = bracket_side_cuts(
        turned, plan_mm=(WEB, LENGTH), flange_mm=FLANGE, thickness_mm=T, radii=[10.0, 20.0],
        diameters=[6.0], numbers=[25.0, 420.0, 210.0, 500.0, 10.0], flange_along_x=False)
    assert len([c for c in cuts if c["kind"] == "corner_round"]) == 4
    assert [c["diameter"] for c in cuts if c["kind"] == "hole"] == [6.0]
