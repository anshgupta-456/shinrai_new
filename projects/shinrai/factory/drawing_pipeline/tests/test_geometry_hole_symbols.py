"""§6.5 hole symbols propose a location. They never invent a millimetre."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import call


def test_a_plus_mark_is_a_symbol_without_a_diameter():
    page = np.full((80, 80), 255, dtype=np.uint8)
    page[38:42, 20:60] = 0
    page[20:60, 38:42] = 0
    out = call("hole_symbols.measure", page)
    assert isinstance(out, tuple)
    assert len(out) >= 1
    mark = out[0]
    assert mark["producer"] == "symbol"
    assert "points" in mark
    assert "diameter_mm" not in mark
