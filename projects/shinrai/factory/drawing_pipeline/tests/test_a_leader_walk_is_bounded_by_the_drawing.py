"""P6 — a leader walk is bounded by how long a leader line can be.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-22, and it is the cap's own consequence. `links._walk_from`
breadth-first-searches the ink skeleton out from each OCR region until it
reaches a geometry entity, bounded by `range(4000)`. Each round expands the
frontier by ONE PIXEL of radius, so that bound is 4000 px — larger than the
3425 px page. It only ever terminated early because it found something.

Before the cap, page 1 offered 3398 circle fits, so almost every walk hit
one within a few pixels and the bound never mattered: MEASURE was 85.9 s.
With the pool capped to 20 the walks find nothing and run to the bound, on
293 regions x up to 8 starts. MEASURE did not finish in TEN MINUTES.

The fix is a fact about drafting, not a tuning knob: a leader line is a
short annotation stroke, not a path across the sheet. `LEADER_REACH_MM`
bounds the radius physically, through the dpi.
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import call
from drawing_pipeline.geometry.links import (
    LEADER_MAX_NODES,
    LEADER_REACH_MM,
    leader_rounds,
)


def test_the_walk_is_bounded_in_millimetres_not_pixels():
    assert leader_rounds(200.0) == int(round(LEADER_REACH_MM * 200.0 / 25.4))
    assert leader_rounds(400.0) == pytest.approx(2 * leader_rounds(200.0), abs=1), "it scales with the dpi"


def test_the_bound_is_shorter_than_a_page():
    """4000 px at 200 dpi is 508 mm — longer than the A3 sheet it walks."""
    assert leader_rounds(200.0) < 1000
    assert LEADER_REACH_MM <= 80.0


def test_a_leader_within_reach_is_still_found():
    """The bound may not cost a real association. A short stroke from the
    text to the circle is exactly what this lane is for."""
    skel = np.full((60, 120), 255, dtype=np.uint8)
    skel[30, 20:80] = 0                      # the leader stroke
    regions = ({"id": "r1", "bbox": (10.0, 26.0, 22.0, 34.0)},)
    geometry = ({"id": "g1", "center": (82.0, 30.0), "radius": 4.0},)
    out = call("links.measure", regions, geometry, binary=skel, dpi=200.0)
    assert any(row["via"] == "leader_line" for row in out["leader_line"])


def test_a_region_with_nothing_in_reach_gives_up_quickly():
    """The case the cap created: no geometry near the text at all."""
    skel = np.full((60, 400), 255, dtype=np.uint8)
    skel[30, 20:380] = 0
    regions = ({"id": "r1", "bbox": (10.0, 26.0, 22.0, 34.0)},)
    out = call("links.measure", regions, (), binary=skel, dpi=200.0)
    assert out["leader_line"] == ()


def test_the_walk_is_bounded_on_a_connected_skeleton():
    """THE RADIUS BOUND ALONE IS NOT ENOUGH, and this test is how that was
    found: on a skeleton connected across the sheet, a 472-round search
    still reaches every pixel inside that radius — hundreds of thousands
    of nodes, in Python, per start, per region. `LEADER_MAX_NODES` is the
    second bound, and it is the one that binds on a dense CAD page."""
    import time

    assert LEADER_MAX_NODES <= 5000
    skel = np.full((600, 600), 255, dtype=np.uint8)
    skel[::3, :] = 0
    skel[:, ::3] = 0
    regions = tuple({"id": f"r{i}", "bbox": (10.0 + i, 10.0, 22.0 + i, 20.0)} for i in range(20))
    geometry = ({"id": "far", "center": (590.0, 590.0), "radius": 2.0},)
    started = time.perf_counter()
    call("links.measure", regions, geometry, binary=skel, dpi=200.0)
    assert time.perf_counter() - started < 30.0


def test_the_frontier_holds_each_node_once():
    """THE DEFECT THE BOUND EXPOSED. `seen` was updated only after a whole
    BFS ring was built, so a node reachable from three frontier cells
    entered the frontier three times and the next round expanded all
    three. Every bound expressed in visited NODES failed to bind, because
    `seen` is a set and grew slowly while the frontier multiplied.

    MEASURED: one walk on the skeleton below went from NOT FINISHING in
    110 seconds to 0.05 s."""
    from drawing_pipeline.geometry.links import _expand

    skel = np.zeros((5, 5), dtype=bool)
    skel[1:4, 1:4] = True
    seen = {(2, 2)}
    fresh = _expand(skel, ((2, 2),), seen, 5, 5)
    assert len(fresh) == len(set(fresh)), "a node entered the ring twice"
    assert set(fresh) <= seen, "a node was handed out without being claimed"
