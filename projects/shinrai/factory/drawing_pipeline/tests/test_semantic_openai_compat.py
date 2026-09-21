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


def test_timeout_follows_vision_env(monkeypatch):
    from drawing_pipeline.semantic.openai_compat import _timeout

    monkeypatch.delenv("FACTORY_INTERPRET_TIMEOUT", raising=False)
    monkeypatch.setenv("FACTORY_VISION_TIMEOUT", "600")
    assert _timeout({}) == 600.0
    assert _timeout({"timeout": 180}) == 180.0


def test_null_features_reply_reads_as_no_features():
    from drawing_pipeline.semantic import openai_compat

    # Qwen answered {"features": null} on a real customer PDF; that crashed the whole job.
    assert openai_compat._features({"features": None}) == ()
    assert openai_compat._features(None) == ()
    assert openai_compat._features({"features": [{"id": "f1"}]}) == ({"id": "f1"},)


def test_every_request_caps_the_reply_length(monkeypatch):
    seen = []

    def post(_endpoint, body, _spec):
        seen.append(body["max_tokens"])
        return {"features": []}

    monkeypatch.delenv("FACTORY_VISION_MAX_TOKENS", raising=False)
    ask(url="http://example", post=post)
    monkeypatch.setenv("FACTORY_VISION_MAX_TOKENS", "1234")
    ask(url="http://example", post=post)
    # No ceiling means a stuck decode runs to the end of the context: 212 s, for nothing.
    assert seen == [4096, 1234]


def test_a_cut_off_reply_gets_one_second_look_off_greedy():
    from drawing_pipeline.semantic import openai_compat

    bodies, log = [], []

    def post(_endpoint, body, _spec):
        bodies.append(body)
        if len(bodies) == 1:
            raise openai_compat.Truncated("cut off")
        return {"features": [{"feature_type": "hole", "geometry_refs": ["h1"], "linked_ocr": []}]}

    features = ask(url="http://example", post=post, errors=log)
    assert [(b["temperature"], b["seed"]) for b in bodies] == [(0, 0), (0.2, 1)]
    assert bodies[1]["max_tokens"] == bodies[0]["max_tokens"]
    assert bodies[1]["messages"] == bodies[0]["messages"]
    assert features[0]["feature_type"] == "hole"
    # The retry worked, but it is still recorded: this page was read off greedy, and two
    # runs of the same drawing are only comparable if that is visible.
    assert len(log) == 1
    assert "re-asked once off greedy" in log[0]


def test_a_reply_cut_off_twice_is_an_error_and_never_an_empty_reading():
    from drawing_pipeline.semantic import openai_compat

    looks, log = [], []

    def post(_endpoint, body, _spec):
        looks.append(body["temperature"])
        raise openai_compat.Truncated("vision reply was cut off at the token limit (4096 tokens generated)")

    assert ask(url="http://example", post=post, errors=log) == ()
    assert looks == [0, 0.2]  # exactly one second look; a third would be a loop of our own
    assert log and "cut off" in log[0]


def test_a_reply_cut_off_twice_hands_the_page_to_the_fallback():
    from drawing_pipeline.semantic import openai_compat
    from drawing_pipeline.semantic.plugins import register

    def post(_endpoint, _body, _spec):
        raise openai_compat.Truncated("cut off")

    def stand_in(**_kw):
        return ({"feature_type": "read_by_the_fallback"},)

    register("stand_in_reader", {"ask": stand_in})
    try:
        log = []
        got = ask(url="http://example", post=post, errors=log, spec={"fallback": "stand_in_reader"})
    finally:
        PLUGINS.pop("stand_in_reader", None)
    assert got == ({"feature_type": "read_by_the_fallback"},)
    assert log and "cut off" in log[0]


def test_the_transport_names_a_length_stop_instead_of_parsing_half_a_json(monkeypatch):
    import io
    import urllib.request

    import pytest

    from drawing_pipeline.semantic import openai_compat

    def answering(reply):
        return lambda _req, timeout=None: io.BytesIO(json.dumps(reply).encode("utf-8"))

    half = {
        "choices": [{"finish_reason": "length", "message": {"content": "{\"features\": [{\"feature_type\": \"ho"}}],
        "usage": {"completion_tokens": 4096},
    }
    monkeypatch.setattr(urllib.request, "urlopen", answering(half))
    with pytest.raises(openai_compat.Truncated) as caught:
        openai_compat._http_post("http://example/v1/chat/completions", {}, {})
    assert "4096" in str(caught.value)

    whole = {"choices": [{"finish_reason": "stop", "message": {"content": "{\"features\": []}"}}]}
    monkeypatch.setattr(urllib.request, "urlopen", answering(whole))
    assert openai_compat._http_post("http://example/v1/chat/completions", {}, {}) == {"features": []}


def test_a_broken_max_tokens_setting_never_takes_the_lane_down(monkeypatch):
    seen = []

    def post(_endpoint, body, _spec):
        seen.append(body["max_tokens"])
        return {"features": []}

    # _max_tokens() runs OUTSIDE _send's try, so a raise here would fail every page
    # rather than one call, and 0 or a negative would make the server refuse the request.
    for value in ("not-a-number", "0", "-1", "", "   "):
        monkeypatch.setenv("FACTORY_VISION_MAX_TOKENS", value)
        assert ask(url="http://example", post=post) == ()
    assert seen == [4096, 4096, 4096, 4096, 4096]
