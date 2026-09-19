"""§11.7 flat.dxf — the blank the laser cuts, bend lines on their own layer."""
from __future__ import annotations

import ezdxf

from drawing_pipeline.cad import call
from drawing_pipeline.cad.dxf import BEND_LAYER, CUT_LAYER, OUTLINE_LAYER

IR = {
    "features": (
        {"id": "o1", "feature_type": "outline", "params": {"width_mm": 306.0, "height_mm": 50.0}},
        {"id": "h1", "feature_type": "hole_pattern",
         "params": {"count": 3, "pitch_mm": 143.0, "offset_x_mm": 10.0,
                    "offset_y_mm": 25.0, "diameter_mm": 12.0}},
        {"id": "c1", "feature_type": "cutout",
         "params": {"width_mm": 20.0, "height_mm": 10.0, "offset_x_mm": 200.0, "offset_y_mm": 25.0}},
    ),
    "dimensions": (),
}


def _entities(result):
    return tuple(result["doc"].modelspace())


def test_it_is_a_named_function():
    out = call("cad.flat_dxf", IR, sheetmetal={})
    assert out["blank_mm"][0] == 306.0


def test_the_blank_outline_is_a_closed_polyline():
    out = call("cad.flat_dxf", IR, sheetmetal={})
    rings = tuple(e for e in _entities(out) if e.dxftype() == "LWPOLYLINE"
                  and e.dxf.layer == OUTLINE_LAYER)
    assert len(rings) == 1
    assert rings[0].closed is True
    assert len(rings[0]) == 4


def test_the_flat_length_wins_over_the_formed_width():
    """The laser cuts the BLANK, not the formed part."""
    out = call("cad.flat_dxf", IR, sheetmetal={"flat_length_mm": 446.0})
    assert out["blank_mm"] == (446.0, 50.0)


def test_every_hole_in_a_pattern_is_cut():
    out = call("cad.flat_dxf", IR, sheetmetal={})
    circles = tuple(e for e in _entities(out) if e.dxftype() == "CIRCLE")
    assert len(circles) == 3
    assert all(abs(c.dxf.radius - 6.0) < 1e-9 for c in circles)
    assert {round(c.dxf.center.x) for c in circles} == {10, 153, 296}
    assert all(c.dxf.layer == CUT_LAYER for c in circles)


def test_a_cutout_is_cut_as_its_own_profile():
    out = call("cad.flat_dxf", IR, sheetmetal={})
    cuts = tuple(e for e in _entities(out) if e.dxftype() == "LWPOLYLINE"
                 and e.dxf.layer == CUT_LAYER)
    assert len(cuts) == 1


def test_bend_lines_go_on_the_bend_layer():
    """§11.7: the shop convention. The laser ignores BEND; the brake reads it."""
    out = call("cad.flat_dxf", IR, sheetmetal={
        "bends": ({"angle_deg": 90.0, "radius_mm": 3.2, "position_mm": 100.0},)})
    bends = tuple(e for e in _entities(out) if e.dxf.layer == BEND_LAYER)
    assert len(bends) == 1
    assert bends[0].dxftype() == "LINE"
    assert abs(bends[0].dxf.start.x - 100.0) < 1e-9
    assert out["bend_lines"] == 1


def test_a_bend_without_a_position_is_counted_not_guessed():
    """Drawing it at a guessed position is worse than not drawing it — the
    operator would fold there."""
    out = call("cad.flat_dxf", IR, sheetmetal={
        "bends": ({"angle_deg": 90.0, "radius_mm": 3.2},)})
    assert out["bend_lines"] == 0
    assert out["bends_without_position"] == 1
    assert tuple(e for e in _entities(out) if e.dxf.layer == BEND_LAYER) == ()


def test_the_file_round_trips_through_a_real_dxf_reader(tmp_path):
    from drawing_pipeline.cad.dxf import write

    out = call("cad.flat_dxf", IR, sheetmetal={"flat_length_mm": 446.0})
    path = write(out, tmp_path / "flat.dxf")
    again = ezdxf.readfile(path)
    layers = {layer.dxf.name for layer in again.layers}
    assert {OUTLINE_LAYER, CUT_LAYER, BEND_LAYER} <= layers
    assert len(tuple(again.modelspace())) == len(_entities(out))


def test_deliver_now_emits_a_real_flat_dxf():
    out = call("cad.deliver", {"ir": IR, "package": {"material": "SPHC", "thickness_mm": 3.2}, "cad": {}})
    assert out["artifacts"]["flat.dxf"] != ()
    assert out["artifacts"]["flat.dxf"]["blank_mm"][1] == 50.0
