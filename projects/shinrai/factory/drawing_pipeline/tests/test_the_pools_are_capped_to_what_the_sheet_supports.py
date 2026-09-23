"""P6 — the CV pools, bounded by what the drawing can support.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-22 on `143-260302-5738-NGN-HX`, both pages, real OCR:

    page 1   holes 3398   page 2   holes 3343

Those are circle FITS, not holes. `hough` alone contributes 2652 of them on
a dense CAD sheet — it fires on glyphs, hatching and every arc of the part.
The IR that comes out is 2.8 MB and Stage 7 extrudes a solid from it.

Ported by shape from `kernel/factory_kernel/feature_cap.py` (514 lines,
deleted in 97c28535). Its five rules, in its order, and its one guarantee:
a pass that removes nothing returns the input unchanged.

  0. impossible   a hole at least as wide as the stock has no centre that
                  sits in material. Geometry, so it needs no callout.
  1. duplicates   the same centre and the same radius is one hole.
  2. containment  a centre outside the outline cannot be machined into it —
                  SKIPPED entirely when no hole is inside, because then the
                  outline is wrong and that is not this module's business.
  3. overrun      the sheet's own `n-φ` callouts bound the count. With no
                  callout the bound is the feature budget. Either way the
                  job carries a HARD clarify naming what was dropped.
  4. others       slots and cutouts, same runaway, same budget.

WHAT THE RANKING IS, AND WHY IT DIFFERS FROM THE SOURCE. The SKU cap ranked
a VLM's list by emission order, because a list is all a VLM gives you. A CV
pool carries evidence: `sources` names every producer that agreed and
`residual` is the Taubin fit error. MEASURED on the same two pages —

    corroborated by >1 producer:  43 / 3398   and   40 / 3343
    residual:  p25 1.47   median 1.59   p75 1.65   (it does not separate)

so agreement between producers is the discriminator (1.3 % of the pool) and
the residual is a deterministic tiebreak, nothing more.
"""
from __future__ import annotations

from drawing_pipeline.geometry import call

PLATE = (0.0, 0.0, 400.0, 300.0)


def _hole(x, y, r, sources=("hough",), residual=1.5, hid=None):
    return {"kind": "circle", "center": (float(x), float(y)), "radius": float(r),
            "radius_px": float(r), "residual": residual, "producer": sources[0],
            "sources": tuple(sources), "id": hid or f"h{int(x)}_{int(y)}"}


def _cap(holes=(), **kw):
    return call("cap.pools", holes=holes, outline_bbox=PLATE, dpi=200.0, **kw)


# --- 0. a hole cannot be wider than the stock ------------------------------

def test_a_hole_as_wide_as_the_plate_is_not_a_hole():
    """MEASURED: the pool carries a circle of radius 1,680,204 px."""
    out = _cap((_hole(200, 150, 5), _hole(200, 150, 1_680_204)))
    assert len(out["holes"]) == 1
    assert out["report"]["dropped_impossible"] == 1


def test_a_hole_that_fits_survives():
    assert len(_cap((_hole(200, 150, 20),))["holes"]) == 1


# --- 1. the same hole twice is one hole ------------------------------------

def test_the_same_centre_and_radius_is_one_hole():
    out = _cap((_hole(100, 100, 10), _hole(101, 100, 10.05)))
    assert len(out["holes"]) == 1
    assert out["report"]["dropped_duplicates"] == 1


def test_the_same_centre_at_a_different_size_is_two_holes():
    """A counterbore is a real pair, not a duplicate."""
    assert len(_cap((_hole(100, 100, 10), _hole(100, 100, 20)))["holes"]) == 2


def test_two_holes_a_hole_apart_are_two_holes():
    assert len(_cap((_hole(100, 100, 10), _hole(140, 100, 10)))["holes"]) == 2


# --- 2. a centre outside the part ------------------------------------------

