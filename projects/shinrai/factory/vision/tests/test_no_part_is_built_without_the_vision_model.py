"""With the vision model down the Factory refuses the job instead of shipping the candidate alone."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import vision_guard  # noqa: E402


def test_a_model_that_does_not_answer_is_a_reason_to_refuse(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_REQUIRE_VISION", "1")
    monkeypatch.setenv("FACTORY_VISION_BACKEND", "qwen9b")
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://127.0.0.1:1/v1")      # nothing listens there
    reason = asyncio.run(vision_guard.vision_down_reason())
    assert reason and "did not answer" in reason
    with pytest.raises(vision_guard.VisionModelDown, match="vision_model_down"):
        asyncio.run(vision_guard.require_vision())


def test_the_switch_restores_the_old_behaviour(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_REQUIRE_VISION", "0")
    monkeypatch.setenv("FACTORY_VISION_BACKEND", "qwen9b")
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://127.0.0.1:1/v1")
    assert asyncio.run(vision_guard.vision_down_reason()) is None
    asyncio.run(vision_guard.require_vision())


def test_a_model_that_answers_is_let_through(monkeypatch) -> None:
    class Resp:
        status_code = 200

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k): return Resp()

    monkeypatch.setenv("FACTORY_REQUIRE_VISION", "1")
    monkeypatch.setenv("FACTORY_VISION_BACKEND", "qwen9b")
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://vlm.example/v1")
    monkeypatch.setattr(vision_guard.httpx, "AsyncClient", Client)
    assert asyncio.run(vision_guard.vision_down_reason()) is None
