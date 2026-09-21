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


def _components_by_rescan(mask, kind, regions):
    """The previous implementation, kept verbatim as the reference the fast one must equal.

    It re-scans the whole page twice per component, which on a 7306x5189 customer
    drawing with 1,215 dark components cost 238 s of a 434 s job.
    """
    import cv2

    from drawing_pipeline.geometry.annotations import _bbox_of, _covers

    count, labels = cv2.connectedComponents(mask.astype(np.uint8), 8)
    return tuple(
        {
            "type": kind,
            "bbox": _bbox_of(*np.where(labels == index)),
            "covers": _covers(_bbox_of(*np.where(labels == index)), regions),
        }
        for index in range(1, count)
    )


def _awkward_mask():
    """Every shape that could make one-pass stats disagree with a pixel rescan."""
    mask = np.zeros((90, 130), dtype=bool)
    mask[0, 0] = True  # a single pixel, on the corner
    mask[89, 129] = True  # and on the opposite corner — exercises the +1 on max
    mask[10:12, 5:120] = True  # a long thin horizontal bar (dimension line)
    mask[20:85, 60] = True  # a one-pixel-wide vertical line
    for step in range(15):  # a diagonal: 8-connected, 4-disconnected
        mask[30 + step, 10 + step] = True
    mask[40:50, 90:100] = True  # a solid block
    mask[44:46, 94:96] = False  # with a hole in it
    mask[70:80, 100:102] = True  # two blocks touching only at a corner — ONE
    mask[80:88, 102:110] = True  # component under 8-connectivity
    mask[5:7, 125:130] = True  # touching the right edge
    return mask


def test_the_one_pass_boxes_equal_the_pixel_rescan_exactly():
    from drawing_pipeline.geometry.annotations import _components

    regions = (
        {"id": "r_top", "bbox": (0.0, 0.0, 130.0, 15.0)},
        {"id": "r_block", "bbox": (92.0, 42.0, 98.0, 48.0)},
        {"id": "r_far", "bbox": (500.0, 500.0, 600.0, 600.0)},
    )
    masks = [_awkward_mask(), np.zeros((20, 20), dtype=bool), np.ones((20, 20), dtype=bool)]
    rng = np.random.default_rng(7)
    masks += [rng.random((120, 160)) < density for density in (0.02, 0.2, 0.5, 0.8)]
    for mask in masks:
        fast = _components(mask, "redaction", regions)
        slow = _components_by_rescan(mask, "redaction", regions)
        # Same components, same ORDER, same boxes to the float, same covered regions.
        assert fast == slow


def test_the_one_pass_boxes_are_floats_like_before():
    from drawing_pipeline.geometry.annotations import _components

    out = _components(_awkward_mask(), "redaction", ())
    assert out, "the awkward mask has components"
    for item in out:
        assert all(type(value) is float for value in item["bbox"]), item["bbox"]