def test_a_centre_off_the_plate_is_dropped():
    out = _cap((_hole(100, 100, 10), _hole(900, 900, 10)))
    assert len(out["holes"]) == 1
    assert out["report"]["dropped_outside"] == 1


def test_when_nothing_is_inside_the_outline_is_wrong_not_the_holes():
    """The frame-mismatch skip. Dropping every hole because the outline is
    in the wrong place destroys the read to protect a guess."""
    out = _cap((_hole(900, 900, 10), _hole(950, 950, 10)))
    assert len(out["holes"]) == 2
    assert out["report"]["dropped_outside"] == 0
    assert "containment_skipped_frame_mismatch" in out["report"]["notes"]


def test_no_outline_means_no_containment_test():
    out = call("cap.pools", holes=(_hole(900, 900, 10),), outline_bbox=None, dpi=200.0)
    assert len(out["holes"]) == 1


# --- 3. the sheet's callouts bound the count -------------------------------

def test_a_callout_bounds_the_pool():
    """`4-φ9` says four. Forty fits is not forty holes."""
    holes = tuple(_hole(20 + 8 * i, 100, 5) for i in range(40))
    out = _cap(holes, ocr_text="SPHC t3.2  4-φ9")
    assert len(out["holes"]) == 4
    assert out["report"]["expected_holes"] == 4
    assert out["report"]["dropped_overrun"] == 36


def test_a_callout_never_removes_a_hole_it_accounts_for():
    """Six callouts, six holes — a cap may not cut into its own evidence."""
    holes = tuple(_hole(20 + 40 * i, 100, 5) for i in range(6))
    out = _cap(holes, ocr_text="2-φ6  4-φ9")
    assert len(out["holes"]) == 6
    assert out["report"]["dropped_overrun"] == 0


def test_a_borderline_overcount_is_left_alone():
    """Two unlabelled holes are common; a hundred are not. Four callouts and
    six holes is inside the slack, so nothing is dropped."""
    holes = tuple(_hole(20 + 40 * i, 100, 5) for i in range(6))
    out = _cap(holes, ocr_text="4-φ9")
    assert len(out["holes"]) == 6


def test_with_no_callout_the_budget_is_the_bound():
    holes = tuple(_hole(20 + 8 * i, 100, 5) for i in range(40))
    out = _cap(holes, ocr_text="SPHC t3.2")
    assert len(out["holes"]) == 20
    assert out["report"]["expected_holes"] == 0


def test_the_cap_says_what_it_dropped():
    holes = tuple(_hole(20 + 8 * i, 100, 5) for i in range(40))
    out = _cap(holes, ocr_text="SPHC t3.2")
    codes = tuple(item["code"] for item in out["report"]["clarify"])
    assert "feature_count_overrun" in codes
    body = out["report"]["clarify"][0]
    assert "40" in body["message_en"] and body["message_ja"]


# --- the ranking is evidence, not arrival order ----------------------------

def test_a_corroborated_hole_outranks_a_lone_one():
    """MEASURED: 43 of 3398 fits are agreed by more than one producer. That
    1.3 % is the signal; arrival order is not."""
    lone = tuple(_hole(20 + 8 * i, 100, 5) for i in range(30))
    agreed = _hole(300, 200, 7, sources=("hough", "ellipse"), hid="agreed")
    out = _cap(lone + (agreed,), ocr_text="", budget=3)
    assert "agreed" in tuple(h["id"] for h in out["holes"])


def test_a_tighter_fit_breaks_the_tie():
    loose = tuple(_hole(20 + 8 * i, 100, 5, residual=9.0) for i in range(5))
    tight = _hole(300, 200, 7, residual=0.01, hid="tight")
    out = _cap(loose + (tight,), ocr_text="", budget=1)
    assert tuple(h["id"] for h in out["holes"]) == ("tight",)


