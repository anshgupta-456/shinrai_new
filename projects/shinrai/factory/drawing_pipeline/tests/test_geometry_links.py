"""§6.8 / 5d — a drawn span links φ12 to the circle, not the far t3.2."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.links import measure


def test_span_links_the_callout_not_the_far_note():
    circle = {
        "id": "ink_hole_001",
        "kind": "circle",
        "center": np.array([50.0, 80.0]),
        "radius": 10.0,
    }
    regions = (
        {"id": "ocr_phi", "text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},
        {"id": "ocr_t", "text": "t3.2", "bbox": (200.0, 200.0, 240.0, 220.0)},
    )
    span = ((50.0, 70.0), (50.0, 26.0))
    out = measure(regions, (circle,), spans=(span,))
    assert tuple(out) == ("dimension_span", "leader_line", "proximity")
    assert out["leader_line"] == ()
    linked = out["dimension_span"]
    assert len(linked) == 1
    assert linked[0]["type"] == "annotates"
    assert linked[0]["via"] == "dimension_span"
    assert linked[0]["ocr_ref"] == "ocr_phi"
    assert linked[0]["geometry_refs"] == ("ink_hole_001",)
    assert "diameter_mm" not in linked[0]
    assert all(row["ocr_ref"] != "ocr_t" for row in linked)


def test_skeleton_leader_traces_ink_from_the_callout():
    page = np.full((120, 120), 255, dtype=np.uint8)
    page[26:71, 49:52] = 0
    circle = {
        "id": "ink_hole_001",
        "kind": "circle",
        "center": np.array([50.0, 80.0]),
        "radius": 10.0,
    }
    regions = ({"id": "ocr_phi", "text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    out = measure(regions, (circle,), binary=page)
    assert out["leader_line"]
    assert out["leader_line"][0]["via"] == "leader_line"
    assert out["leader_line"][0]["path_ref"] == "skeleton"
    assert out["leader_line"][0]["geometry_refs"] == ("ink_hole_001",)
    assert "diameter_mm" not in out["leader_line"][0]


def test_leader_is_traced_and_proximity_always_runs():
    circle = {
        "id": "ink_hole_001",
        "kind": "circle",
        "center": np.array([50.0, 80.0]),
        "radius": 10.0,
    }
    regions = ({"id": "ocr_phi", "text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    path = ((55.0, 26.0), (50.0, 48.0), (50.0, 70.0))
    out = measure(regions, (circle,), leaders=(path,))
    assert out["leader_line"][0]["via"] == "leader_line"
    assert out["leader_line"][0]["ocr_ref"] == "ocr_phi"
    assert out["proximity"][0]["via"] == "proximity"
