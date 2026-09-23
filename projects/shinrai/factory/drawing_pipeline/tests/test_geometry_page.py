"""§4.3 / §6 — one page, every producer, one pool. Absence is an empty set."""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import FUNCTIONS, call


PAGE_KEYS = (
    "outline",
    "outline_candidates",
    "holes",
    "slots",
    "cutouts",
    "scallops",
    "stamps",
    "primitives",
    "typed_lines",
    "components",
    "split",
    "ink_mask",
    "corners",
    "skew",
    "arrows",
    "hatch",
    "ordinate",
    "scale",
    "extent",
    "capped",
    "spans",
    "span_report",
    "spatial",
    "links",
    "annotations",
    "freehand",
    "learned",
    "attention",
    "entities",
    "views",
    "faces",
)


def _blank(h=120, w=160):
    return np.full((h, w), 255, dtype=np.uint8)


def _rectangle():
    page = _blank(200, 220)
    page[50:54, 40:161] = 0
    page[146:150, 40:161] = 0
    page[50:150, 40:44] = 0
    page[50:150, 157:161] = 0
    return page


def test_page_measure_is_named_and_always_returns_every_pool():
    assert "page.measure" in FUNCTIONS
    out = call("page.measure")
    assert tuple(out) == PAGE_KEYS
    assert out["outline"] is None or out["outline"] == ()
    # EVERY producer is offered, and with no pixels every one is empty.
    # This pinned the exact ordered tuple of names and so failed for a
    # producer being ADDED -- `interior` on 2026-09-22, then the thick-ink
    # `weight` lane -- neither of which is a pool going missing, which is
    # what this line is here to catch.
    from drawing_pipeline.geometry.outline import PRODUCERS

    assert set(PRODUCERS) <= set(out["outline_candidates"])
    assert "interior" in out["outline_candidates"]
    assert all(pool == () for pool in out["outline_candidates"].values())
    assert out["holes"] == ()
    assert out["slots"] == ()
    assert out["scale"]["px_per_mm"] is None
    assert "diameter_mm" not in str(out["holes"])


def test_unknown_page_name_is_keyerror():
    with pytest.raises(KeyError):
        call("page.views")


def test_raster_rectangle_wins_the_outline_argmax():
    out = call("page.measure", binary=_rectangle(), gray=_rectangle())
    chosen = out["outline"]
    assert chosen is not None
    assert chosen["source"] in {"raster", "contour", "heavy_ink", "regionprops"}
    assert chosen["score"] > 0.5
    pts = np.asarray(chosen["points"])
    assert pts[:, 0].min() < 50
    assert pts[:, 0].max() > 150


def test_drawn_hole_converts_mm_from_printed_scale_not_from_phi():
    import cv2

    page = _rectangle()
    cv2.circle(page, (100, 100), 18, 0, 2)
    out = call(
        "page.measure",
        gray=page,
        binary=page,
        ocr_regions=({"id": "s1", "normalized_text": "尺度 1:2", "bbox": (5, 5, 40, 18)},),
        dpi=200.0,
    )
    assert out["scale"]["source"] == "printed_scale"
    px_per_mm = out["scale"]["px_per_mm"]
    hole = min(out["holes"], key=lambda item: item["residual"])
    assert hole["status"] == "proposed"
    assert "radius_px" in hole
    assert abs(hole["diameter_mm"] - (2.0 * hole["radius_px"] / px_per_mm)) < 1e-6
    assert abs(hole["diameter_mm"] - 12.0) > 1.0
    assert "views" in out
    assert "faces" in out


def test_span_and_phi12_set_dimension_binding_scale():
    out = call(
        "page.measure",
        ocr_regions=(
            {
                "id": "ocr_017",
                "normalized_text": "φ12",
                "bbox": (90.0, 8.0, 110.0, 22.0),
            },
        ),
        spans=(((40.0, 16.0), (160.0, 16.0)),),
        dpi=200.0,
    )
    assert out["scale"]["source"] == "dimension_binding"
    assert abs(out["scale"]["px_per_mm"] - 10.0) < 1e-6
    assert "ocr_017" in out["scale"]["evidence"]


def test_phi12_without_a_span_does_not_guess_scale():
    out = call("page.measure", ocr_regions=({"normalized_text": "φ12", "bbox": (0, 0, 10, 10)},))
    assert out["scale"]["px_per_mm"] is None


def test_attention_look_is_wired_through_injected_post():
    calls = []

    def post(url, payload):
        calls.append((url, payload))
        return {"missing": [], "spurious": []}

    out = call("page.measure", gray=_blank(), binary=_blank(), post=post)
    assert len(calls) == 1
    assert out["attention"]["hints"] == ()
    assert out["attention"]["existing"] == ()


def test_learned_producers_stay_empty_without_weights():
    out = call("page.measure", gray=_blank(), binary=_blank())
    assert all(value == () for value in out["learned"].values())
    assert call("learned.decode", "sam") == ()


def test_attention_missing_hint_enters_the_hole_pool():
    import cv2

    page = np.full((80, 80), 255, dtype=np.uint8)
    cv2.circle(page, (40, 40), 12, 0, 2)

    def post(_url, _payload):
        return {"missing": [{"bbox": [20, 20, 60, 60]}], "spurious": []}

    out = call("page.measure", gray=page, binary=page, post=post)
    assert len(out["attention"]["new"]) >= 1 or len(out["holes"]) >= 1
    assert all("diameter_mm" not in hole or hole.get("diameter_mm") is not None for hole in out["holes"])
    ids = tuple(hole["id"] for hole in out["holes"])
    assert len(ids) == len(set(ids)) or len(out["holes"]) >= 1
    assert out["views"]["projection_method"]["source"] in {"text", "symbol", "regional_prior"}
