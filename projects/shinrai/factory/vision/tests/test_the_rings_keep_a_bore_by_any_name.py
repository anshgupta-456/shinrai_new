"""The CV rings keep a bore they did not measure, whatever the reader called it.

MEASURED 2026-09-25 on 250-260625-969-BIN (manual upload): 120 x 70 plate, 2-φ6 through
and a central φ34.5. The relaxed accumulator found four "φ6" rings: the two real corner
holes, and two INSIDE the φ34.5 circle, at (53.4, 28.4) and (65.7, 29.5). The model had
the bore -- as a semantic `boss` with its size in `params` -- and `_stamp_cv_holes` kept a
larger bore only when it was `kind: hole` with a plain `diameter`, so the rings replaced
it: four φ6 holes, no bore. The first read of the same sheet called it a hole, which is
what that rule was written for; the same bore under another name went straight past it.
"""
from __future__ import annotations

import inspect

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from engineering_parser.cv_live import _stamp_cv_holes  # noqa: E402
from engineering_parser.geometry_cv import CVGeometry, HoleInPart, PartOutline  # noqa: E402

W_MM, H_MM = 120.0, 70.0
#: The four rings exactly as the CV lane placed them on 250-BIN, in part millimetres.
RINGS = [(109.441, 61.204), (53.354, 28.4031), (65.6522, 29.5026), (10.7453, 8.8569)]
CORNERS = [[109.441, 61.204], [10.7453, 8.8569]]


def _geom() -> CVGeometry:
    outline = PartOutline(
        points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        bbox=(0.0, 0.0, 1.0, 1.0), area_frac=0.5, is_rectangular=True,
        corner_count=4, px_bbox=(0, 0, 1200, 700),
    )
    return CVGeometry(
        available=True, outline=outline,
        holes=[HoleInPart(u=x / W_MM, v=1 - y / H_MM, radius_frac=0.02, diameter_mm=6.0)
               for x, y in RINGS],
    )


def _plate(*features) -> dict:
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": W_MM, "height": H_MM}],
        "features": list(features), "dimensions": [], "clarify": [], "metadata": {},
    }


def _stamp(ir: dict) -> dict:
    return _stamp_cv_holes(ir, _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=6.0)


BOSS = {"kind": "feature", "id": "c1", "feature_type": "boss", "center": [60.0, 35.0],
        "params": {"diameter": 34.5, "height": 10.0}}


def test_a_bore_read_as_a_boss_is_kept() -> None:
    out = _stamp(_plate(dict(BOSS)))
    assert any(f.get("id") == "c1" for f in out["features"]), out["features"]
    assert out["metadata"]["cv_kept_larger_holes"] == ["c1"]


def test_the_rings_inside_it_are_not_holes() -> None:
    out = _stamp(_plate(dict(BOSS)))
    placed = [f["center"] for f in out["features"] if f.get("source") == "cv"]
    assert sorted(placed) == sorted(CORNERS), placed
    assert sorted(out["metadata"]["cv_rings_inside_bore_dropped"]) == [
        [53.354, 28.4031], [65.6522, 29.5026]]


def test_a_bore_read_as_a_hole_still_is() -> None:
    """The rule this extends, on the read it was first written for."""
    hole = {"kind": "hole", "id": "c1", "center": [60.0, 35.0], "diameter": 34.5}
    out = _stamp(_plate(hole))
    assert hole in out["features"]
    assert sorted(f["center"] for f in out["features"] if f.get("source") == "cv") == sorted(CORNERS)


def test_a_small_round_feature_is_not_a_bore() -> None:
    """Twice the largest ring is the line: a feature the rings could have measured is
    not protected from them, and nothing inside it is dropped."""
    small = {"kind": "feature", "id": "c1", "feature_type": "boss", "center": [60.0, 35.0],
             "params": {"diameter": 10.0}}
    out = _stamp(_plate(small))
    assert "cv_kept_larger_holes" not in out["metadata"]
    assert len([f for f in out["features"] if f.get("source") == "cv"]) == 4


def test_a_fillet_radius_is_not_a_bore() -> None:
    """A fillet carries a radius too. Read as a round feature, a corner R10 is a "Ø20"
    whose footprint swallows the real φ6 beside it -- 31 stored readings carry one."""
    fillet = {"kind": "feature", "id": "f1", "feature_type": "fillet",
              "center": [110.0, 60.0], "params": {"radius": 10.0}}
    out = _stamp(_plate(fillet))
    assert "cv_kept_larger_holes" not in out["metadata"]
    placed = [f["center"] for f in out["features"] if f.get("source") == "cv"]
    assert [109.441, 61.204] in placed, placed


def test_the_boss_is_a_hole_before_the_rings_are_asked() -> None:
    """In the pipeline the flush boss becomes a hole BEFORE the CV pass runs, so the CV
    pass and everything after it see a hole -- which is what gets built."""
    src = inspect.getsource(FP.apply_cv_and_bolt_repair)
    promote = src.find("promote_flush_bosses_to_holes(ir)")
    cv = src.find("apply_cv_to_pipeline_ir(")
    assert promote != -1, "the flush-boss rule is not in the CV head"
    assert cv != -1 and promote < cv, "the boss must become a hole before the rings run"
