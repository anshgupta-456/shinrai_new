"""MEASURE finishes on a dense CAD page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-21 on `143-260302-5738-NGN-HX` page 1 (2385x3425, 293 OCR
rows, 3398 circle fits). The pipeline ran 42.7 minutes at >100 % CPU with the
readers idle and produced no IR. Instrumenting `page.measure` itself:

    annotations   224.7 s   45 %
    links         115.7 s   23 %
    arrows         49.2 s
    split          37.1 s
    components     31.7 s
    holes          16.9 s
    TOTAL         500.2 s   per page

Two of them are 68 % of the stage and both are accidents of implementation,
not of the work:

`annotations._components` called `np.where(labels == index)` TWICE for every
component, and each call scans the whole 8.2-megapixel label image. A
greyscale scan promoted to RGB makes every ink pixel "dark", so the redaction
producer alone raises thousands of components — roughly 82 billion element
comparisons for bounding boxes OpenCV already computed in the same pass.

`links._nearest_geom` SORTED all 3398 entities to take the first, once per
region, with a Python distance call per comparison. It needs the minimum.

Neither change alters an answer. This file pins both the answer and the cost,
because a correctness test cannot tell you the stage stopped terminating.
"""
from __future__ import annotations

import time

import numpy as np
import pytest

from drawing_pipeline.geometry import call


