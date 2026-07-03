"""Genius CAD skill loader + grounded QA reverify (fail-soft, flag-only)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

_VISION = Path(__file__).resolve().parent.parent.parent / "vision"
if str(_VISION) not in sys.path:
    sys.path.insert(0, str(_VISION))

from skill import load_skill  # noqa: E402
from qa_review import _mismatches_to_clarify, spec_summary  # noqa: E402


def test_skill_loads_from_file():
    text = load_skill("cad_extraction", "FALLBACK")
    assert "SketchIR" in text
    assert text != "FALLBACK"


def test_skill_missing_returns_default():
    assert load_skill("does_not_exist_skill", "FALLBACK") == "FALLBACK"


def test_skill_disable_env_forces_default(monkeypatch):
    monkeypatch.setenv("FACTORY_SKILLS_DISABLE", "1")
    # bypass the process cache for a clean read
    import skill as skill_mod

    skill_mod._CACHE.clear()
    assert load_skill("cad_extraction", "FALLBACK") == "FALLBACK"
    monkeypatch.delenv("FACTORY_SKILLS_DISABLE", raising=False)
    skill_mod._CACHE.clear()


def test_spec_summary_is_compact_and_grounded():
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "width": 272, "height": 200}],
        "features": [{"id": "h1", "diameter": 7, "center": [30, 180]}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 9}],
    }
    s = spec_summary(ir)
    assert "rect plate: 272 x 200" in s
    assert "hole h1: dia 7" in s
    assert "extrude plate h=9" in s


def test_mismatches_map_to_prefixed_clarify_codes():
    items = _mismatches_to_clarify(
        [
            {"code": "hole_count", "detail_en": "drawing shows 6 holes", "detail_ja": "穴6個"},
            {"detail_en": "no code given"},
            "garbage-not-a-dict",
        ]
    )
    assert items[0]["code"] == "qa_hole_count"
    assert items[0]["message_en"] == "drawing shows 6 holes"
    assert items[1]["code"] == "qa_qa_mismatch" or items[1]["code"].startswith("qa_")
    assert len(items) == 2  # the string is dropped
