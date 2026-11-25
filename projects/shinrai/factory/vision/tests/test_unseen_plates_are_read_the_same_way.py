"""The ink lanes are not tuned to any one sheet: plates the code has never seen are read the same way.

Each case draws a fresh plate (random size, hole count and sizes, corner radius, page scale and position)
that no fixture, constant or comment names, hands the pipeline steps a WRONG model reading plus the
sheet's own printed numbers, and checks the plate, the stated holes and the rounded corners come back.
Seeded, so a failure is reproducible; the seeds are many so a lucky constant cannot pass them all.
"""
from __future__ import annotations

import random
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

SEEDS = list(range(12))


def _case(seed: int):
    rng = random.Random(seed * 7919 + 13)
    s = rng.uniform(4.5, 7.5)                                   # px per mm
    w = float(rng.randrange(30, 70))
    h = float(rng.randrange(int(w * 1.4), int(w * 2.6)))        # a tall-ish plate, never square
    n = rng.choice([2, 3, 4])
    d = float(rng.choice([4, 5, 6, 8, 9, 10]))
    radius = float(rng.choice([0, 0, 4, 6, 8]))
    margin = d / 2 + 6
    # holes on one centre line, evenly spread, never on the same row
    xs = round(rng.uniform(margin, w - margin), 1)
    ys = [round(margin + i * (h - 2 * margin) / (n - 1), 1) for i in range(n)]
    x0, y_bot = int(rng.uniform(150, 400)), int(rng.uniform(h * s + 150, h * s + 350))
    page = np.full((int(y_bot + 200), int(x0 + w * s + 500)), 255, dtype=np.uint8)

    def px(x, y):
        return int(round(x0 + s * x)), int(round(y_bot - s * y))

    r = radius
    pts = []
    for cx, cy, a0, sx, sy in ((0, 0, 180, 1, 1), (w, 0, 270, -1, 1), (w, h, 0, -1, -1), (0, h, 90, 1, -1)):
        for a in np.linspace(a0, a0 + 90, 24):
            pts.append((cx + sx * r + r * np.cos(np.radians(a)), cy + sy * r + r * np.sin(np.radians(a))))
    pts = np.array([px(x, y) for x, y in pts], dtype=np.int32) if r else np.array(
        [px(0, 0), px(w, 0), px(w, h), px(0, h)], dtype=np.int32)
    cv2.polylines(page, [pts], True, 0, 3)
    for y in ys:
        c = px(xs, y)
        cv2.circle(page, c, int(d / 2 * s), 0, 2)
        cv2.line(page, (c[0] - 12, c[1]), (c[0] + 12, c[1]), 0, 1)
        cv2.line(page, (c[0], c[1] - 12), (c[0], c[1] + 12), 0, 1)
    cv2.rectangle(page, (20, 20), (page.shape[1] - 20, page.shape[0] - 20), 0, 2)
    cv2.rectangle(page, (page.shape[1] - 420, page.shape[0] - 140), (page.shape[1] - 40, page.shape[0] - 40), 0, 2)
    return page, dict(w=w, h=h, n=n, d=d, radius=radius, xs=xs, ys=ys)


def _wrong_ir(truth: dict) -> dict:
    wrong_w = truth["w"] * 2.9 + 11.0                           # printed nowhere on the sheet
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": wrong_w, "height": truth["h"]}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [wrong_w / 2, 7.0 * (i + 1)], "diameter": 3.0}
                     for i in range(9)],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
    }


@pytest.mark.parametrize("seed", SEEDS)
def test_a_plate_never_seen_is_found_with_its_stated_holes(tmp_path, seed) -> None:
    page, t = _case(seed)
    sheet = tmp_path / "sheet.png"
    cv2.imwrite(str(sheet), page)
    text = f"{t['n']}-Ø{t['d']:g}  {t['w']:g}  2.5  {t['h'] - 3.3:g}"          # the sheet's own numbers
    out = FP._apply_extent_and_stated_holes(_wrong_ir(t), image_path=sheet, text=text)
    rect = out["entities"][0]
    assert (rect["width"], rect["height"]) == (t["w"], t["h"]), (seed, t)
    got = sorted((f["center"][1], f["center"][0], f["diameter"]) for f in out["features"])
    assert len(got) == t["n"], (seed, got, t)
    for (gy, gx, gd), wy in zip(got, t["ys"]):
        assert abs(gy - wy) <= 0.6 and abs(gx - t["xs"]) <= 0.6 and gd == t["d"], (seed, got, t)


@pytest.mark.parametrize("seed", SEEDS)
def test_rounded_corners_are_only_given_to_plates_that_have_them(tmp_path, seed) -> None:
    page, t = _case(seed)
    sheet = tmp_path / "sheet.png"
    cv2.imwrite(str(sheet), page)
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": t["w"], "height": t["h"]}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [t["xs"], y], "diameter": t["d"]}
                     for i, y in enumerate(t["ys"])],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
    }
    # the sheet states two radii; only the page says which (if any) is drawn
    out = FP._apply_corner_radii(ir, image_path=sheet, text="R4 R6 R8")
    found = (out.get("metadata") or {}).get("corner_radii_from_ink", {}).get("corners", {})
    if t["radius"]:
        assert found and set(found.values()) == {t["radius"]}, (seed, found, t)
    else:
        assert not found, (seed, found, t)


@pytest.mark.parametrize("seed", SEEDS[:8])
def test_holes_the_model_dropped_are_found_where_they_are_drawn(tmp_path, seed) -> None:
    page, t = _case(seed)
    sheet = tmp_path / "sheet.png"
    cv2.imwrite(str(sheet), page)
    keep = t["n"] - 1                                           # the model placed all but one
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": t["w"], "height": t["h"]}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [t["xs"], y], "diameter": t["d"]}
                     for i, y in enumerate(t["ys"][:keep])],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
    }
    out = FP._complete_stated_holes(ir, image_path=sheet, text=f"{t['n']}-\u00d8{t['d']:g}  {t['w']:g}")
    ys = sorted(f["center"][1] for f in out["features"])
    assert len(ys) == t["n"], (seed, ys, t)
    for got, want in zip(ys, t["ys"]):
        assert abs(got - want) <= 0.6, (seed, ys, t)


def test_a_model_that_already_placed_every_stated_hole_is_left_alone(tmp_path) -> None:
    page, t = _case(3)
    sheet = tmp_path / "sheet.png"
    cv2.imwrite(str(sheet), page)
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": t["w"], "height": t["h"]}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [t["xs"], y], "diameter": t["d"]}
                     for i, y in enumerate(t["ys"])],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
    }
    assert FP._complete_stated_holes(ir, image_path=sheet, text=f"{t['n']}-\u00d8{t['d']:g}") is ir


def test_without_a_hole_the_model_placed_nothing_is_added_from_the_page(tmp_path) -> None:
    page, t = _case(5)
    sheet = tmp_path / "sheet.png"
    cv2.imwrite(str(sheet), page)
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": t["w"], "height": t["h"]}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
    }
    assert FP._complete_stated_holes(ir, image_path=sheet, text=f"{t['n']}-Ø{t['d']:g}") is ir
