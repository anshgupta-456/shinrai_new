"""Vision JSON extraction helpers."""
from __future__ import annotations

import json

from extract_sketch import _extract_assistant_text, _parse_json_content


def test_extract_assistant_text_prefers_content():
    msg = {"content": '{"units":"mm"}', "reasoning_content": '{"units":"in"}'}
    assert _extract_assistant_text(msg) == '{"units":"mm"}'


def test_extract_assistant_text_falls_back_to_reasoning():
    msg = {"content": "", "reasoning_content": 'Here is JSON:\n{"units":"mm","entities":[]}'}
    assert "units" in _extract_assistant_text(msg)


def test_parse_json_content_embedded_in_reasoning():
    raw = 'Analysis complete.\n{"units": "mm", "view": "front", "entities": [], "dimensions": [], "features": [], "ops": []}'
    data = _parse_json_content(raw)
    assert data["units"] == "mm"


def test_parse_json_content_fenced():
    raw = "```json\n{\"units\":\"mm\",\"entities\":[]}\n```"
    data = _parse_json_content(raw)
    assert data["units"] == "mm"


# ── K-027: circle-entity holes + height-0 rescue ─────────────────────────────

from extract_sketch import _normalize_vision_ir  # noqa: E402


def _plate(w=120.0, h=60.0):
    return {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}


def test_circle_entities_inside_plate_promote_to_hole_features():
    # the measured Gemma-3 shape: holes as circle entities, features empty
    data = _normalize_vision_ir({
        "units": "mm",
        "entities": [
            _plate(),
            {"kind": "circle", "id": "h1", "center": [20.0, 20.0], "diameter": 20.0},
            {"kind": "circle", "id": "h2", "center": [80.0, 20.0], "diameter": 20.0},
        ],
        "dimensions": [], "features": [], "ops": [],
    })
    assert [e["kind"] for e in data["entities"]] == ["rect"]
    holes = [f for f in data["features"] if f["kind"] == "hole"]
    assert len(holes) == 2
    assert holes[0]["center"] == [20.0, 20.0]  # measured centers preserved
    assert holes[1]["diameter"] == 20.0


def test_lone_circle_without_plate_stays_an_entity():
    # a disk part must NOT lose its profile to hole promotion
    data = _normalize_vision_ir({
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [0.0, 0.0], "diameter": 100.0}],
        "dimensions": [], "features": [], "ops": [],
    })
    assert [e["kind"] for e in data["entities"]] == ["circle"]
    assert data["features"] == []


def test_circle_used_as_op_profile_is_not_promoted():
    data = _normalize_vision_ir({
        "units": "mm",
        "entities": [
            _plate(),
            {"kind": "circle", "id": "boss", "center": [60.0, 30.0], "diameter": 20.0},
        ],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "boss", "height": 5.0}],
    })
    assert any(e["id"] == "boss" for e in data["entities"])
    assert data["features"] == []


def test_circle_duplicating_declared_feature_not_double_promoted():
    data = _normalize_vision_ir({
        "units": "mm",
        "entities": [
            _plate(),
            {"kind": "circle", "id": "outline1", "center": [30.0, 30.0], "diameter": 10.0},
        ],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "f1", "center": [30.0, 30.0], "diameter": 10.0}],
        "ops": [],
    })
    holes = [f for f in data["features"] if f["kind"] == "hole"]
    assert len(holes) == 1


def test_zero_height_extrude_dropped_not_fatal():
    data = _normalize_vision_ir({
        "units": "mm",
        "entities": [_plate()],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 0}],
    })
    assert data["ops"] == []
