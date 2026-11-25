"""The ingest sidecar's regions carry their words under `content`; every reader accepts either key.

Observed: with regions shaped `{"content": "475", "bbox": [...]}` the positioned-number reader found no
number at all, so no dimension chain was ever detected and the lanes that depend on chains (the extent
cross-check, the arc relief) silently did nothing.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402


def _regions(key: str) -> dict:
    return {"regions": [
        {key: "100", "bbox": [100.0, 500.0, 160.0, 540.0]},
        {key: "475", "bbox": [300.0, 500.0, 380.0, 540.0]},
        {key: "475", "bbox": [600.0, 500.0, 680.0, 540.0]},
        {key: "100", "bbox": [900.0, 500.0, 960.0, 540.0]},
        {key: "R551", "bbox": [10.0, 10.0, 90.0, 40.0]},
    ]}


def test_numbers_are_found_whichever_key_holds_the_words() -> None:
    for key in ("text", "content"):
        linears, values = FP._positioned_numbers(_regions(key))
        assert sorted(values) == [100.0, 100.0, 475.0, 475.0], key
        assert len(linears) == 4
