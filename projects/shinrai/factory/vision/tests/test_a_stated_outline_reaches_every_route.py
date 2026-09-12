"""A boundary the FILE states outranks one a model proposed -- on every route.

MEASURED 2026-09-12 on 7098-TN. The vector lane extracted that plate's outline exactly,
wrote all six vertices to the sidecar, and the CV lane matched its prior at IoU 0.99 --
and the job still shipped an eight-segment STAIRCASE for a part whose defining feature
is a diagonal, with all three bores in the wrong place and a score of 0.20. The exact
boundary was read, written, used as a hint, and then the model was built from the
invention anyway, because that drawing goes down the hybrid VLM route while the code
turning a polygon into a profile lived in Pipeline A's binding hint.

That is the THIRD instance of one mistake in this file, and the other two are recorded
a few hundred lines apart: above `_REPAIRABLE` ("Registering an operator is not the same
as being able to reach it") and in `repair_unbuildable_geometry` ("ON EVERY ROUTE, and
that is the whole point of it living here"). A capability wired into one lane is a
capability the next drawing does not get. So it lives in the tail every route returns
through, and these tests hold it there.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import factory_pipeline
from factory_kernel.ir import parse_sketch_ir
from vector_pdf import write_outline_sidecar

#: What the drawing actually is: 338 x 210 with a diagonal and a 10 mm taper.
TRUE_POLY = [(0.2831, 0.3653), (0.7465, 0.3653), (0.7465, 0.6176),
             (0.5847, 0.6176), (0.4476, 0.7727), (0.2831, 0.7533)]
TRUE_MM = [[0, 210], [338, 210], [338, 80], [220, 80], [120, 0], [0, 10]]
#: What the VLM proposed instead -- rectilinear, no diagonal anywhere.
STAIRCASE = [[338.0, 0.0], [338.0, 130.0], [228.0, 130.0], [228.0, 210.0],
             [118.0, 210.0], [118.0, 100.0], [0.0, 100.0], [0.0, 0.0]]
OCR = "338 210 3-24.5 t6"


def _page(tmp: Path, polygon=TRUE_POLY, *, source: str = "vector_pdf") -> Path:
    page = tmp / "p1.png"
    page.write_bytes(b"not read: the sidecar beside it is")
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    write_outline_sidecar(page, polygon, (min(xs), min(ys), max(xs), max(ys)),
                          (842.0, 595.0), source=source)
    return page


def _ir(entity=None):
    entity = entity or {"kind": "path", "id": "plate", "start": [0.0, 0.0], "closed": True,
                        "segments": [{"kind": "line", "to": p} for p in STAIRCASE]}
    parsed = parse_sketch_ir({
        "units": "mm", "view": "front", "entities": [entity],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 338.0, "target": "plate.w",
             "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": 210.0, "target": "plate.h",
             "source": "ocr_callout"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [65.0, 100.0], "diameter": 24.5}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _adopt(page, ir=None):
    return factory_pipeline.adopt_stated_outline(
        ir or _ir(), cv_page=page, ocr_text=OCR, vision_degraded=False)


# ── the drawing wins ───────────────────────────────────────────────────────────────

def test_the_stated_outline_replaces_the_proposed_one(tmp_path: Path) -> None:
    got = _adopt(_page(tmp_path))
    assert got is not None, "the file states this outline; it must be adopted"
    ir, _report = got
    plate = next(e for e in ir.entities if e.id == "plate")
    assert type(plate).__name__ == "PolygonEntity"
    assert len(plate.points) == 6, plate.points


def test_it_lands_on_the_drawing(tmp_path: Path) -> None:
    ir, _ = _adopt(_page(tmp_path))
    plate = next(e for e in ir.entities if e.id == "plate")
    worst = max(max(abs(g[0] - w[0]), abs(g[1] - w[1]))
                for g, w in zip(plate.points, TRUE_MM))
    assert worst <= 0.1, (worst, plate.points)


def test_the_size_is_still_the_sheets(tmp_path: Path) -> None:
    """The loop says what the part IS. The dimensions say how big, and a traced
    boundary does not outrank read evidence."""
    ir, _ = _adopt(_page(tmp_path))
    plate = next(e for e in ir.entities if e.id == "plate")
    xs = [p[0] for p in plate.points]
    ys = [p[1] for p in plate.points]
    assert max(xs) - min(xs) == pytest.approx(338.0, abs=0.1)
    assert max(ys) - min(ys) == pytest.approx(210.0, abs=0.1)


def test_it_says_so(tmp_path: Path) -> None:
    ir, _ = _adopt(_page(tmp_path))
    assert (ir.metadata or {}).get("outline_from_vector_pdf", {}).get("points") == 6


# ── and stays quiet otherwise ──────────────────────────────────────────────────────

def test_a_bounding_box_says_nothing_a_rectangle_does_not(tmp_path: Path) -> None:
    """A sidecar whose outline did not resolve carries the bbox's four corners. Adopting
    that would swap a guess for a guess."""
    box = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)]
    assert _adopt(_page(tmp_path, box)) is None


def test_only_the_lane_whose_space_was_confirmed(tmp_path: Path) -> None:
    """`ink_faces` writes the same sidecar in its OWN space, which has not been checked
    against a real sheet. Until it is, it is not adopted."""
    assert _adopt(_page(tmp_path, TRUE_POLY, source="ink_faces")) is None


def test_no_sidecar_no_opinion(tmp_path: Path) -> None:
    bare = tmp_path / "bare.png"
    bare.write_bytes(b"x")
    assert _adopt(bare) is None
    assert factory_pipeline.adopt_stated_outline(_ir(), cv_page=None, ocr_text=OCR) is None


def test_a_real_profile_is_not_overwritten(tmp_path: Path) -> None:
    """A part that already carries a measured profile is left alone."""
    poly = {"kind": "polygon", "id": "plate", "points": TRUE_MM}
    assert _adopt(_page(tmp_path), _ir(poly)) is None


# ── on every route ─────────────────────────────────────────────────────────────────

def test_the_shared_tail_is_where_it_lives() -> None:
    """Wired into one lane it is a capability the next drawing does not get -- which is
    exactly how TN shipped a staircase while its real outline sat in the sidecar."""
    import inspect

    src = inspect.getsource(factory_pipeline.finalize_verified)
    assert "adopt_stated_outline(" in src, "every route returns through finalize_verified"
    assert src.index("adopt_stated_outline(") < src.index("repair_unbuildable_geometry("), \
        "a repair asked to fix a proposed outline answers the wrong question"


# ── and is actually GIVEN what it needs ────────────────────────────────────────────

def test_every_route_hands_the_shared_tail_its_page() -> None:
    """THE FOURTH INSTANCE, caught structurally instead of by a drawing.

    `adopt_stated_outline` reads the sidecar beside the rendered page, so with no page
    it returns at its first line. MEASURED 2026-09-12: the main VLM route called
    `finalize_verified` without `cv_page` -- on the line immediately after computing its
    report WITH that same page -- so 7098-TN reached a correctly-wired shared tail and
    got nothing from it, and the repair ran blind too.

    Being reachable is not the same as being given what you need. This asserts the call
    sites rather than trusting the next reader to notice.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(factory_pipeline))
    missing = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "finalize_verified"
        and "cv_page" not in {kw.arg for kw in node.keywords}
    ]
    assert not missing, f"finalize_verified called without cv_page at line(s) {missing}"


