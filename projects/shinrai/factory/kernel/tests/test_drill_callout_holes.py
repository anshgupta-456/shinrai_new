"""Reading holes off a JIS drill callout, from the OCR a real fax actually produced.

MEASURED 2026-09-10 on the 9-page customer quotation `192-260302-792-DUY-192` (サンエン
ジニアリング). Ingest read all nine pages — 13,806 characters — and the whole document
contains **14 `キリ` callouts and not one `φ`/`Φ`/`ø`**. Every reader in `hole_pattern`
was anchored on the φ class, so the sheet parsed as a drawing with no holes in it, and
the operator was shown "Drawing calls out ~4 holes/features but only 0 were modeled".

These are the verbatim forms off that sheet, and the ones this lane must REFUSE matter
more than the ones it reads: an invented hole is a feature nobody drew, at coordinates
nobody read, in a part someone may cut.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_hole_count
from factory_kernel.hole_pattern import DRILL_MAX_MM, parse_hole_pattern

# --- what it must read -------------------------------------------------------------

def test_the_callout_this_drawing_actually_prints() -> None:
    """`2-6,6キリ` — the comma is the fax's decimal point."""
    p = parse_hole_pattern("3 |  | 2-6,6キリ |  | 2ーR2")
    assert p.count == 2
    assert p.diameter == 6.6


def test_a_tilde_is_a_dash_when_a_fax_draws_it() -> None:
    p = parse_hole_pattern("品名 材質ノメーカー 個数 備考 | 3〜6,6キリ | 26")
    assert (p.count, p.diameter) == (3, 6.6)


def test_a_clean_sheet_still_reads() -> None:
    assert parse_hole_pattern("2-6.6キリ").diameter == 6.6
    assert parse_hole_pattern("3-8リーマ").count == 3


def test_phi_still_wins_when_the_sheet_has_one() -> None:
    """The drill reader is a FALLBACK. A φ callout is the stronger evidence and the
    order must not silently invert."""
    p = parse_hole_pattern("4-φ13 and elsewhere 2-6.6キリ")
    assert (p.count, p.diameter) == (4, 13.0)


# --- what it must refuse -----------------------------------------------------------

def test_a_lost_separator_is_not_a_66mm_drill() -> None:
    """`3〜66キリ` is on the same sheet as `3〜6,6キリ`: the decimal point did not
    survive. Reading it literally would cut a 66 mm hole. Refuse the diameter."""
    assert parse_hole_pattern("3〜66キリ").diameter is None


def test_a_kanji_in_the_number_is_too_corrupt_to_guess() -> None:
    """`3〜6月6キリ` — 月 is the fax's decimal point. Not recoverable, so not read."""
    assert parse_hole_pattern("品名 材質イーカー 個数 備考 | 3〜6月6キリ | 28").count == 0


def test_no_separator_at_all_is_not_a_callout() -> None:
    """`366キリ` could be 3 holes of 66, 36 of 6, or the number 366."""
    assert parse_hole_pattern("材質ノーカ 個数 備考 | 366キリ | 26").count == 0


def test_a_bare_dimension_pair_is_never_a_hole() -> None:
    """Without キリ/リーマ this is just two numbers, and sheets are full of those."""
    assert parse_hole_pattern("2-6.6").count == 0
    assert parse_hole_pattern("155 24").count == 0


def test_an_absurd_count_is_refused() -> None:
    assert parse_hole_pattern("999-6.6キリ").count == 0


def test_a_drill_larger_than_any_drill_is_refused() -> None:
    assert parse_hole_pattern("2-%sキリ" % (DRILL_MAX_MM + 1)).diameter is None


# --- the repair that used to decline exactly when it was needed --------------------

_PLATE = {
    "schema_version": 2,
    "units": "mm",
    "part_family": "plate",
    "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                  "width": 200.0, "height": 100.0}],
    "features": [],
}


def _ir() -> dict:
    import copy

    return copy.deepcopy(_PLATE)


def test_zero_holes_is_the_case_the_repair_exists_for() -> None:
    """It used to `return None` when the IR had NO holes, because it took the diameter
    from `holes[0]`. So the one situation the operator is warned about — 4 called out,
    0 modelled — was the one situation it refused to repair."""
    out = _repair_hole_count(_ir(), "2-6.6キリ")
    assert out is not None
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 2
    assert {h["diameter"] for h in holes} == {6.6}


def test_every_placed_hole_is_stamped_as_a_placeholder() -> None:
    """The COUNT is a reading; the position is not. It has to travel marked."""
    out = _repair_hole_count(_ir(), "2-6.6キリ")
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert all(h.get("position_source") == "midline_default" for h in holes)


def test_holes_land_inside_the_plate() -> None:
    out = _repair_hole_count(_ir(), "3-6.6キリ")
    for h in [f for f in out["features"] if f.get("kind") == "hole"]:
        x, y = h["center"]
        assert 0 < x < 200.0 and 0 < y < 100.0


def test_no_callout_means_no_holes_invented() -> None:
    """A plate with no hole evidence must come back untouched, not decorated."""
    assert _repair_hole_count(_ir(), "SPHC 3.2t 200x100") is None


def test_an_unreadable_callout_invents_no_diameter() -> None:
    """`3〜66キリ` gives a count but no believable size. A hole of invented DIAMETER is
    worse than the honest gap, because it looks machinable."""
    assert _repair_hole_count(_ir(), "3〜66キリ") is None


# --- the page scorer had the same blind spot ---------------------------------------

def test_a_page_whose_only_geometry_is_drilled_sizes_is_not_a_cover_letter() -> None:
    """`_DIM_DENSITY` matched φ/Ø/mm/t=/M/R/C and nothing else, so a sheet stating its
    holes as JIS drill sizes scored ZERO and was filed as a document. MEASURED
    2026-09-11 on the 9-page RFQ: page 5 states three drill callouts, score 0.0."""
    from factory_kernel.document_context import score_page_for_drawing

    assert score_page_for_drawing("2-6.6キリ 3-8リーマ 2-6,6キリ") > 0.0


def test_a_plain_letter_still_scores_nothing() -> None:
    """The fix must not turn every page into a drawing."""
    from factory_kernel.document_context import score_page_for_drawing

    assert score_page_for_drawing(
        "株式会社かねよし 担当者様 お世話になっております TEL 042-7"
    ) == 0.0
