"""§11.0/§11.2 — the feature tree is cuts in order, not one box; §11.5 checks are real."""
from __future__ import annotations

import math

from drawing_pipeline.cad import call

PKG = {"material": "SPHC", "thickness_mm": 3.2}
W, H, T, DIA, N = 306.0, 50.0, 3.2, 12.0, 3


def _ir(thread=True):
    dims = ({"original_text": "3-M12", "geometry_refs": ("h1",)},) if thread else ()
    return {
        "features": (
            {"id": "o1", "feature_type": "outline",
             "params": {"width_mm": W, "height_mm": H, "thickness_mm": T}},
            {"id": "h1", "feature_type": "hole_pattern",
             "params": {"count": N, "pitch_mm": 143.0, "offset_x_mm": 10.0,
                        "offset_y_mm": 25.0, "diameter_mm": DIA}},
        ),
        "dimensions": dims, "relationships": (), "constraints": (),
    }


def _solids(ir):
    return (call("cad.build", ir, package=PKG).get("tree") or {}).get("solids") or ()


def test_the_holes_are_actually_cut():
    """Both emitters used to build `.box(w, h, t)` and drop every other op,
    so a plate with three holes measured the plain block to the milligram."""
    block = W * H * T
    for row in _solids(_ir(thread=False)):
        removed = block - row["volume"]
        assert removed > 0.0, f"{row['name']} cut nothing"
        assert abs(removed - N * math.pi * (DIA / 2.0) ** 2 * T) < 1e-6


def test_a_thread_is_cut_at_the_tap_drill_not_the_major_diameter():
    """§11.4: manufacturing CAD is a hole at the tap drill. M12 -> 10.3."""
    block = W * H * T
    for row in _solids(_ir(thread=True)):
        removed = block - row["volume"]
        assert abs(removed - N * math.pi * (10.3 / 2.0) ** 2 * T) < 1e-6


def test_both_kernels_agree_on_the_body():
    """§11.2: same OCCT kernel, so a disagreement is a signal about the IR,
    not about the library. That signal is only real once both BUILD."""
    rows = _solids(_ir())
    assert {row["name"] for row in rows} == {"cadquery", "build123d"}
    volumes = [row["volume"] for row in rows]
    assert abs(volumes[0] - volumes[1]) < 1e-6
    assert all(row["cuts"] == 1 for row in rows)


def test_a_failed_build_is_recorded_not_erased():
    """The bare `except Exception: return {}` hid a KeyError through every
    green run while the row still said imported: True."""
    broken = {"features": ({"id": "o1", "feature_type": "outline",
                            "params": {"width_mm": "wide", "height_mm": H}},),
              "dimensions": (), "relationships": (), "constraints": ()}
    rows = (call("cad.build", broken, package=PKG).get("tree") or {}).get("emitters") or ()
    assert rows
    assert all(row.get("solid") is not True for row in rows)
    assert all("solid_error" in row for row in rows)


def _checks(ir):
    cad = call("cad.build", ir, package=PKG)
    rep = call("cad.validate", {"ir": ir, "cad": cad, "package": PKG})
    return {item["name"]: item for item in rep["checks"]}


def test_topology_runs_a_real_brep_analyzer():
    """It used to return ok:True for `len(solids) > 0` — a headcount."""
    row = _checks(_ir())["topology"]
    assert row["ok"] is True
    assert row.get("analysed", 0) >= 1
    assert row.get("n_faces", 0) > 6, "a plate with holes has more than six faces"


def test_the_step_roundtrip_actually_exports_and_reimports():
    """§11.5: 'this is what catches EMITTER bugs'. It was an alias of
    _topology, so it caught nothing and said ok."""
    row = _checks(_ir())["step_roundtrip"]
    assert row["ok"] is True
    assert row["volume_before_mm3"] > 0
    assert row["faces_before"] == row["faces_after"]
    assert row["delta_mm3"] < 1e-6


def test_mass_computes_from_a_blank_it_can_actually_get():
    """`sheetmetal` never returns width_mm/length_mm, so mass skipped on
    every job. The blank is the outline's own extent."""
    row = _checks(_ir())["mass"]
    assert row["ok"] is True
    assert abs(row["area_mm2"] - W * H) < 1e-6
    assert row["mass_g"] > 0


def test_a_redimension_over_nothing_is_a_skip_not_a_pass():
    """MEASURED: on a real page Stage 6 produced one dimension — the scale
    note — with value_mm None. ok:True over zero measurements is a false
    green, and this is the strongest check in the pipeline."""
    row = _checks(_ir())["redimension"]
    assert row["count"] == 0
    assert row["ok"] is None
    assert row["skipped"] == "no_driving_dimensions"


def test_redimension_names_the_dimension_that_failed():
    ir = _ir()
    ir = {**ir, "dimensions": (
        {"id": "d1", "original_text": "306", "value_mm": W, "geometry_refs": ("o1",)},
        {"id": "d3", "original_text": "φ40", "value_mm": 40.0, "geometry_refs": ("h1",)},
    )}
    row = _checks(ir)["redimension"]
    assert row["count"] == 2
    assert row["ok"] is False
    assert row["failed"] == ("d3",)
