"""§6.1.1 — learned producers always run; model-emitted numbers are never stored."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.learned import PRODUCERS, measure


def _circle_mask(center, radius, size=80):
    yy, xx = np.ogrid[:size, :size]
    return ((xx - center[0]) ** 2 + (yy - center[1]) ** 2) <= radius ** 2


def test_every_learned_producer_is_present_and_empty_without_weights():
    out = measure()
    assert tuple(out) == tuple(PRODUCERS)
    assert all(value == () for value in out.values())


def test_sam_mask_is_refit_and_model_radius_is_dropped():
    mask = _circle_mask((40, 40), 15)
    out = measure(
        proposals={
            "sam": {
                "mask": mask,
                "model_radius": 99.0,
                "model_center": (0.0, 0.0),
                "diameter_mm": 12.0,
            }
        }
    )
    assert len(out["sam"]) == 1
    fitted = out["sam"][0]
    assert fitted["ok"] is True
    assert abs(fitted["radius"] - 15.0) < 1.5
    assert "model_radius" not in fitted
    assert "diameter_mm" not in fitted
    assert abs(float(fitted["radius"]) - 99.0) > 50.0


def test_mlsd_segment_is_tls_not_the_models_endpoints_as_a_number():
    out = measure(proposals={"mlsd": {"segments": (((0.0, 0.0), (80.0, 0.0)),)}})
    line = out["mlsd"][0]
    assert line["ok"] is True
    assert line["kind"] == "line"
    assert line["residual"] < 1e-9


def test_symbol_box_does_not_become_a_diameter():
    out = measure(
        proposals={
            "symbols": {
                "boxes": ({"label": "phi", "bbox": (1.0, 1.0, 10.0, 10.0), "diameter_mm": 12.0},)
            }
        }
    )
    symbol = out["symbols"][0]
    assert symbol["label"] == "phi"
    assert "diameter_mm" not in symbol
    assert "radius" not in symbol
