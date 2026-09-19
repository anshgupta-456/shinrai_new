"""Live INTERPRET transport is fail-soft. Tests inject POST; they never hit :8009."""
from __future__ import annotations

import json

from drawing_pipeline.semantic.openai_compat import ask
from drawing_pipeline.semantic.plugins import PLUGINS


def test_empty_url_is_an_empty_collection():
    assert ask(url="", package_page={"ocr": (), "holes": ()}) == ()


def test_qwen_plugin_row_names_the_default_model():
    row = PLUGINS["qwen"]
    assert row["model"] == "qwen35-9b-vision"
    assert row["url_env"] == "FACTORY_INTERPRET_URL"
    assert row["model_env"] == "FACTORY_INTERPRET_MODEL"
    assert row["ask"].endswith("openai_compat:ask")


def test_fake_post_uses_schema_and_returns_features():
    seen = {}

    def post(endpoint, body, spec):
        seen["endpoint"] = endpoint
        seen["body"] = body
        seen["spec"] = spec
        return {"features": [{"feature_type": "hole", "geometry_refs": ["h1"], "linked_ocr": []}]}

    features = ask(
        url="http://example/v1/chat/completions",
        model="swap-me",
        package_page={"page_id": "p1", "ocr": (), "holes": ({"id": "h1"},)},
        post=post,
        spec=PLUGINS["qwen"],
    )
    assert seen["endpoint"] == "http://example/v1/chat/completions"
    assert seen["body"]["model"] == "swap-me"
    assert seen["body"]["temperature"] == 0
    assert seen["body"]["seed"] == 0
    assert seen["body"]["response_format"]["type"] == "json_schema"
    props = seen["body"]["response_format"]["json_schema"]["schema"]["properties"]["features"]["items"]["properties"]
    assert "bbox" not in props
    assert features[0]["feature_type"] == "hole"


def _payload(body):
    content = body["messages"][0]["content"]
    listed = {str: lambda value: ({"type": "text", "text": value},), list: tuple, tuple: tuple}[type(content)](content)
    text = tuple(part["text"] for part in listed if part.get("type") == "text")[0]
    return json.loads(text), listed


def test_compact_page_sends_ids_not_coordinates():
    seen = {}

    def post(_endpoint, body, _spec):
        payload, _parts = _payload(body)
        seen["page"] = payload["page"]
        return {"features": []}

    ask(
        url="http://example",
        package_page={
            "page_id": "p1",
            "ocr": ({"id": "ocr_001", "text": "φ12", "original_text": "φ12", "bbox": (1.0, 2.0, 3.0, 4.0)},),
            "holes": ({"id": "h1", "center": (10.0, 10.0), "diameter_mm": 12.0},),
            "geometry": {"outline": ({"id": "outline_1", "points": ((0, 0), (1, 1))},)},
            "scale": {"px_per_mm": 7.87, "origin": (0, 0)},
        },
        package={"parts": ({"id": "part_a", "page_id": "p1", "bbox": (0, 0, 10, 10)}, {"id": "part_b", "page_id": "p2"})},
        post=post,
    )
    assert seen["page"]["ocr"][0] == {"id": "ocr_001", "text": "φ12"}
    assert seen["page"]["holes"][0]["id"] == "h1"
    assert seen["page"]["holes"][0]["diameter_mm"] == 12.0
    assert "center" not in seen["page"]["holes"][0]
    assert "bbox" not in seen["page"]["ocr"][0]
    assert seen["page"]["geometry"]["outline"] == [{"id": "outline_1"}]
    assert seen["page"]["scale"] == {"px_per_mm": 7.87}
    assert seen["page"]["parts"] == [{"id": "part_a", "page_id": "p1"}]
    assert "origin" not in seen["page"]["scale"]
    assert "points" not in seen["page"]["geometry"]["outline"][0]


def test_gray_pixels_without_a_path_still_attach_a_png():
    import numpy as np

    seen = {}

    def post(_endpoint, body, _spec):
        _payload_body, parts = _payload(body)
        del _payload_body
        seen["kinds"] = tuple(part.get("type") for part in parts)
        image = tuple(part for part in parts if part.get("type") == "image_url")[0]
        seen["url"] = image["image_url"]["url"]
        return {"features": []}

    gray = np.full((12, 16), 255, dtype=np.uint8)
    ask(
        url="http://example",
        page={"page_id": "p1", "gray": gray},
        package_page={"page_id": "p1", "ocr": (), "holes": ()},
        post=post,
    )
    assert "image_url" in seen["kinds"]
    assert seen["url"].startswith("data:image/png;base64,")


