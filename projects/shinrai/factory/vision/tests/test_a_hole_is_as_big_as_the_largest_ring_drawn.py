"""A hole is as big as the largest ring actually drawn on it, found at a scale the page tells us.

MEASURED 2026-10-21 on a a strip of seven holes, four at one size and three at a larger one.
The layout from the sheet's chains placed all seven but gave them one size, and the ink could not
be used to correct that because the strip's contour is lost among its dimension lines.

Two things are tested here, and the second is the hard one:

* the sizes: a symbol is concentric (centre mark inside, outline outside), so the hole's size is the
  LARGEST candidate ring that is drawn;
* the mapping that makes the sizes measurable at all: found by matching the whole hole pattern,
  where a naive match locks onto the dimension arrows (which sit at the same heights as the holes)
  and onto text. A lock onto clutter must come back as NO frame, never as a wrong one.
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
from engineering_parser.hole_sizes import distinct_candidates, fit_hole_diameters  # noqa: E402

S = 2.05                      # px per mm
LENGTH, WIDTH = 500.0, 18.0
STATIONS = [10.0, 90.0, 170.0, 250.0, 330.0, 410.0, 490.0]
BIG = {90.0, 250.0, 410.0}    # the stations drawn at the larger size
SMALL_D, BIG_D = 7.0, 10.0
X0, Y_BOTTOM = 380, 1250      # where the strip's bottom-left corner is on the page


def _px(x_mm: float, y_mm: float) -> tuple[int, int]:
    return int(round(X0 + S * x_mm)), int(round(Y_BOTTOM - S * y_mm))


def _symbol(page, x_mm: float, y_mm: float, d_mm: float) -> None:
    cx, cy = _px(x_mm, y_mm)
    r = int(round(d_mm / 2 * S))
    cv2.circle(page, (cx, cy), r, 0, 2)
    cv2.line(page, (cx - r - 3, cy), (cx + r + 3, cy), 0, 1)       # the centre cross
    cv2.line(page, (cx, cy - r - 3), (cx, cy + r + 3), 0, 1)


def _strip_sheet(tmp_path: Path, *, with_symbols: bool = True, arrows: bool = True) -> Path:
    page = np.full((1400, 900), 255, dtype=np.uint8)
    x0, y0 = _px(0, 0)
    x1, y1 = _px(WIDTH, LENGTH)
    cv2.rectangle(page, (x0, y1), (x1, y0), 0, 2)                  # the strip's own outline
    if with_symbols:
        for y in STATIONS:
            _symbol(page, WIDTH / 2, y, BIG_D if y in BIG else SMALL_D)
    if arrows:                                                     # the trap: arrowheads at the SAME heights
        dim_x = x0 - 120
        cv2.line(page, (dim_x, _px(0, STATIONS[0])[1]), (dim_x, _px(0, STATIONS[-1])[1]), 0, 1)
        for y in STATIONS:
            _, ay = _px(0, y)
            cv2.line(page, (dim_x - 12, ay), (dim_x + 12, ay), 0, 1)
            cv2.fillPoly(page, [np.array([[dim_x, ay], [dim_x - 6, ay - 14], [dim_x + 6, ay - 14]])], 0)
            cv2.fillPoly(page, [np.array([[dim_x, ay], [dim_x - 6, ay + 14], [dim_x + 6, ay + 14]])], 0)
            cv2.putText(page, "80", (dim_x - 70, ay - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.putText(page, "0123456789 0 0 0", (60, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 0, 2)  # round-ish clutter
    out = tmp_path / "strip.png"
    cv2.imwrite(str(out), page)
    return out


def _holes(sizes: dict[float, float] | None = None) -> list[tuple[float, float, float]]:
    """Holes as the layout leaves them: right places, ONE size (the copied one)."""
    return [(WIDTH / 2, y, (sizes or {}).get(y, SMALL_D)) for y in STATIONS]


# ---- the mapping ----------------------------------------------------------------------------

def test_the_hole_pattern_finds_the_scale_of_a_thin_strip_despite_the_arrows(tmp_path) -> None:
    page = IF.load_page(_strip_sheet(tmp_path))
    frame = IF.find_frame_from_holes(page, _holes(), (WIDTH, LENGTH))
    assert frame is not None
    assert frame.scale == pytest.approx(S, rel=0.04)
    # the strip's own edges must be drawn where the mapping puts them
    assert sum(1 for e in frame.edges if e >= IF.EDGE_OK) >= IF.MIN_EDGES_OK
    # ... and a hole lands on its drawn ring, not on the arrow column to its left
    cx, cy = frame.px(WIDTH / 2, STATIONS[1])
    assert abs(cx - _px(WIDTH / 2, STATIONS[1])[0]) < 6 and abs(cy - _px(WIDTH / 2, STATIONS[1])[1]) < 6


def test_a_page_with_only_clutter_has_no_frame_not_a_wrong_one(tmp_path) -> None:
    page = IF.load_page(_strip_sheet(tmp_path, with_symbols=False))   # arrows and text, no holes, no rings
    assert IF.find_frame_from_holes(page, _holes(), (WIDTH, LENGTH)) is None


def test_a_plate_size_the_page_does_not_draw_has_no_frame(tmp_path) -> None:
    page = IF.load_page(_strip_sheet(tmp_path))
    assert IF.find_frame_from_holes(page, _holes(), (WIDTH * 3, LENGTH / 2)) is None


def test_too_few_holes_or_a_blank_page_have_no_frame(tmp_path) -> None:
    page = IF.load_page(_strip_sheet(tmp_path))
    assert IF.find_frame_from_holes(page, _holes()[:2], (WIDTH, LENGTH)) is None
    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), np.full((600, 600), 255, dtype=np.uint8))
    assert IF.find_frame_from_holes(IF.load_page(blank), _holes(), (WIDTH, LENGTH)) is None


# ---- the sizes ------------------------------------------------------------------------------

def test_each_hole_takes_the_largest_ring_actually_drawn(tmp_path) -> None:
    page, frame = IF.frame_for(_strip_sheet(tmp_path), (WIDTH, LENGTH), _holes())
    assert frame is not None
    got = fit_hole_diameters(
        page, frame, [(f"h{i}", x, y, d) for i, (x, y, d) in enumerate(_holes())], [BIG_D, SMALL_D]
    )
    by_station = {STATIONS[int(k[1:])]: v for k, v in got.items()}
    assert by_station == {y: (BIG_D if y in BIG else SMALL_D) for y in STATIONS}


def test_one_size_on_offer_means_nothing_to_choose(tmp_path) -> None:
    page, frame = IF.frame_for(_strip_sheet(tmp_path), (WIDTH, LENGTH), _holes())
    assert fit_hole_diameters(page, frame, [("h0", WIDTH / 2, 10.0, 7.0)], [7.0, 7.0]) == {}


def test_sizes_too_close_for_a_ring_to_tell_apart_are_merged() -> None:
    assert distinct_candidates([10.0, 9.9, 7.0], 2.0) == [10.0, 7.0]
    assert distinct_candidates([10.0, 9.9], 2.0) == [10.0]


# ---- the pipeline step ----------------------------------------------------------------------

def _ir(copied: bool = True) -> dict:
    holes = [{"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": d, "position_source": "chain_grid"}
             for i, (x, y, d) in enumerate(_holes({90.0: BIG_D}))]      # one hole already the big size
    meta = {"hole_diameters_copied": {"count": 6, "diameters": [7.0], "ids": [f"h{i}" for i in range(1, 7)]}} if copied else {}
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": WIDTH, "height": LENGTH}],
        "features": holes, "dimensions": [], "clarify": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 4.5, "op": "add"}],
        "metadata": meta,
    }


def test_the_pipeline_step_corrects_the_copied_sizes_and_clears_the_record(tmp_path) -> None:
    out = FP._apply_hole_sizes(_ir(), image_path=_strip_sheet(tmp_path), text="")
    by_station = {STATIONS[int(f["id"][1:])]: f["diameter"] for f in out["features"]}
    assert by_station == {y: (BIG_D if y in BIG else SMALL_D) for y in STATIONS}
    meta = out["metadata"]
    assert meta["hole_diameters_from_ink"]["checked"] == 7 and meta["hole_diameters_from_ink"]["changed"] == 2
    assert "hole_diameters_copied" not in meta, "every copied size was measured, so none is unverified"


def test_a_hole_the_ink_does_not_settle_stays_copied(tmp_path) -> None:
    # Remove one big symbol from the page: that station fits only the small ring, so it is judged
    # small -- and a hole whose rings are ALL absent keeps what it had and stays on the record.
    sheet = _strip_sheet(tmp_path)
    page = cv2.imread(str(sheet), cv2.IMREAD_GRAYSCALE)
    cx, cy = _px(WIDTH / 2, 410.0)
    cv2.rectangle(page, (cx - 20, cy - 20), (cx + 20, cy + 20), 255, -1)
    cv2.imwrite(str(sheet), page)
    out = FP._apply_hole_sizes(_ir(), image_path=sheet, text="")
    h5 = next(f for f in out["features"] if f["id"] == "h5")          # station 410
    assert h5["diameter"] == SMALL_D, "unchanged: nothing drawn there to measure"
    assert out["metadata"]["hole_diameters_copied"]["ids"] == ["h5"]


def test_the_step_stands_down_when_it_should(tmp_path, monkeypatch) -> None:
    sheet = _strip_sheet(tmp_path)
    ir = _ir()
    assert FP._apply_hole_sizes(ir, image_path=None) is ir
    assert FP._apply_hole_sizes(ir, image_path=tmp_path / "missing.png") is ir
    one_size = _ir()
    for f in one_size["features"]:
        f["diameter"] = SMALL_D
    assert FP._apply_hole_sizes(one_size, image_path=sheet, text="") is one_size
    two = _ir()
    two["entities"].append({"kind": "rect", "id": "b", "corner": [900, 0], "width": 5.0, "height": 5.0})
    assert FP._apply_hole_sizes(two, image_path=sheet, text="") is two
    monkeypatch.setenv("FACTORY_HOLE_SIZES", "0")
    assert FP._apply_hole_sizes(ir, image_path=sheet, text="") is ir
