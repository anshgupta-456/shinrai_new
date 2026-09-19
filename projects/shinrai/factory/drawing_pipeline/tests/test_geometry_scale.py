"""Test 16 — printed 尺度 sets px_per_mm; nothing else is guessed."""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry.scale import read


def test_printed_scale_one_to_three():
    out = read(({"text": "尺度 1:3"},), dpi=200.0)
    assert out["source"] == "printed_scale"
    assert abs(out["px_per_mm"] - (200.0 / 25.4) / 3.0) < 1e-12


def test_no_scale_and_no_dimension_stays_unset():
    out = read(({"text": "SPHC t3.2"}, {"text": "φ12"},))
    assert out["px_per_mm"] is None
    assert out["source"] is None


def test_page_width_is_never_used_as_a_guess():
    out = read((), dpi=200.0)
    assert out == {"px_per_mm": None, "source": None}


def _span(y, x0, x1):
    return ((float(x0), float(y)), (float(x1), float(y)))


def _region(rid, text, x, y):
    return {"id": rid, "text": text, "bbox": (x - 10.0, y - 6.0, x + 10.0, y + 6.0)}


def test_one_garbled_read_does_not_move_the_page_scale():
    """The worst failure this module can produce: every dimension on a sheet
    wrong TOGETHER, consistently, carrying confidence 0.9 -- because it looks
    like agreement.

    Four honest spans all imply 2 px/mm. A fifth carries a garbled number of the
    kind the corpus really produces -- measured on 013-HT page 1, PaddleOCR
    returned `1332-00110011` where the truth is `〒332-0011`. `DIM` matches a
    number in it, so it reaches the reconciliation either way.
    """
    from drawing_pipeline.geometry.scale import read

    spans = tuple(_span(100 + i * 50, 0, 200) for i in range(4)) + (_span(400, 0, 200),)
    regions = tuple(
        _region(f"ok{i}", "100", 100, 100 + i * 50) for i in range(4)
    ) + (_region("bad", "1332-00110011", 100, 400),)

    out = read(regions, dpi=200.0, spans=spans)
    honest = 200.0 / 100.0
    garbled = 200.0 / 1332.0
    mean = (4 * honest + garbled) / 5.0
    assert mean == pytest.approx(1.63, abs=0.01)
    assert out["px_per_mm"] == pytest.approx(2.0), (
        f'one bad span moved the page: {out["px_per_mm"]} (mean would be {mean})'
    )
    assert out["px_per_mm"] != pytest.approx(mean)
    assert out["spans_agreeing"] == 5
    assert out["residual_pct"] > 50.0, "the disagreement must stay visible"


def test_a_page_whose_spans_genuinely_disagree_says_so():
    """Nothing is rejected -- a robust centre is not a silent filter. The spread
    is reported so a page that really is inconsistent can be seen."""
    from drawing_pipeline.geometry.scale import read

    spans = (_span(100, 0, 200), _span(200, 0, 200), _span(300, 0, 200))
    regions = (
        _region("a", "100", 100, 100),
        _region("b", "50", 100, 200),
        _region("c", "25", 100, 300),
    )
    out = read(regions, dpi=200.0, spans=spans)
    assert out["spans_agreeing"] == 3
    assert out["residual_pct"] > 100.0
    assert out["source"] == "dimension_binding"


def test_the_honest_case_is_unchanged():
    """Spans that agree must still give exactly that value."""
    from drawing_pipeline.geometry.scale import read

    spans = tuple(_span(100 + i * 50, 0, 300) for i in range(3))
    regions = tuple(_region(f"r{i}", "150", 150, 100 + i * 50) for i in range(3))
    out = read(regions, dpi=200.0, spans=spans)
    assert out["px_per_mm"] == pytest.approx(2.0)
    assert out["residual_pct"] == pytest.approx(0.0)

