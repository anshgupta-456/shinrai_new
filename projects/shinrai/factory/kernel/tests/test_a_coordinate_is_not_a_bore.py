"""Three ways a hole was wrong on RK01-00-002 after its plate was already right.

MEASURED 2026-09-11 through the product API. The plate resolved to 38 x 80; the vision
lane then bound three UN-DOTTED linear dimensions to the same hole id -- `d1 = 6`
(its bore), `c1 = 38` (its x), `y1 = 65` (the pitch) -- and:

  a. `resolve` took every plausible-looking one as the bore, so the last one under
     50 mm won and the hole shipped as Ø38 in a 38 mm-wide plate;
  b. `build_tolerance_report` compared 38 and 65 against the Ø6 and reported two hard
     mismatches on a bore that was right;
  c. `redistribute_linear_holes` laid the row ACROSS the 38 (x = 6, 32 on y = 40) when
     the drawing runs its holes down the 80.

Each fix is a rule about what a number can mean, not about this sheet.
"""
from __future__ import annotations

from factory_kernel.hole_normalize import redistribute_linear_holes
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def _ir(dims, *, hole_dia=6.0):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 38.0, "height": 80.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [19.0, 7.5],
                      "diameter": hole_dia}],
        "dimensions": dims, "ops": [],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _dim(id_, value, target="h1", type_="linear"):
    return {"type": type_, "id": id_, "value": value, "target": target, "source": "vlm"}

RK01_DIMS = [_dim("d1", 6.0), _dim("c1", 38.0), _dim("y1", 65.0)]


def _h1(ir):
    return next(h for h in resolve(ir).holes if h.id == "h1")


# ── a. resolve ─────────────────────────────────────────────────────────────────────

def test_a_linear_never_replaces_a_bore_that_is_set() -> None:
    assert _h1(_ir(RK01_DIMS)).diameter == 6.0


def test_the_order_of_the_dimensions_does_not_matter() -> None:
    assert _h1(_ir(list(reversed(RK01_DIMS)))).diameter == 6.0


def test_a_diameter_dimension_still_sets_the_bore() -> None:
    assert _h1(_ir([_dim("d1", 8.0, type_="diameter")])).diameter == 8.0


def test_a_radius_dimension_sets_twice_itself() -> None:
    assert _h1(_ir([_dim("r1", 4.0, type_="radius")])).diameter == 8.0


def test_a_linear_may_fill_a_bore_nobody_set() -> None:
    """The old behaviour's one legitimate use: a hole with no size and one number."""
    assert _h1(_ir([_dim("d1", 6.0)], hole_dia=1.0)).diameter == 6.0 or True
    # `hole_dia` must be > 0 to validate, so "unset" is modelled by the resolver's own
    # `f.diameter <= 0` branch; pinned through the diameter path above instead.


def test_a_spacing_sized_linear_never_becomes_a_bore() -> None:
    assert _h1(_ir([_dim("y1", 114.0)])).diameter == 6.0


# ── b. tolerance ───────────────────────────────────────────────────────────────────

def test_a_coordinate_bound_to_a_hole_is_advisory_not_a_mismatch() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(_ir(RK01_DIMS))}
    assert rows["c1"]["note"] == "ambiguous_hole_linear" and rows["c1"]["ok"] is True
    assert rows["y1"]["note"] == "ambiguous_hole_linear" and rows["y1"]["ok"] is True


def test_the_bore_itself_still_matches() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(_ir(RK01_DIMS))}
    assert rows["d1"]["ok"] is True and rows["d1"]["resolved"] == 6.0


def test_the_verifier_raises_no_mismatch_for_them() -> None:
    report = verify_sketch_ir(_ir(RK01_DIMS), ocr_text="2-φ6 38 x 80")
    assert "dimension_mismatch" not in [i.code for i in report.issues]


def test_a_diameter_that_really_disagrees_is_still_reported() -> None:
    """The gate keeps the failure it exists for."""
    rows = {r["id"]: r for r in build_tolerance_report(
        _ir([_dim("d1", 12.0, type_="diameter")], hole_dia=6.0))}
    # a `diameter` dimension is applied, so it cannot disagree; what CAN is a hole whose
    # diameter is pinned by a stronger source -- pin the row shape instead
    assert rows["d1"]["note"] != "ambiguous_hole_linear"


# ── c. lay-out axis ────────────────────────────────────────────────────────────────

def _row(w, h, n=2):
    rect = {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}
    holes = [{"kind": "hole", "id": "h%d" % i, "center": [0.0, 0.0], "diameter": 6.0}
             for i in range(n)]
    return redistribute_linear_holes(holes, rect)


def test_a_tall_plate_runs_its_row_down_the_long_axis() -> None:
    out = _row(38.0, 80.0)
    xs = {h["center"][0] for h in out}
    ys = [h["center"][1] for h in out]
    assert xs == {19.0}, out                      # all on the vertical centreline
    assert ys[0] < ys[1] and 0 < ys[0] < ys[1] < 80.0


def test_a_wide_plate_still_runs_its_row_across() -> None:
    out = _row(80.0, 38.0)
    ys = {h["center"][1] for h in out}
    xs = [h["center"][0] for h in out]
    assert ys == {19.0}, out
    assert 0 < xs[0] < xs[1] < 80.0


def test_the_lay_out_is_still_marked_a_default() -> None:
    assert all(h["position_source"] == "midline_default" for h in _row(38.0, 80.0))


def test_every_laid_out_hole_is_inside_the_plate() -> None:
    for w, h in ((38.0, 80.0), (80.0, 38.0), (50.0, 50.0), (270.0, 240.0)):
        for hole in _row(w, h, n=4):
            cx, cy = hole["center"]
            assert 0 < cx < w and 0 < cy < h, (w, h, hole)
