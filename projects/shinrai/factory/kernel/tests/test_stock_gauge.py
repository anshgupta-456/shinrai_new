"""A thickness nobody read is a thickness a mill actually rolls.

MEASURED 2026-09-07, normaldrawing_2 sheet 2. The sheet states `ミガキ t3.2にて`. The OCR
returns `も32` — the `t` read as a kana, the handwritten decimal gone — and re-reading
that crop at 4x, 6x and 8x returns `亡321`, `32にこ` and `tう.`; the decimal is not in the
ink to recover. So `harvest_sheet_thickness` correctly returns None, and the extrude then
carried the vision model's 3.0: a number printed nowhere on the drawing, rolled by no
mill, shipped as the part's thickness with nothing said against it. The customer's own
body is 3.2.
"""
from __future__ import annotations

from factory_kernel.stock_gauge import (
    PROPOSED_SNAP_FRAC,
    READ_SNAP_FRAC,
    is_stock,
    snap,
    snap_proposed_gauge,
    thickness_provenance,
)


def test_a_proposed_non_stock_thickness_becomes_stock() -> None:
    value, note = snap_proposed_gauge(3.0, source="vlm", read_gauge=None)
    assert value == 3.2
    assert note and "no mill rolls it" in note


def test_a_proposal_that_is_already_stock_is_untouched() -> None:
    for g in (1.6, 3.2, 8.0, 6.0, 2.0):
        assert snap_proposed_gauge(g, source="vlm", read_gauge=None) == (g, None)


def test_a_gauge_the_drawing_states_is_never_snapped() -> None:
    """A drawing that says 3.0 means 3.0, and the mill will be asked for it."""
    assert snap_proposed_gauge(3.0, source="ocr_callout", read_gauge=None) == (3.0, None)


def test_a_harvested_gauge_wins_outright() -> None:
    """When the OCR read a gauge at all, a proposal has nothing to say about it."""
    assert snap_proposed_gauge(3.0, source="vlm", read_gauge=3.0) == (3.0, None)


def test_a_proposal_too_far_from_any_stock_is_reported_not_moved() -> None:
    """7.0 is 12.5 % from 8.0 and 16 % from 6.0 — too far to call it either."""
    value, note = snap_proposed_gauge(7.0, source="vlm", read_gauge=None)
    assert value == 7.0, "moving it that far would be inventing a different number"
    assert note and "not a stock gauge" in note


def test_the_proposed_tolerance_is_wider_than_the_read_one() -> None:
    """A read carries digit-level authority; a proposal never did."""
    assert PROPOSED_SNAP_FRAC > READ_SNAP_FRAC
    assert snap(3.0, frac=READ_SNAP_FRAC) == (3.0, False)
    assert snap(3.0, frac=PROPOSED_SNAP_FRAC) == (3.2, True)


def test_is_stock_knows_the_jis_table() -> None:
    assert is_stock(3.2) and is_stock(1.6) and is_stock(32.0)
    assert not is_stock(3.0) and not is_stock(7.0)


def test_provenance_finds_the_thickness_dimension() -> None:
    dims = [
        {"id": "w", "value": 110, "target": "plate.w", "source": "vlm"},
        {"id": "t", "value": 3.0, "target": "plate.t", "source": "vlm"},
    ]
    assert thickness_provenance(dims) == "vlm"


def test_provenance_is_none_when_nothing_states_a_thickness() -> None:
    dims = [{"id": "w", "value": 110, "target": "plate.w", "source": "vlm"}]
    assert thickness_provenance(dims) is None
