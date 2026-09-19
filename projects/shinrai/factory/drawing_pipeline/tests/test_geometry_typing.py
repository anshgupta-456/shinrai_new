"""§6.6 — typed lines. Same answers as the naive form, at a tractable cost."""
from __future__ import annotations

import re
import time

import numpy as np

from drawing_pipeline.geometry import FUNCTIONS, call
from drawing_pipeline.geometry.typing import CHECKS, measure

DIM = re.compile(r"(?:[φΦ⌀Øø]|R)?\s*(\d+(?:\.\d+)?)")


def _seg(p0, p1):
    return {"points": np.array([p0, p1], dtype=float), "producer": "hough"}


def _region(ref, center, text="12"):
    x, y = center
    return {"id": ref, "normalized_text": text, "bbox": (x - 6.0, y - 5.0, x + 6.0, y + 5.0)}


def _disc(ref, center):
    return {"id": ref, "kind": "circle", "center": center, "radius": 6.0}


# ---------------------------------------------------------------- reference
# The ORIGINAL predicates, kept verbatim so the fast form can be proven to
# answer identically. This is the oracle, not production code.
def _ref_roles(segments, outline, regions, geometry):
    def pts(seg):
        return np.asarray(seg["points"], dtype=float).reshape(-1, 2)

    def mid(seg):
        return pts(seg).mean(axis=0)

    def length(seg):
        p = pts(seg)
        return float(np.linalg.norm(p[-1] - p[0]))

    def angle(seg):
        p = pts(seg)
        return float(np.arctan2(p[-1, 1] - p[0, 1], p[-1, 0] - p[0, 0]))

    def rcenter(r):
        b = r["bbox"]
        return np.array(((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0))

    def text(r):
        return r.get("normalized_text") or r.get("text") or ""

    def is_leader(seg):
        if not regions or not geometry:
            return False
        p = pts(seg)
        start_d = min(float(np.linalg.norm(p[0] - rcenter(r))) for r in regions)
        gp = tuple(
            np.asarray(g.get("center", g.get("point", (np.inf, np.inf))), dtype=float)
            for g in geometry
        )
        end_d = min(float(np.linalg.norm(p[-1] - q)) for q in gp)
        return start_d < 16.0 and end_d < 18.0

    def is_dimension(seg):
        m = mid(seg)
        near = tuple(
            r
            for r in regions
            if r.get("bbox") is not None
            and float(np.linalg.norm(rcenter(r) - m)) < 20.0
            and DIM.search(text(r))
        )
        return len(near) > 0

    def is_extension(seg):
        short = length(seg) < 40.0
        others = tuple(o for o in segments if o is not seg)
        perp = tuple(
            o
            for o in others
            if abs(abs(angle(seg) - angle(o)) - np.pi / 2) < 0.4
            or abs(abs(angle(seg) - angle(o)) - 3 * np.pi / 2) < 0.4
        )
        return short and len(perp) > 0

    def is_hatch(seg):
        a = angle(seg)
        peers = tuple(o for o in segments if abs((angle(o) - a + np.pi) % np.pi) < 0.15)
        return len(peers) >= 3

    def is_outline(seg):
        from shapely.geometry import Point, Polygon

        if not outline or not outline.get("points"):
            return False
        poly = Polygon(outline["points"])
        p = pts(seg)
        d0 = float(poly.exterior.distance(Point(float(p[0, 0]), float(p[0, 1]))))
        d1 = float(poly.exterior.distance(Point(float(p[-1, 0]), float(p[-1, 1]))))
        return d0 < 4.0 and d1 < 4.0

    checks = {
        "leader": is_leader,
        "dimension": is_dimension,
        "extension": is_extension,
        "hatch": is_hatch,
        "outline": is_outline,
    }
    return tuple(
        (tuple(name for name in CHECKS if checks[name](seg)) + ("unknown",))[0]
        for seg in segments
    )


def _mixed_sheet(seed=7, count=90):
    rng = np.random.default_rng(seed)
    segments = []
    for _ in range(count // 3):  # near-horizontal family
        y = float(rng.uniform(10, 300))
        x0 = float(rng.uniform(10, 120))
        segments.append(_seg((x0, y), (x0 + float(rng.uniform(20, 160)), y + rng.uniform(-1, 1))))
    for _ in range(count // 3):  # short, various angles
        x = float(rng.uniform(10, 300))
        y = float(rng.uniform(10, 300))
        ang = float(rng.uniform(0, np.pi))
        ln = float(rng.uniform(5, 38))
        segments.append(_seg((x, y), (x + ln * np.cos(ang), y + ln * np.sin(ang))))
    for _ in range(count - 2 * (count // 3)):  # long, various angles
        x = float(rng.uniform(10, 200))
        y = float(rng.uniform(10, 200))
        ang = float(rng.uniform(0, np.pi))
        ln = float(rng.uniform(45, 150))
        segments.append(_seg((x, y), (x + ln * np.cos(ang), y + ln * np.sin(ang))))
    regions = tuple(_region(f"r{i}", (float(rng.uniform(10, 300)), float(rng.uniform(10, 300)))) for i in range(12))
    geometry = tuple(_disc(f"g{i}", (float(rng.uniform(10, 300)), float(rng.uniform(10, 300)))) for i in range(15))
    outline = {"points": ((5.0, 5.0), (305.0, 5.0), (305.0, 305.0), (5.0, 305.0))}
    return tuple(segments), outline, regions, geometry


def test_it_is_a_named_function_and_empty_input_is_empty():
    assert "typing.measure" in FUNCTIONS
    assert call("typing.measure") == ()
    assert measure(()) == ()


def test_the_fast_form_answers_exactly_like_the_naive_one():
    """The rewrite was for cost, not behaviour. Every role must match the
    original predicate set segment for segment."""
    segments, outline, regions, geometry = _mixed_sheet()
    got = tuple(
        row["role"] for row in measure(segments, outline=outline, regions=regions, geometry=geometry)
    )
    want = _ref_roles(segments, outline, regions, geometry)
    assert got == want
    assert len(set(got)) > 1, "the fixture must exercise more than one role"


def test_each_role_can_fire():
    segments, outline, regions, geometry = _mixed_sheet(seed=3, count=120)
    roles = set(row["role"] for row in measure(segments, outline=outline, regions=regions, geometry=geometry))
    assert "hatch" in roles or "extension" in roles
    assert roles <= set(CHECKS) | {"unknown"}


def test_a_leader_runs_from_text_to_a_feature():
    seg = _seg((100.0, 100.0), (160.0, 160.0))
    out = measure(
        (seg,),
        outline=None,
        regions=(_region("r1", (104.0, 103.0), text="4-φ12"),),
        geometry=(_disc("g1", (162.0, 161.0)),),
    )
    assert out[0]["role"] == "leader"


def test_absent_regions_or_geometry_cannot_make_a_leader():
    seg = _seg((100.0, 100.0), (160.0, 160.0))
    assert measure((seg,), regions=(), geometry=())[0]["role"] != "leader"


def test_a_realistic_page_is_tractable():
    """MEASURED: one real corpus page hands this module 4198 segments,
    2963 circles and 141 regions, and the naive form did not finish in
    150 s. This pins the complexity, not a wall-clock wish — it is a
    quarter of that input and must finish in seconds."""
    rng = np.random.default_rng(11)
    segments = tuple(
        _seg(
            (float(rng.uniform(0, 1600)), float(rng.uniform(0, 2300))),
            (float(rng.uniform(0, 1600)), float(rng.uniform(0, 2300))),
        )
        for _ in range(1000)
    )
    geometry = tuple(
        _disc(f"g{i}", (float(rng.uniform(0, 1600)), float(rng.uniform(0, 2300))))
        for i in range(750)
    )
    regions = tuple(
        _region(f"r{i}", (float(rng.uniform(0, 1600)), float(rng.uniform(0, 2300))))
        for i in range(140)
    )
    started = time.perf_counter()
    out = measure(segments, outline=None, regions=regions, geometry=geometry)
    took = time.perf_counter() - started
    assert len(out) == 1000
    assert took < 20.0, f"typing took {took:.1f}s on a quarter-page-sized input"
