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
