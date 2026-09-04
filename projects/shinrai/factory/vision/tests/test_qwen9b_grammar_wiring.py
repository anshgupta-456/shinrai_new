"""The Qwen9B lane sends the grammar, survives a server that refuses it, and records
whether it was enforced.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Everything outside the lane is faked — the HTTP client, the warm probe — and everything
inside is real: the payload it builds, the retry ladder, the extraction record.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

import httpx
import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import extract_sketch_qwen9b as lane  # noqa: E402
import extraction_record  # noqa: E402
import qwen_auto_warm  # noqa: E402
from factory_kernel.trace_store import read_events  # noqa: E402

URL = "http://127.0.0.1:8009/v1"

GOOD = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 120, "height": 80}],
    "dimensions": [{"type": "linear", "id": "w", "value": 120, "target": "plate.w"}],
    "features": [{"kind": "hole", "id": "h1", "center": [20, 20], "diameter": 7}],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
}


def _chat_body(doc: dict, *, finish: str = "stop") -> dict:
    return {
        "model": "qwen35-9b-vision",
        "choices": [{"finish_reason": finish, "message": {"content": json.dumps(doc)}}],
    }


class _FakeClient:
    """Records every payload; answers from a script of (status, body) per call."""

    calls: list[dict] = []
    script: list[tuple[int, dict | str]] = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        # By value: the lane rewrites its attempt payload in place when it downgrades,
        # and the record must show what was SENT, not what the dict became.
        _FakeClient.calls.append(copy.deepcopy(json))
        status, body = _FakeClient.script.pop(0)
        req = httpx.Request("POST", url)
        if isinstance(body, str):
            return httpx.Response(status, text=body, request=req)
        return httpx.Response(status, json=body, request=req)


@pytest.fixture
def wired(monkeypatch, tmp_path):
    for var in ("FACTORY_SPARK_URL", "SHINRAI_SPARK_URL", "FACTORY_VLM_JSON_SCHEMA"):
        monkeypatch.delenv(var, raising=False)

    async def warm(*a, **k):
        return True

    monkeypatch.setattr(qwen_auto_warm, "probe_qwen9b", warm)
    monkeypatch.setattr(lane.httpx, "AsyncClient", _FakeClient)
    _FakeClient.calls = []
    _FakeClient.script = []
    img = tmp_path / "drawing.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    return img


def _run(img):
    return asyncio.run(lane.extract_sketch_ir_qwen9b(img, qwen9b_url=URL))


def test_the_request_carries_the_grammar_with_the_prompts_budgets(wired):
    _FakeClient.script = [(200, _chat_body(GOOD))]
    res = _run(wired)
    assert res.ir is not None, res.errors
    assert len(_FakeClient.calls) == 1
    sent = _FakeClient.calls[0]
    rf = sent["response_format"]
    assert rf["type"] == "json_schema"
    schema = rf["json_schema"]["schema"]
    assert schema["properties"]["features"]["maxItems"] == lane.FEATURE_BUDGET
    assert schema["properties"]["dimensions"]["maxItems"] == lane.DIM_BUDGET
    assert sent["seed"] == 1000
    # The prompt's budget sentence is still there: ask AND cap, the same numbers.
    user_text = sent["messages"][1]["content"][0]["text"]
    assert f"AT MOST {lane.FEATURE_BUDGET} features" in user_text


def test_a_server_that_refuses_the_grammar_is_resent_the_same_attempt_without_it(wired):
    _FakeClient.script = [
        (400, '{"error":{"message":"response_format type must be one of text or json_object"}}'),
        (200, _chat_body(GOOD)),
    ]
    res = _run(wired)
    assert res.ir is not None, res.errors
    assert len(_FakeClient.calls) == 2
    first, second = _FakeClient.calls
    assert first["response_format"]["type"] == "json_schema"
    assert second["response_format"] == {"type": "json_object"}
    # Same attempt, same seed: a refusal is not a sample.
    assert first["seed"] == second["seed"] == 1000


def test_a_400_that_is_not_about_the_grammar_keeps_its_meaning(wired):
    _FakeClient.script = [(400, "the request exceeds the available context size")]
    res = _run(wired)
    assert res.ir is None
    assert len(_FakeClient.calls) == 1, "no re-send: this was never a grammar refusal"
    assert res.errors and res.errors[0].startswith("qwen9b_vision_failed: 400")


def test_grammar_off_sends_no_response_format(wired, monkeypatch):
    monkeypatch.setenv("FACTORY_VLM_JSON_SCHEMA", "off")
    _FakeClient.script = [(200, _chat_body(GOOD))]
    _run(wired)
    assert "response_format" not in _FakeClient.calls[0]


def test_legacy_mode_sends_the_old_ask(wired, monkeypatch):
    monkeypatch.setenv("FACTORY_VLM_JSON_SCHEMA", "json_object")
    _FakeClient.script = [(200, _chat_body(GOOD))]
    _run(wired)
    assert _FakeClient.calls[0]["response_format"] == {"type": "json_object"}


def test_the_record_says_whether_the_grammar_was_enforced(wired, tmp_path, capsys):
    """Two attempts on the record: a conforming answer (violations empty) and a
    non-conforming one (the server ignored the grammar) — each labelled with the mode
    it was sent under."""
    job_dir = tmp_path / "job"
    not_conforming = {**GOOD, "notes": "the server let this through"}
    _FakeClient.script = [(200, _chat_body(not_conforming))]
    with extraction_record.recording(job_dir):
        res = _run(wired)
    assert res.ir is not None, res.errors
    events = [e for e in read_events(job_dir) if e.get("type") == "extraction"]
    assert len(events) == 1
    assert events[0]["grammar"] == "json_schema"
    assert events[0]["schema_violations"] and "unexpected property 'notes'" in events[0]["schema_violations"][0]
    assert "grammar NOT enforced" in capsys.readouterr().out

    _FakeClient.calls = []
    _FakeClient.script = [(200, _chat_body(GOOD))]
    with extraction_record.recording(job_dir):
        _run(wired)
    events = [e for e in read_events(job_dir) if e.get("type") == "extraction"]
    assert len(events) == 2
    assert events[1]["grammar"] == "json_schema"
    assert events[1]["schema_violations"] == []


def test_the_fallback_mode_is_what_the_record_carries(wired, tmp_path):
    job_dir = tmp_path / "job"
    _FakeClient.script = [
        (422, '{"detail":[{"loc":["body","response_format"],"msg":"extra fields not permitted"}]}'),
        (200, _chat_body(GOOD)),
    ]
    with extraction_record.recording(job_dir):
        res = _run(wired)
    assert res.ir is not None, res.errors
    events = [e for e in read_events(job_dir) if e.get("type") == "extraction"]
    assert events[-1]["grammar"] == "json_object_fallback"
    assert events[-1]["schema_violations"] == []


def test_a_bad_sample_still_retries_with_the_next_seed(wired):
    """A truncated `{"units": "mm", "entities": [ {"id": "p` is REPAIRABLE (fix_brackets
    closes it) and so counts as an answer; only a sample with no JSON in it at all
    exercises the retry ladder."""
    _FakeClient.script = [
        (200, {
            "model": "qwen35-9b-vision",
            "choices": [{"finish_reason": "stop", "message": {"content": "I cannot read this drawing."}}],
        }),
        (200, _chat_body(GOOD)),
    ]
    res = _run(wired)
    assert res.ir is not None, res.errors
    assert [c["seed"] for c in _FakeClient.calls] == [1000, 1001]


def test_a_seed_offset_moves_every_seed_of_the_proposal(wired):
    _FakeClient.script = [(200, _chat_body(GOOD))]
    asyncio.run(lane.extract_sketch_ir_qwen9b(wired, qwen9b_url=URL, seed_offset=2))
    assert _FakeClient.calls[0]["seed"] == 1200, "proposal 2, attempt 0"
    _FakeClient.calls = []
    _FakeClient.script = [(200, _chat_body(GOOD))]
    asyncio.run(lane.extract_sketch_ir_qwen9b(wired, qwen9b_url=URL))
    assert _FakeClient.calls[0]["seed"] == 1000, "offset 0 is the lane's original seed"
