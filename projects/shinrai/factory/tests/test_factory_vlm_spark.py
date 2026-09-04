"""Unit tests for Factory ↔ Spark factory-vlm gate."""

from __future__ import annotations

import pytest

from factory_vlm_spark import (
    assert_approved_model,
    assert_response_model,
    ensure_factory_vlm_ready,
    no_genius_fallback,
    spark_managed_openai_url,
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


def test_spark_managed_openai_url_detects_8083() -> None:
    assert spark_managed_openai_url("http://host.docker.internal:8083/v1") is True
    assert spark_managed_openai_url("http://127.0.0.1:8009/v1") is False


@pytest.mark.asyncio
async def test_ensure_refuses_skip_when_vlm_is_spark_port_without_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hitting :8083 cold without a Spark gateway URL must not pretend the alias is ready."""
    monkeypatch.delenv("FACTORY_SPARK_URL", raising=False)
    monkeypatch.delenv("SHINRAI_SPARK_URL", raising=False)
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://host.docker.internal:8083/v1")
    ready, detail = await ensure_factory_vlm_ready()
    assert ready is False
    assert "spark_url_required" in detail


@pytest.mark.asyncio
async def test_ensure_still_skips_for_legacy_non_spark_openai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FACTORY_SPARK_URL", raising=False)
    monkeypatch.delenv("SHINRAI_SPARK_URL", raising=False)
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://host.docker.internal:8009/v1")
    ready, detail = await ensure_factory_vlm_ready()
    assert ready is True
    assert detail == "spark_ensure_skipped"
