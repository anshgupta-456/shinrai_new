"""MEASURE is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry import FUNCTIONS, call


def test_stage3_starts_as_a_named_table():
    assert tuple(FUNCTIONS) == (
        "fitting.circle",
        "fitting.line",
        "engine.measure",
        "outline.measure",
        "holes.measure",
        "scale.read",
        "primitives.measure",
        "spans.measure",
        "spans.report",
        "spans.arrow_confirmed",
        "spatial.measure",
        "links.measure",
        "annotations.measure",
        "freehand.measure",
        "mask.text",
        "mask.report",
        "learned.measure",
        "learned.attention",
        "contrib.edcircles",
        "learned.look",
        "contrib.edlines",
        "learned.weights",
        "engine.tag_restored_only",
        "page.measure",
        "outline.pick",
        "contrib.fld",
        "split.measure",
        "typing.measure",
        "slots.measure",
        "corners.measure",
        "cap.pools",
        "binding.bind",
        "components.measure",
        "skew.measure",
        "arrows.measure",
        "hatch.measure",
        "faces.measure",
        "views.measure",
        "hole_symbols.measure",
        "learned.decode",
        "scallops.measure",
        "ordinate.measure",
        "ordinate.offsets",
        "cutouts.measure",
        "stamps.measure",
    )


def test_call_dispatches_by_name():
    import numpy as np

    theta = np.linspace(0.0, 2 * np.pi, 40, endpoint=False)
    pts = np.column_stack((5.0 * np.cos(theta), 5.0 * np.sin(theta)))
    out = call("fitting.circle", pts)
    assert out["ok"] is True
    assert abs(out["radius"] - 5.0) < 1e-6


def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("fitting.ellipse")