def _annotated_page(n_marks=1200, shape=(1600, 2000)):
    """Many small coloured marks — the shape that made the cost explode."""
    page = np.full(shape + (3,), 255, dtype="uint8")
    for i in range(n_marks):
        y = 10 + (i // 40) * 26
        x = 10 + (i % 40) * 48
        page[y:y + 9, x:x + 14] = (220, 220, 40) if i % 2 else (220, 40, 40)
    return page


# --- annotations: the answer -----------------------------------------------

def test_colour_is_still_read_as_evidence():
    page = np.full((80, 120, 3), 255, dtype="uint8")
    page[10:30, 10:40] = (220, 220, 40)          # yellow highlighter
    page[40:60, 60:100] = (220, 40, 40)          # red correction
    out = call("annotations.measure", page, regions=(), geometry=())["annotations"]
    kinds = {row["type"] for row in out}
    assert "customer_emphasis" in kinds
    assert "correction" in kinds


def test_an_annotation_still_names_the_regions_it_covers():
    page = np.full((80, 120, 3), 255, dtype="uint8")
    page[10:30, 10:40] = (220, 220, 40)
    regions = (
        {"id": "ocr_on", "bbox": (12.0, 12.0, 30.0, 26.0)},      # inside the mark
        {"id": "ocr_off", "bbox": (60.0, 60.0, 90.0, 74.0)},     # nowhere near
    )
    out = call("annotations.measure", page, regions=regions, geometry=())["annotations"]
    mark = next(row for row in out if row["type"] == "customer_emphasis")
    assert "ocr_on" in mark["covers"]
    assert "ocr_off" not in mark["covers"]


def test_the_bbox_is_the_mark():
    page = np.full((80, 120, 3), 255, dtype="uint8")
    page[10:30, 10:40] = (220, 40, 40)
    mark = call("annotations.measure", page, regions=(), geometry=())["annotations"][0]
    assert mark["bbox"] == pytest.approx((10.0, 10.0, 40.0, 30.0), abs=1.0)


# --- annotations: the cost --------------------------------------------------

def test_annotations_does_not_rescan_the_page_per_component():
    """224.7 s on one page. The bound is deliberately loose — this catches a
    return to O(components x pixels), not a 20 % drift."""
    page = _annotated_page()
    started = time.perf_counter()
    out = call("annotations.measure", page, regions=(), geometry=())["annotations"]
    elapsed = time.perf_counter() - started
    assert len(out) >= 900, "the fixture stopped exercising many components"
    assert elapsed < 6.0, f"annotations took {elapsed:.1f}s on 1200 marks (was 38.4s)"


# --- links: the answer and the cost ----------------------------------------

def _regions(n):
    return tuple(
        {"id": f"ocr_{i:04d}", "text": "12", "normalized_text": "12",
         "bbox": (float(i % 40) * 20, float(i // 40) * 20, float(i % 40) * 20 + 14, float(i // 40) * 20 + 12)}
        for i in range(n)
    )


def _holes(n):
    return tuple(
        {"id": f"h{i}", "kind": "circle", "center": (float(i % 60) * 15, float(i // 60) * 15),
         "radius": 6.0}
        for i in range(n)
    )


def test_the_nearest_geometry_is_still_the_nearest():
    """`sorted(...)[:1]` became `min(...)`. Stable sort returns the first
    minimum and so does `min`, so the answer may not move."""
    regions = ({"id": "ocr_1", "bbox": (100.0, 100.0, 110.0, 110.0)},)
    geometry = (
        {"id": "far", "center": (900.0, 900.0)},
        {"id": "near", "center": (105.0, 112.0)},
        {"id": "mid", "center": (300.0, 300.0)},
    )
    out = call("links.measure", regions, geometry)
    prox = tuple(row for row in out["proximity"])
    assert prox and prox[0]["geometry_refs"] == ("near",)


def test_links_is_bounded_at_real_page_scale():
    """115.7 s on 293 regions x 3398 holes, because every region SORTED the
    whole geometry list to take one element."""
    regions, geometry = _regions(300), _holes(3400)
    started = time.perf_counter()
    out = call("links.measure", regions, geometry)
    elapsed = time.perf_counter() - started
    assert len(out["proximity"]) == len(regions)
    assert elapsed < 3.0, f"links took {elapsed:.1f}s at real page scale (was 8.4s here, 115.7s live)"


# --- arrows: the answer and the cost ---------------------------------------

def _arrow_page(n_marks=700, shape=(1400, 1800)):
    page = np.full(shape, 255, dtype="uint8")
    for i in range(n_marks):
        y = 12 + (i // 35) * 26
        x = 12 + (i % 35) * 48
        page[y:y + 5, x:x + 9] = 0          # small, elongated, solid — arrow-shaped
    return page


def _segments(n=1200):
    return tuple(
        {"points": ((float(i % 35) * 48 + 12, float(i // 35) * 26 + 12),
                    (float(i % 35) * 48 + 30, float(i // 35) * 26 + 12))}
        for i in range(n)
    )


def test_an_arrowhead_beside_a_line_end_is_still_found():
    page = np.full((60, 120), 255, dtype="uint8")
    page[20:25, 30:39] = 0
    segs = ({"points": ((34.0, 22.0), (90.0, 22.0))},)
    assert call("arrows.measure", page, segments=segs), "the arrowhead was lost"


def test_an_arrowhead_far_from_every_line_is_not_an_arrow():
    page = np.full((60, 120), 255, dtype="uint8")
    page[20:25, 30:39] = 0
    segs = ({"points": ((200.0, 200.0), (260.0, 200.0))},)
    assert call("arrows.measure", page, segments=segs) == ()


def test_arrows_reuses_the_components_it_is_given():
    """`measure` called `components_measure` again — 18.6 s that
    `page.measure` had already paid on the same pixels."""
    page = _arrow_page(40, (300, 400))
    comps = call("components.measure", page)
    with_given = call("arrows.measure", page, segments=_segments(40), components=comps)
    without = call("arrows.measure", page, segments=_segments(40))
    assert with_given == without, "passing components changed the answer"


def test_arrows_is_bounded_at_real_page_scale():
    """39.8 s on one page: `_near_end` rebuilt the whole endpoint list for
    every candidate component, and `measure` recomputed the components."""
    page, segs = _arrow_page(), _segments()
    comps = call("components.measure", page)
    started = time.perf_counter()
    call("arrows.measure", page, segments=segs, components=comps)
    elapsed = time.perf_counter() - started
    assert elapsed < 3.0, f"arrows took {elapsed:.1f}s at real page scale"


def test_split_reuses_the_components_it_is_given():
    """The third place the same duplication was found. `page.measure`
    computes the components, then `split` recomputed them on the same
    pixels — 18 s of a 28 s call."""
    page = _arrow_page(60, (400, 500))
    comps = call("components.measure", page)
    assert call("split.measure", page, components=comps) == call("split.measure", page)


def test_the_skeleton_walk_indexes_the_geometry_once():
    """SURVIVED MUTANT: rebuilding the hit index per skeleton node left every
    test green, because none of them ran `_trace` at scale. `_geom_hit`
    scanned all 3398 entities for EVERY node of a BFS bounded at 4000 steps,
    per start, per region — that was 94.7 s of a 233 s MEASURE."""
    import cv2

    page = np.full((900, 1200), 255, dtype="uint8")
    for i in range(60):                       # ink for the skeleton to walk
        cv2.line(page, (40, 20 + i * 14), (1150, 20 + i * 14), 0, 1)
    regions = _regions(120)
    geometry = _holes(1500)
    started = time.perf_counter()
    out = call("links.measure", regions, geometry, binary=page)
    elapsed = time.perf_counter() - started
    assert "leader_line" in out
    # MEASURED on this fixture: indexed 1.42 s, rebuilt-per-node 6.4 s. The
    # first bound here was 20 s, which distinguished nothing — it only went
    # red while an unrelated mutant was also slowing the run.
    assert elapsed < 3.5, f"the traced walk took {elapsed:.1f}s (indexed is ~1.4s)"


def test_the_pool_hands_its_components_to_every_producer_that_needs_them():
    """SURVIVED MUTANTS: dropping `components=` from the arrows and split
    calls changed no answer — it only made `page.measure` recompute the same
    connected components a third and fourth time, 18 s each. Wiring, so it
    is pinned as wiring."""
    import inspect

    import drawing_pipeline.geometry.page as mod

    src = inspect.getsource(mod)
    assert src.count("components_measure(page)") == 1, "the components are computed more than once"
    assert "split_measure(page, components=components)" in src
    assert "arrows_measure(inked, segments=line_seeds, components=components)" in src
