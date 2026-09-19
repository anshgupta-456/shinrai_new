"""§4A.3 / 5e — highlighter covers a region; ink geometry is unchanged."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.annotations import measure


def test_yellow_overlay_covers_the_region_and_does_not_change_geometry():
    rgb = np.full((80, 120, 3), 255, dtype=np.uint8)
    rgb[10:30, 20:70] = (255, 255, 0)
    regions = ({"id": "ocr_014", "text": "φ12", "bbox": (25.0, 12.0, 60.0, 28.0)},)
    geometry = ({"id": "ink_hole_003", "radius_px": 9.0, "center": (40.0, 50.0)},)
    out = measure(rgb, regions=regions, geometry=geometry)
    kinds = tuple(a["type"] for a in out["annotations"])
    assert "customer_emphasis" in kinds
    emph = next(a for a in out["annotations"] if a["type"] == "customer_emphasis")
    assert "ocr_014" in emph["covers"]
    assert out["geometry"] is geometry
    assert out["geometry"][0]["radius_px"] == 9.0


def test_red_is_a_correction_and_price_is_an_empty_producer():
    rgb = np.full((40, 40, 3), 255, dtype=np.uint8)
    rgb[5:15, 5:15] = (220, 20, 20)
    out = measure(rgb)
    assert any(a["type"] == "correction" for a in out["annotations"])
    assert all(a["type"] != "price" for a in out["annotations"])
