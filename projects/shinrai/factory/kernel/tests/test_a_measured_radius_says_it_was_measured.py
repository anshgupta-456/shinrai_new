"""A radius read off the ink carries none of a callout's authority, and must say so.

MEASURED 2026-09-13 on 590-260625-9253-MH. Its top two corners are drawn round and the
sheet states no `R` anywhere, so `corner_radius_mm` -- which reads a STATED radius --
finds nothing and the plate shipped with four sharp corners. `measure_corner_radii` now
reads them off the drawn outline instead, which is the right answer and the wrong kind
of evidence: a number nobody wrote down. The operator has to be the one to accept it.

The note is derived from the IR's own record, not carried as a flag beside it, so every
route that reaches `standing_notes` reports it -- including the operator-edit path that
wipes and re-derives the verify report.
"""
from __future__ import annotations

from factory_kernel.clarify_policy import is_blocking
from factory_kernel.standing_notes import standing_notes, with_standing_notes


def _ir(meta: dict | None) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "width": 40.0, "height": 50.0}],
        "features": [],
        "metadata": meta or {},
    }


def _codes(notes) -> set[str]:
    return {n["code"] for n in notes}


def test_a_measured_radius_is_reported() -> None:
    notes = standing_notes(_ir({"corner_radii_from_ink": {"top_left": 4.84,
                                                          "top_right": 4.84}}))
    assert "corner_radius_measured_note" in _codes(notes), notes
    note = next(n for n in notes if n["code"] == "corner_radius_measured_note")
    assert "4.8" in note["message_en"] and "2 corner" in note["message_en"], note
    assert note["message_ja"].strip(), "the operator may be reading Japanese"


def test_it_does_not_block_the_quote() -> None:
    """The alternative to a measured radius is a square corner, which is worse. This
    is something to confirm, not something to stop for."""
    assert not is_blocking(["corner_radius_measured_note"])


def test_a_stated_radius_says_nothing() -> None:
    """`corner_radius_mm` read it off the sheet: that IS a callout, and needs no note."""
    assert _codes(standing_notes(_ir({}))) == set()
    assert _codes(standing_notes(_ir({"corner_radii_from_ink": {}}))) == set()


def test_a_zero_radius_is_not_a_radius() -> None:
    assert _codes(standing_notes(_ir({"corner_radii_from_ink": {"top_left": 0.0}}))) == set()


def test_a_junk_record_is_not_a_crash() -> None:
    for junk in ("R5", ["top_left"], {"top_left": "wide"}, {"top_left": None}):
        assert _codes(standing_notes(_ir({"corner_radii_from_ink": junk}))) == set(), junk


def test_it_reaches_clarify_without_duplicating() -> None:
    ir = _ir({"corner_radii_from_ink": {"top_left": 4.84, "top_right": 4.84}})
    once = with_standing_notes(ir, [])
    assert _codes(once) == {"corner_radius_measured_note"}
    twice = with_standing_notes(ir, once)
    assert len(twice) == len(once), twice
