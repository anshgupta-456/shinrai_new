"""The overall equals the sum of the chain that details it — and which runs count.

MEASURED 2026-09-07 on the customer corpus. Genuine chains and their residuals under the
chain law: normaldrawing_1's ``100 | 475 | 475 | 100`` = 1150 at 0.002 (and 1150 is
printed on the sheet, so it confirms itself), normaldrawing_2 sheet 1's ``20 | 70 | 20``
= 110 at 0.036, sheet 2's the same at 0.163. Coincidental runs on those same sheets sit
at 0.20 to 116 — including complex_drawing_1's ``135 | 8 | 2370`` (13.7) and
normaldrawing_2's ``20 | 30 | 20 | 2018`` (116).

The cross-check proposed exactly ONE correction across the seven pages — 130 -> 110 on
normaldrawing_2 sheet 2, which is what that sheet says — and left the eight already
correct extents alone.
"""
from __future__ import annotations

from dataclasses import dataclass

from factory_kernel.dimension_chain import cross_check, find_chains


@dataclass(frozen=True)
class _N:
    """The bit of ``PositionedLinear`` this module reads."""

    value: float
    bbox: tuple[float, float, float, float]
    page: int = 1


def _row(values, *, scale=4.0, x0=100.0, y=50.0, h=10.0, jitter=None):
    """Lay labels out as a real chain does: v_i centred between the ticks bounding it."""
    out, edge = [], x0
    for i, v in enumerate(values):
        centre = edge + v * scale / 2.0
        if jitter:
            centre += jitter[i]
        out.append(_N(v, (centre - 15, y - h / 2, centre + 15, y + h / 2)))
        edge += v * scale
    return out


def test_a_real_chain_is_found_and_its_scale_recovered() -> None:
    chains = find_chains(_row([100, 475, 475, 100], scale=0.5))
    assert len(chains) == 1
    c = chains[0]
    assert c.values == (100.0, 475.0, 475.0, 100.0)
    assert c.total == 1150.0
    assert c.residual < 0.01
    assert abs(c.scale - 0.5) < 1e-6


def test_numbers_that_merely_share_a_row_are_not_a_chain() -> None:
    """complex_drawing_1's 135 | 8 | 2370 sit on one line and mean nothing together."""
    evenly = [
        _N(135, (100, 45, 130, 55)),
        _N(8, (300, 45, 330, 55)),
        _N(2370, (500, 45, 530, 55)),
    ]
    assert find_chains(evenly) == []


def test_two_numbers_are_not_a_chain() -> None:
    assert find_chains(_row([60, 40])) == []


def test_a_chain_confirms_the_extent_it_sums_to() -> None:
    chains = find_chains(_row([20, 70, 20]))
    v = cross_check(chains, 110.0, printed=[20, 70, 20])
    assert v.status == "confirmed" and v.value == 110.0
    assert "20 + 70 + 20 = 110" in v.note


def test_a_chain_corrects_an_extent_that_is_printed_nowhere() -> None:
    """normaldrawing_2 sheet 2: the reader said 130 and no token on the page says 130."""
    chains = find_chains(_row([20, 70, 20]))
    v = cross_check(chains, 130.0, printed=[20, 70, 20, 12.9, 3, 8])
    assert v.status == "corrected" and v.value == 110.0


def test_a_chain_may_not_overrule_a_number_the_sheet_prints() -> None:
    """complex_drawing_2 prints 500 AND carries a 50 | 500 | 51 chain summing to 601.
    Both are readings; picking one silently would be a guess wearing a sum's clothes."""
    chains = find_chains(_row([50, 500, 51], scale=0.5))
    v = cross_check(chains, 500.0, printed=[50, 500, 51, 480])
    assert v.status == "contradicted"
    assert v.value is None, "a contradiction is a finding, never an edit"


def test_an_out_of_band_chain_says_nothing() -> None:
    """complex_drawing_1's only valid chain sums to 210.8 while the plate is 495 wide.
    That chain dimensions something else on the sheet, and a rule without this guard
    would replace a correct 495."""
    chains = find_chains(_row([97.8, 8, 105]))
    assert chains, "the run itself is a valid chain"
    v = cross_check(chains, 495.0, printed=[97.8, 8, 105])
    assert v.status == "inconclusive" and v.value is None


def test_a_page_with_no_chain_is_inconclusive_not_wrong() -> None:
    v = cross_check([], 72.0, printed=[72, 54])
    assert v.status == "inconclusive"


def test_hand_lettering_within_tolerance_still_reads_as_a_chain() -> None:
    """A faxed sketch is not laid out to the micron; 0.163 was the worst real residual."""
    chains = find_chains(_row([20, 70, 20], scale=4.0, jitter=[0.0, 4.0, -4.0]))
    assert len(chains) == 1 and chains[0].total == 110.0
