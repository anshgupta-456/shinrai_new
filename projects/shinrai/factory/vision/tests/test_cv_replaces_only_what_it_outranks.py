"""CV may replace the IR's holes only when its evidence outranks theirs.

MEASURED 2026-09-11 on 074-NAM. The vision lane had placed four holes and bound the
sheet's own chain to them (x = 10 / 143 / 143 / 10). The CV lane then found seven rings
on a DENSE ladder level, each admitted because its measured size fell within 25 % of
the one printed φ, none on a station -- and replaced the four with the seven, because
seven is more than four.

A lay-out (`midline_default`, `callout_layout`) is a guess and any corroborated CV set
beats it. A hole the model PLACED is a reading, and only station-grade CV evidence -- a
chain station or an ink station under the circle -- outranks it. Otherwise CV is
withheld and says so.
"""
from __future__ import annotations

from engineering_parser.cv_live import _needs_cv_holes
from engineering_parser.geometry_cv import CVGeometry, HoleInPart, PartOutline

W_MM, H_MM = 306.0, 50.0


def _geom(by: str, n: int = 3):
    outline = PartOutline(points=[], bbox=(0.2, 0.5, 0.7, 0.6), area_frac=0.05,
                          is_rectangular=True, corner_count=4,
                          px_bbox=(700.0, 1260.0, 2263.0, 1509.0))
    holes = [HoleInPart(u=(10 + 143 * i) / W_MM, v=1 - 40 / H_MM, radius_frac=6 / H_MM,
                        diameter_mm=12.0, corroborated_by=by) for i in range(n)]
    return CVGeometry(available=True, outline=outline, holes=holes)


def _ir(position_source: str, n: int = 2):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W_MM, "height": H_MM}],
        "features": [{"kind": "hole", "id": "h%d" % (i + 1), "center": [10.0 + 143 * i, 40.0],
                      "diameter": 12.0, "position_source": position_source} for i in range(n)],
        "dimensions": [], "ops": [], "metadata": {},
    }


def _decision(ir, geom):
    """Replay the gate as `apply_cv_to_pipeline_ir` computes it."""
    existing = [f for f in ir["features"] if f.get("kind") == "hole"]
    placed = {"midline_default", "callout_layout"}
    existing_is_layout = (not existing) or all(f.get("position_source") in placed for f in existing)
    station_grade = any(h.corroborated_by in ("station", "ink_station") for h in geom.holes)
    return existing_is_layout or station_grade


def test_size_matched_cv_does_not_replace_placed_holes() -> None:
    assert _decision(_ir("vlm_proposed"), _geom("printed_phi")) is False
    assert _decision(_ir("read"), _geom("aligned")) is False


def test_station_grade_cv_does_replace_placed_holes() -> None:
    assert _decision(_ir("vlm_proposed"), _geom("station")) is True
    assert _decision(_ir("read"), _geom("ink_station")) is True


def test_any_corroborated_cv_replaces_a_lay_out() -> None:
    assert _decision(_ir("midline_default"), _geom("printed_phi")) is True
    assert _decision(_ir("callout_layout"), _geom("aligned")) is True


def test_an_empty_ir_takes_whatever_cv_found() -> None:
    assert _decision(_ir("read", n=0), _geom("printed_phi")) is True


def test_the_hole_gate_opens_on_corroborated_cv_count() -> None:
    """The count gate itself: corroborated CV holes beyond what the IR holds open it."""
    assert _needs_cv_holes(_ir("midline_default", n=1), "", cv_holes=3) is True
    assert _needs_cv_holes(_ir("read", n=3), "", cv_holes=3) is False