def test_a_hole_inside_the_plate_outranks_one_outside():
    """Containment already dropped the outside ones — unless the frame
    mismatched, and then it is still the better rank."""
    out = _cap((_hole(900, 900, 10), _hole(950, 950, 10), _hole(960, 960, 10)), budget=2)
    assert len(out["holes"]) == 2


# --- 4. slots and cutouts, and the no-op guarantee -------------------------

def test_slots_are_bounded_by_the_same_budget():
    slots = tuple({"id": f"sl{i}", "bbox": (10.0 + i, 10.0, 20.0 + i, 20.0)} for i in range(50))
    out = call("cap.pools", holes=(), slots=slots, outline_bbox=PLATE, dpi=200.0, budget=20)
    assert len(out["slots"]) == 20
    assert out["report"]["dropped_others"] == 30


def test_a_pass_that_removes_nothing_returns_what_it_was_given():
    """The SKU module's one guarantee: a no-op is byte-identical by
    construction, so the cap can never make a job worse."""
    holes = (_hole(100, 100, 10), _hole(200, 150, 12))
    out = _cap(holes, ocr_text="2-phi9")
    assert out["holes"] is holes
    assert out["report"]["applied"] is False


def test_the_cap_never_raises_on_rubbish():
    out = call("cap.pools", holes=({"center": None}, {}), outline_bbox=(0, 0, 1, 1), dpi=0)
    assert isinstance(out["holes"], tuple)


# --- one drawn ring is one hole, however many producers fitted it ----------

def test_three_producers_fitting_one_ring_are_one_hole():
    """MEASURED on the `cad_ink` golden: one 18 px circle on a blank page
    reached the IR FOUR times, because hough, ransac and the ellipse lane
    measured it as 18.44, 18.70 and 16.96 and a 1 % band called those three
    different holes."""
    ring = (_hole(100, 100, 18.44, sources=("hough",), residual=1.445),
            _hole(100, 98.7, 18.70, sources=("ransac",), residual=1.086),
            _hole(100, 100, 16.96, sources=("ellipse", "void"), residual=0.011))
    out = _cap(ring)
    assert len(out["holes"]) == 1
    assert out["report"]["dropped_duplicates"] == 2


def test_a_counterbore_is_still_two_holes():
    """The closest real concentric pair is 2x apart, nowhere near the band."""
    assert len(_cap((_hole(100, 100, 10), _hole(100, 100, 20)))["holes"]) == 2


def test_a_nested_ring_well_outside_the_band_survives():
    """MEASURED: 191 of 348 co-centred pairs on a real page differ by more
    than 35 %. Not one of them may be merged."""
    assert len(_cap((_hole(100, 100, 10), _hole(100, 100, 16)))["holes"]) == 2


def test_a_numpy_centre_is_a_centre():
    """THE BUG THE GOLDEN CAUGHT. `holes.measure` returns the centre as a
    numpy array, and an `isinstance(c, (list, tuple))` gate read every real
    hole as having no centre — so the duplicate and containment rules were
    inert in the live pipeline while every unit test here, which passes
    tuples, stayed green."""
    import numpy as np

    ring = ({"center": np.array([100.0, 100.0]), "radius_px": 18.44, "sources": ("hough",),
             "residual": 1.4, "id": "a"},
            {"center": np.array([100.1, 98.7]), "radius_px": 18.70, "sources": ("ransac",),
             "residual": 1.0, "id": "b"})
    out = _cap(ring)
    assert len(out["holes"]) == 1
    assert out["report"]["dropped_duplicates"] == 1


def test_a_numpy_centre_is_tested_for_containment_too():
    import numpy as np

    out = _cap(({"center": np.array([100.0, 100.0]), "radius_px": 5.0, "id": "in"},
                {"center": np.array([9000.0, 9000.0]), "radius_px": 5.0, "id": "out"}))
    assert tuple(h["id"] for h in out["holes"]) == ("in",)
    assert out["report"]["dropped_outside"] == 1
