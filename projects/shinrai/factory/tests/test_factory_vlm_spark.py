"""Unit tests for Factory ↔ Spark factory-vlm gate."""

from __future__ import annotations

import pytest

from factory_vlm_spark import (
    assert_approved_model,
    assert_response_model,
    no_genius_fallback,
)


def test_refuses_genius_model_ids() -> None:
    assert assert_approved_model("shinrai-genius") is not None
    assert assert_approved_model("gemma-4-26b") is not None
    assert assert_approved_model("genius") is not None


def test_approves_qwen_factory_vlm_ids() -> None:
    assert assert_approved_model("qwen35-9b-vision") is None
    assert assert_approved_model("factory-vlm") is None


def test_response_model_rejects_genius() -> None:
    err = assert_response_model({"model": "shinrai-genius"}, "qwen35-9b-vision")
    assert err is not None
    assert "genius" in err or "refuses" in err


def test_no_genius_fallback_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FACTORY_VLM_NO_GENIUS_FALLBACK", raising=False)
    assert no_genius_fallback() is True
    monkeypatch.setenv("FACTORY_VLM_NO_GENIUS_FALLBACK", "0")
    assert no_genius_fallback() is False