def test_fake_post_attaches_the_page_png(tmp_path):
    png = tmp_path / "page.png"
    png.write_bytes(b"\x89PNG\r\nnot-a-real-png")
    seen = {}

    def post(_endpoint, body, _spec):
        payload, parts = _payload(body)
        seen["parts"] = parts
        seen["skills"] = payload["skills"]
        seen["endpoint"] = _endpoint
        return {"features": []}

    ask(
        url="http://example/v1",
        package_page={"page_id": "p1", "ocr": (), "holes": ()},
        skills={"hole_patterns": "Never invent geometry the evidence does not contain.\n"},
        image=str(png),
        post=post,
    )
    kinds = tuple(part.get("type") for part in seen["parts"])
    assert "text" in kinds
    assert "image_url" in kinds
    image = tuple(part for part in seen["parts"] if part.get("type") == "image_url")[0]
    assert image["image_url"]["url"].startswith("data:image/png;base64,")
    assert "Never invent geometry" in seen["skills"]["hole_patterns"]
    assert seen["endpoint"] == "http://example/v1/chat/completions"


def test_http_error_is_an_empty_collection():
    def post(_endpoint, _body, _spec):
        raise RuntimeError("plane down")

    assert ask(url="http://example", post=post) == ()


def test_http_error_is_recorded():
    log = []

    def post(_endpoint, _body, _spec):
        raise RuntimeError("plane down")

    assert ask(url="http://example", post=post, errors=log) == ()
    assert log
    assert "plane down" in log[0]


def test_compact_page_drops_pairwise_spatial_and_keeps_typed_ids():
    seen = {}

    def post(_endpoint, body, _spec):
        payload, _parts = _payload(body)
        seen["page"] = payload["page"]
        return {"features": []}

    ask(
        url="http://example",
        package_page={
            "page_id": "p1",
            "ocr": ({"id": "ocr_001", "text": "φ12"},),
            "holes": ({"id": "h1"}, {"id": "h2"}),
            "spatial": (
                {"type": "near", "members": ("h1", "h2")},
                {"type": "inside", "members": ("h1", "outline_1")},
                {"type": "concentric", "members": ("h1", "h2"), "center": (10.0, 10.0)},
            ),
            "links": ({"type": "annotates", "ocr_ref": "ocr_001", "geometry_refs": ("h1",), "bbox": (1, 2, 3, 4)},),
        },
        post=post,
    )
    types = {item["type"] for item in seen["page"]["spatial"]}
    assert "near" not in types
    assert "inside" not in types
    assert "concentric" in types
    assert seen["page"]["spatial"][0]["members"] == ["h1", "h2"] or seen["page"]["spatial"][0]["members"] == ("h1", "h2")
    assert "center" not in seen["page"]["spatial"][0]
    assert seen["page"]["links"][0]["ocr_ref"] == "ocr_001"
    assert "bbox" not in seen["page"]["links"][0]


def test_http_error_text_keeps_the_server_body():
    from drawing_pipeline.semantic.openai_compat import _error_text

    class Fake(Exception):
        def read(self):
            return b'{"error":{"message":"image too large"}}'

    text = _error_text(Fake("HTTP Error 400: Bad Request"))
    assert "HTTP Error 400" in text
    assert "image too large" in text


def test_connection_error_retries_then_succeeds():
    seen = {"n": 0}

    def post(_endpoint, _body, _spec):
        seen["n"] += 1
        return {True: lambda: {"features": [{"feature_type": "outline", "geometry_refs": ["outline_1"]}]}, False: _fail}[seen["n"] > 1]()

    def _fail():
        raise ConnectionError("timed out")

    features = ask(url="http://example", post=post, spec={"fallback": None})
    assert seen["n"] == 2
    assert features[0]["feature_type"] == "outline"


def test_timeout_follows_vision_env(monkeypatch):
    from drawing_pipeline.semantic.openai_compat import _timeout

    monkeypatch.delenv("FACTORY_INTERPRET_TIMEOUT", raising=False)
    monkeypatch.setenv("FACTORY_VISION_TIMEOUT", "600")
    assert _timeout({}) == 600.0
    assert _timeout({"timeout": 180}) == 180.0
