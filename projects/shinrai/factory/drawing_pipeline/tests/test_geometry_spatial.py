"""§6.7 / 5c — rectangular equal circles are relations, never a hole pattern."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.engine import measure as keep
from drawing_pipeline.geometry.spatial import measure


def _ring(center, radius, n=60):
    theta = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def _span(p0, p1, n=40):
    t = np.linspace(0.0, 1.0, n)
    return np.asarray(p0, dtype=float) + t[:, None] * (
        np.asarray(p1, dtype=float) - np.asarray(p0, dtype=float)
    )


def test_four_equal_circles_are_relations_not_a_pattern():
    corners = ((20.0, 20.0), (80.0, 20.0), (20.0, 70.0), (80.0, 70.0))
    entities = keep(
        tuple(
            {"kind": "circle", "points": _ring(c, 6.0), "producer": "hough"}
            for c in corners
        )
    )
    out = measure(entities=entities)
    types = tuple(rel["type"] for rel in out["relations"])
    assert "same_radius" in types
    assert "rectangular_arrangement" in types
    assert "equal_spacing" in types
    assert not any("pattern" in rel["type"] for rel in out["relations"])
    joined = " ".join(types)
    assert "hole_pattern" not in joined
    assert "hole pattern" not in joined
    assert "near" in types


def test_circle_inside_outline_is_a_shapely_predicate():
    entities = keep(
        ({"kind": "circle", "points": _ring((50.0, 50.0), 6.0), "producer": "hough"},)
    )
    outline = ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0))
    out = measure(entities=entities, outline=outline)
    types = tuple(rel["type"] for rel in out["relations"])
    assert "inside" in types


def test_ruled_grid_lines_have_low_residual():
    horizontals = tuple(_span((10.0, y), (90.0, y)) for y in (20.0, 50.0, 80.0))
    verticals = tuple(_span((x, 10.0), (x, 90.0)) for x in (20.0, 50.0, 80.0))
    seeds = tuple({"points": pts, "producer": "hough"} for pts in horizontals + verticals)
    out = measure(line_seeds=seeds)
    assert len(out["lines"]) == 6
    assert all(line["residual"] < 1.0 for line in out["lines"])
    assert out["vanishing"] != ()


PCD_CENTER = (200.0, 200.0)
PCD_RADIUS = 100.0


def _bolt_circle(angles_deg, radius=8.0):
    """Holes placed at MEASURED angles on one bolt circle."""
    return tuple(
        {
            "id": f"h{index}",
            "kind": "circle",
            "ok": True,
            "center": (
                PCD_CENTER[0] + PCD_RADIUS * np.cos(np.radians(angle)),
                PCD_CENTER[1] + PCD_RADIUS * np.sin(np.radians(angle)),
            ),
            "radius": radius,
        }
        for index, angle in enumerate(angles_deg, 1)
    )


def _concentric_of(out):
    found = tuple(rel for rel in out["relations"] if rel["type"] == "concentric")
    return (found + (None,))[0]


def test_a_uniform_bolt_circle_is_concentric_with_its_centre_measured():
    out = measure(entities=_bolt_circle((0.0, 60.0, 120.0, 180.0, 240.0, 300.0)))
    rel = _concentric_of(out)
    assert rel is not None
    assert abs(rel["center_px"][0] - PCD_CENTER[0]) < 0.5
    assert abs(rel["center_px"][1] - PCD_CENTER[1]) < 0.5
    assert abs(rel["pcd_radius_px"] - PCD_RADIUS) < 0.5
    assert rel["pattern_class"] == "uniform_angular"
    assert rel["angles_uniform"] is True
    assert len(rel["members"]) == 6


def test_a_non_uniform_bolt_circle_keeps_the_angles_it_measured():
    """§9.0.3 R5 — F010_p01 is 9 holes at mixed 23/45°. PCD solving
    downstream assumes equal division; these angles are the reason it
    must not. Derive them from the count (360/9 = 40°) and this goes red."""
    drawn = (0.0, 23.0, 68.0, 91.0, 136.0, 159.0, 204.0, 227.0, 272.0)
    rel = _concentric_of(measure(entities=_bolt_circle(drawn)))
    assert rel is not None
    assert rel["pattern_class"] == "non_uniform_angular"
    assert rel["angles_uniform"] is False
    measured = tuple(member["angle_deg"] for member in rel["members"])
    assert all(abs(got - want) < 0.5 for got, want in zip(measured, drawn))
    derived = tuple(index * 360.0 / len(drawn) for index in range(len(drawn)))
    assert not all(abs(got - want) < 0.5 for got, want in zip(measured, derived))
    assert sorted(rel["gaps_deg"])[:4] == [23.0, 23.0, 23.0, 23.0]


def test_a_bolt_circle_with_an_opening_is_partial_not_non_uniform():
    rel = _concentric_of(measure(entities=_bolt_circle((0.0, 20.0, 40.0, 60.0))))
    assert rel is not None
    assert rel["pattern_class"] == "partial_circular"
    assert rel["angular_coverage_deg"] == 60.0


def test_three_holes_are_never_concentric_evidence():
    """A circle through three points is a tautology, not evidence."""
    assert _concentric_of(measure(entities=_bolt_circle((0.0, 120.0, 240.0)))) is None


def test_scattered_holes_do_not_lie_on_a_bolt_circle():
    scattered = tuple(
        {"id": f"h{i}", "kind": "circle", "ok": True, "center": c, "radius": 8.0}
        for i, c in enumerate(((20.0, 20.0), (300.0, 40.0), (150.0, 130.0), (40.0, 280.0)), 1)
    )
    assert _concentric_of(measure(entities=scattered)) is None


def test_concentric_is_a_relation_and_never_says_pattern_in_its_type():
    out = measure(entities=_bolt_circle((0.0, 60.0, 120.0, 180.0, 240.0, 300.0)))
    types = tuple(rel["type"] for rel in out["relations"])
    assert "concentric" in types
    assert not any("hole_pattern" in name for name in types)


def test_blank_page_and_one_direction_are_empty():
    blank = np.full((80, 80), 255, dtype=np.uint8)
    empty = measure(binary=blank)
    assert empty["lines"] == ()
    assert empty["relations"] == ()
    assert empty["vanishing"] == ()
    one_way = measure(line_seeds=({"points": _span((0.0, 10.0), (40.0, 10.0))},))
    assert one_way["vanishing"] == ()


VOCABULARY = (
    "near",
    "inside",
    "intersects",
    "touches",
    "aligned",
    "collinear",
    "same_radius",
    "same_orientation",
    "equal_spacing",
    "rectangular_arrangement",
    "concentric",
    "symmetric_candidate",
)


def _disc(ref, center, radius=8.0):
    return {"id": ref, "kind": "circle", "ok": True, "center": center, "radius": radius}


def _types(out):
    return tuple(rel["type"] for rel in out["relations"])


def _of_type(out, name):
    return tuple(rel for rel in out["relations"] if rel["type"] == name)


def test_a_column_of_holes_shares_a_coordinate():
    out = measure(entities=tuple(_disc(f"h{i}", (100.0, 20.0 + i * 40.0)) for i in range(3)))
    found = _of_type(out, "aligned")
    assert len(found) == 1
    assert found[0]["axis"] == "x"
    assert found[0]["geometry_refs"] == ("h0", "h1", "h2")


def test_a_diagonal_row_is_collinear_at_any_angle():
    out = measure(entities=tuple(_disc(f"h{i}", (20.0 + i * 30.0, 20.0 + i * 30.0)) for i in range(4)))
    found = _of_type(out, "collinear")
    assert len(found) == 1, "one row is one relation, not one per pair"
    assert set(found[0]["geometry_refs"]) == {"h0", "h1", "h2", "h3"}


def test_tangent_circles_touch_and_overlapping_ones_intersect():
    tangent = measure(entities=(_disc("a", (0.0, 0.0), 10.0), _disc("b", (20.0, 0.0), 10.0)))
    assert _of_type(tangent, "touches")
    assert _of_type(tangent, "intersects") == ()
    assert abs(_of_type(tangent, "touches")[0]["gap_px"]) < 1e-6

    crossing = measure(entities=(_disc("a", (0.0, 0.0), 10.0), _disc("b", (12.0, 0.0), 10.0)))
    assert _of_type(crossing, "intersects")
    assert _of_type(crossing, "touches") == ()

    apart = measure(entities=(_disc("a", (0.0, 0.0), 10.0), _disc("b", (60.0, 0.0), 10.0)))
    assert _of_type(apart, "touches") == ()
    assert _of_type(apart, "intersects") == ()


def test_parallel_lines_share_an_orientation():
    seeds = tuple({"points": _span((10.0, y), (90.0, y))} for y in (20.0, 50.0, 80.0))
    out = measure(line_seeds=seeds)
    found = _of_type(out, "same_orientation")
    assert len(found) == 1
    assert len(found[0]["geometry_refs"]) == 3


def test_a_direction_either_side_of_zero_is_one_orientation():
    """179.5 and 0.3 degrees are the same direction. Fold to [0,180) and
    stop there and this splits into two clusters."""
    seeds = (
        {"points": _span((10.0, 20.0), (90.0, 20.4))},
        {"points": _span((10.0, 60.0), (90.0, 59.6))},
    )
    out = measure(line_seeds=seeds)
    found = _of_type(out, "same_orientation")
    assert len(found) == 1
    assert len(found[0]["geometry_refs"]) == 2


def test_a_mirror_symmetric_hole_set_is_a_candidate():
    outline = ((0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0))
    holes = (
        _disc("h1", (50.0, 30.0)),
        _disc("h2", (150.0, 30.0)),
        _disc("h3", (50.0, 70.0)),
        _disc("h4", (150.0, 70.0)),
    )
    found = _of_type(measure(entities=holes, outline=outline), "symmetric_candidate")
    assert found
    assert all(item["score_px"] <= 2.0 for item in found)
    assert found[0]["centroid_px"] == (100.0, 50.0)


def test_an_asymmetric_hole_set_is_not_a_candidate():
    outline = ((0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0))
    holes = (_disc("h1", (50.0, 30.0)), _disc("h2", (150.0, 30.0)), _disc("h3", (62.0, 70.0)))
    assert _of_type(measure(entities=holes, outline=outline), "symmetric_candidate") == ()


def test_the_whole_6_7_vocabulary_is_reachable():
    """§6.7 names twelve relations. A name no producer can emit is a gap
    the ledger cannot show, so every one of them must fire on SOME input.
    No single drawing carries all twelve — a tangent pair and a bolt
    circle are different sheets — so the union over scenarios is the
    honest form of this check."""
    outline = ((0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0))
    square = (
        _disc("h1", (50.0, 30.0)),
        _disc("h2", (150.0, 30.0)),
        _disc("h3", (50.0, 70.0)),
        _disc("h4", (150.0, 70.0)),
    )
    column = tuple(_disc(f"c{i}", (100.0, 20.0 + i * 30.0)) for i in range(3))
    tangent = (_disc("t1", (0.0, 0.0), 10.0), _disc("t2", (20.0, 0.0), 10.0))
    crossing = (_disc("x1", (0.0, 0.0), 10.0), _disc("x2", (12.0, 0.0), 10.0))
    bolt = tuple(
        _disc(f"b{i}", (100.0 + 40.0 * np.cos(np.radians(a)), 50.0 + 40.0 * np.sin(np.radians(a))))
        for i, a in enumerate((0.0, 85.0, 180.0, 265.0))
    )
    lines = tuple({"points": _span((10.0, y), (190.0, y))} for y in (12.0, 88.0))

    seen = set()
    seen |= set(_types(measure(entities=square, outline=outline, line_seeds=lines)))
    seen |= set(_types(measure(entities=column)))
    seen |= set(_types(measure(entities=tangent)))
    seen |= set(_types(measure(entities=crossing)))
    seen |= set(_types(measure(entities=bolt)))
    missing = tuple(name for name in VOCABULARY if name not in seen)
    assert missing == (), f"unreachable relation names: {missing}"


def test_a_huge_circle_pool_is_bounded_and_says_so():
    """A real hand-drawn fax page yields 2963 circles from `holes.py`, and
    the all-pairs line search over that is 4.4M proposals each scanning
    2963 points — a hang, not a measurement. The bound is reported IN the
    relation list, so a reader can see what was not computed."""
    from drawing_pipeline.geometry.spatial import MAX_RELATION_POOL

    many = tuple(
        _disc(f"h{i}", (float(i % 60) * 11.0, float(i // 60) * 11.0), 3.0)
        for i in range(MAX_RELATION_POOL + 1)
    )
    out = measure(entities=many)
    note = _of_type(out, "relations_bounded")
    assert len(note) == 1
    assert note[0]["pool"] == MAX_RELATION_POOL + 1
    assert note[0]["limit"] == MAX_RELATION_POOL
    assert "collinear" in note[0]["skipped"]
    assert "symmetric_candidate" in note[0]["skipped"]
    assert _of_type(out, "collinear") == ()
    assert _of_type(out, "near"), "the KD-tree-bounded relations still run"


def test_a_pool_under_the_bound_is_not_bounded():
    out = measure(entities=tuple(_disc(f"h{i}", (100.0, 20.0 + i * 40.0)) for i in range(3)))
    assert _of_type(out, "relations_bounded") == ()
    assert _of_type(out, "collinear")
