"""CPU INTERPRET look always runs. GPU POST stays opt-in and is never taken by default."""
from __future__ import annotations

import os

import numpy as np
import pytest

from drawing_pipeline.semantic import call
from drawing_pipeline.semantic.cpu import ask as cpu_ask
from drawing_pipeline.semantic.openai_compat import ask
from drawing_pipeline.semantic.plugins import PLUGINS
from drawing_pipeline.semantic.skills import bundle, load

LIVE = os.environ.get("FACTORY_INTERPRET_LIVE") == "1"
URL = os.environ.get("FACTORY_INTERPRET_URL") or ""


def test_cpu_look_returns_features_without_a_gpu():
    gray = np.full((32, 32), 255, dtype=np.uint8)
    features = cpu_ask(
        page={"page_id": "live_1", "gray": gray},
        package_page={
            "page_id": "live_1",
            "ocr": ({"id": "ocr_001", "text": "φ12", "original_text": "φ12"},),
            "holes": ({"id": "h1"},),
        },
        skills={name: load(name) for name in bundle()},
    )
    assert isinstance(features, tuple)
    assert features
    assert features[0]["feature_type"] == "hole"
    assert features[0]["geometry_refs"] == ("h1",)
    assert "bbox" not in features[0]


def test_pipeline_interpret_on_cpu_without_a_gpu_url():
    pkg = {
        "pages": (
            {
                "page_id": "live_1",
                "ocr": ({"id": "ocr_001", "text": "φ12", "original_text": "φ12"},),
                "holes": ({"id": "h1"},),
                "page_notes": (),
                "geometry": {},
                "scale": {},
                "spatial": (),
                "links": (),
            },
        )
    }
    features = call("semantic.interpret", pkg, plugin="cpu")
    assert features
    assert "bbox" not in features[0]


@pytest.mark.skipif(not LIVE or not URL, reason="GPU look is opt-in via FACTORY_INTERPRET_LIVE=1 and FACTORY_INTERPRET_URL")
def test_live_gpu_look_fail_soft_returns_a_tuple():
    gray = np.full((32, 32), 255, dtype=np.uint8)
    log = []
    features = ask(
        url=URL,
        page={"page_id": "live_1", "gray": gray},
        package_page={
            "page_id": "live_1",
            "ocr": ({"id": "ocr_001", "text": "φ12", "original_text": "φ12"},),
            "holes": ({"id": "h1"},),
        },
        skills={name: load(name) for name in bundle()},
        spec=PLUGINS["qwen"],
        errors=log,
    )
    assert isinstance(features, tuple)
