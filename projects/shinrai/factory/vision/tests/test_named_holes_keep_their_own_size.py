"""A hole the model sized keeps that size when it is attached by name.

MEASURED 2026-11-27 on 013-260303-4586-HT (.206 box): `h1.diameter = 25.4` (the bore) and `h3.diameter = 5` (the
`4-5φ` group), neither declared. The named-hole fallback took the SMALLEST diameter given to any of them for all of
them, so the Ø25.4 bore became a Ø5.
"""
from __future__ import annotations

import copy

import pytest

pytest.importorskip("factory_kernel")

from extract_sketch import _attach_named_holes  # noqa: E402

DOC = {
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 150, "height": 90}],
    "features": [],
    "dimensions": [
        {"type": "diameter", "id": "d3", "value": 25.4, "target": "h1.diameter"},
        {"type": "linear", "id": "d4", "value": 90, "target": "h2.center.x"},
        {"type": "diameter", "id": "d6", "value": 5, "target": "h3.diameter"},
    ],
}


def _sizes(doc) -> dict[str, float]:
    return {f["id"]: f["diameter"] for f in doc["features"]}


def test_each_named_hole_keeps_its_own_diameter() -> None:
    doc = copy.deepcopy(DOC)
    _attach_named_holes(doc, "", doc["entities"])
    assert _sizes(doc)["h1"] == 25.4 and _sizes(doc)["h3"] == 5.0


def test_a_named_hole_with_no_size_of_its_own_takes_the_one_read_for_the_others() -> None:
    doc = copy.deepcopy(DOC)
    _attach_named_holes(doc, "", doc["entities"])
    assert _sizes(doc)["h2"] == 5.0                 # as before: the smallest read, the old rule for unsized ids