# ── the bores come with it ─────────────────────────────────────────────────────────

#: TN's three rings, in the page frame, alongside the outline above.
TN_BORES = [(0.3721, 0.4622, 0.0335), (0.3721, 0.6562, 0.0335), (0.6737, 0.4915, 0.0335)]
TN_HOLES_MM = {(65.0, 60.0), (65.0, 160.0), (285.0, 145.0)}
CALLOUT = "3-φ24.5 338 210 t6"


def _page_with_bores(tmp: Path, bores=TN_BORES, polygon=TRUE_POLY) -> Path:
    page = tmp / "p1.png"
    page.write_bytes(b"x")
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    write_outline_sidecar(page, polygon, (min(xs), min(ys), max(xs), max(ys)),
                          (842.0, 595.0), bores=bores)
    return page


def _holes(ir):
    return {(round(f.center[0], 1), round(f.center[1], 1))
            for f in ir.features if f.kind == "hole"}


def test_the_holes_land_where_the_file_draws_them(tmp_path: Path) -> None:
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text=CALLOUT)
    got = _holes(ir)
    assert len(got) == 3, got
    for gx, gy in got:
        assert min(max(abs(gx - tx), abs(gy - ty)) for tx, ty in TN_HOLES_MM) <= 0.2, (gx, gy)


def test_the_diameter_is_the_sheets_not_the_rings(tmp_path: Path) -> None:
    """A ring is drawn at the hole's EDGE and reads a fraction small. A printed callout
    outranks a measured edge -- the same rule slot width obeys."""
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text=CALLOUT)
    assert {f.diameter for f in ir.features if f.kind == "hole"} == {24.5}


def test_it_says_where_the_holes_came_from(tmp_path: Path) -> None:
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text=CALLOUT)
    assert (ir.metadata or {}).get("holes_from_vector_pdf") == {"count": 3, "diameter": 24.5}


def test_a_sheet_that_names_no_holes_corroborates_nothing(tmp_path: Path) -> None:
    """A drawn ring could be a washer face or a detail bubble. Without the sheet saying
    holes are there, the rings are not promoted."""
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text="338 210 t6")
    assert _holes(ir) == {(65.0, 100.0)}, "the IR's own hole is left exactly as it was"
    assert (ir.metadata or {}).get("holes_from_vector_pdf") is None


def test_a_count_that_disagrees_is_refused(tmp_path: Path) -> None:
    """Four drawn rings against a sheet saying three: something is not a hole, and
    guessing which would put a cut in the wrong place."""
    four = TN_BORES + [(0.5, 0.55, 0.0335)]
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path, four), ocr_text=CALLOUT)
    assert (ir.metadata or {}).get("holes_from_vector_pdf") is None


def test_a_diameter_that_disagrees_is_refused(tmp_path: Path) -> None:
    """Rings measuring ~24.5 mm against a sheet calling out Ø6: these are not those."""
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text="3-φ6 338 210 t6")
    assert (ir.metadata or {}).get("holes_from_vector_pdf") is None


def test_the_outline_is_still_adopted_when_the_bores_are_not(tmp_path: Path) -> None:
    """Two separate statements. Refusing the holes must not cost the boundary."""
    ir, _ = factory_pipeline.adopt_stated_outline(
        _ir(), cv_page=_page_with_bores(tmp_path), ocr_text="338 210 t6")
    plate = next(e for e in ir.entities if e.id == "plate")
    assert len(plate.points) == 6
